"""Integration tests with temporary storage and simulated transfers."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import os
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from academy import app as academy

PREFIX = "/api/academy/"
HEADERS = {"X-REP-Academy": "1"}
ADMIN = "coordinacion@example.test"


def image(color):
    output = BytesIO()
    Image.new("RGB", (24, 24), color).save(output, "PNG")
    return output.getvalue()


class AcademyTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite"
        self.secret = secrets.token_urlsafe(32)
        self.saved = {key: getattr(academy, key) for key in ("DB", "PREVIEW", "ADMIN", "ADMIN_SECRET", "ORIGIN", "DATABASE_URL", "PUBLIC_ORIGIN", "MODE", "SCHEMA")}
        academy.DATABASE_URL = ""
        if os.getenv("REP_ACADEMY_TEST_PG") == "1":
            academy.DATABASE_URL = "postgresql://postgres@127.0.0.1:5432/academy_test"
            academy.SCHEMA = "test_" + secrets.token_hex(12)
        academy.PUBLIC_ORIGIN = ""
        academy.MODE = "preview"
        academy.DB = self.path
        academy.PREVIEW = True
        academy.ADMIN = ADMIN
        academy.ADMIN_SECRET = self.secret
        academy.ORIGIN = "http://testserver"
        academy.limits.clear()
        self.client = self.enterContext(TestClient(academy.app))
        self.credentials = ADMIN, self.secret
        self.addCleanup(self.restore)

    def restore(self):
        for key, value in self.saved.items():
            setattr(academy, key, value)

    def admin(self, suffix, method="GET", **kwargs):
        return self.client.request(method, PREFIX+"admin"+suffix, auth=self.credentials, headers=HEADERS, **kwargs)

    def register(self, email="alumna@example.test", tariff="general"):
        return self.client.post(PREFIX+"registrations", headers=HEADERS, json={
            "email": email, "product": "ados-adi", "tariff": tariff, "privacy": True,
            "name": "Participante Ficticia", "modality": "Acceso asincrónico",
        })

    def receipt(self, headers, ref, amount, color):
        return self.client.post(PREFIX+"receipt", headers=headers, data={"reference": ref, "amount": str(amount)},
                                files={"file": ("comprobante.png", image(color), "image/png")})

    def test_preview_cannot_dispatch(self):
        tracking = self.register().json()["tracking"]
        headers = {**HEADERS, "Authorization": "Bearer "+tracking.split("#")[1]}
        record = self.client.get(PREFIX+"registration", headers=headers).json()["id"]
        review = self.admin("/registration/"+record).json()
        self.assertTrue(review["preview"])
        job, = review["mail"]
        with patch.object(academy.mail, "dispatch") as dispatch:
            self.assertEqual(self.admin("/mail/"+job["id"], "POST", json={}).status_code, 409)
            dispatch.assert_not_called()

    def test_bridge_access(self):
        path = "/check-mail"
        with patch.multiple(academy, MAIL_SECRET="", MAIL_URL=""):
            self.assertEqual(self.admin(path, "POST", json={}).status_code, 409)
        with patch.multiple(academy, MAIL_SECRET="x"*32,
                            MAIL_URL="https://script.google.com/macros/s/QA/exec"), \
                patch.object(academy.mail, "dispatch", return_value="ready") as dispatch:
            response = self.client.post(PREFIX+"admin"+path, headers=HEADERS, json={})
            self.assertEqual(response.status_code, 401)
            dispatch.assert_not_called()
            self.assertEqual(self.admin(path, "POST", json={}).json(), {"state":"ready"})
            self.assertEqual(dispatch.call_args.kwargs["kind"], "probe")
            self.assertEqual(dispatch.call_args.kwargs["email"], "")
            with academy.database() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM audit WHERE action='mail_probe'").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM mail").fetchone()[0], 0)

    def test_classroom_destination(self):
        fields = {"title":"Aula QA", "kind":"Curso", "group":"courses", "description":"Prueba QA"}
        for url in ("https://classroom.google.com/", "https://classroom.google.com/h",
                    "https://example.test/c/QA", "https://classroom.google.com/c/QA/a/extra"):
            fields["classroom"] = url
            self.assertEqual(self.admin("/product/ehep", "PUT", json=fields).status_code, 422)
        self.assertIn("ehep", self.admin("").json()["deployment"]["missingRooms"])
        fields["classroom"] = "https://classroom.google.com/u/1/c/FICTICIO?cjc=prueba"
        self.assertEqual(self.admin("/product/ehep", "PUT", json=fields).status_code, 200)
        self.assertEqual(self.admin("/product/ehep").json()["classroom"], "https://classroom.google.com/c/FICTICIO")
        self.assertNotIn("ehep", self.admin("").json()["deployment"]["missingRooms"])
        self.assertNotIn("FICTICIO", self.client.get(PREFIX+"catalog").text)

    def test_deployment_status(self):
        self.assertNotIn("deployment", self.client.get(PREFIX+"catalog").json())
        self.assertEqual(self.client.get(PREFIX+"admin").status_code, 401)
        dashboard = self.admin("").json()
        self.assertNotIn(self.secret, str(dashboard))
        self.assertEqual(dashboard["deployment"]["mode"], "preview")
        self.assertFalse(dashboard["deployment"]["checks"]["modo comercial"])
        with patch.multiple(academy, MODE="production", PREVIEW=False,
                            ADMIN="admin@example.invalid", PUBLIC_ORIGIN="https://qa.invalid",
                            ORIGIN="https://api.invalid", MAIL_SECRET="x"*32,
                            MAIL_URL="https://script.google.com/macros/s/QA/exec",
                            DATABASE_URL="postgresql://localhost/academy_test"):
            self.assertTrue(all(academy.deployment_checks().values()))
            with patch.object(academy, "PUBLIC_ORIGIN", "https://qa.invalid/path"):
                with self.assertRaisesRegex(RuntimeError, "origen público"):
                    with TestClient(academy.app):
                        self.fail("Invalid origin accepted")
            with patch.object(academy, "MAIL_SECRET", ""):
                with self.assertRaisesRegex(RuntimeError, "clave del puente"):
                    with TestClient(academy.app):
                        self.fail("Missing bridge secret accepted")

    def test_separate_storage(self):
        self.assertEqual(academy.schema_for_mode("production"), "rep_academy")
        self.assertEqual(academy.schema_for_mode("smoke"), "rep_academy_smoke")
        self.assertEqual(academy.schema_for_mode("preview"), "rep_academy_preview")
        with self.assertRaises(KeyError):
            academy.schema_for_mode("other")

    def test_live_attendance_without_purchase(self):
        for key in ("suicidio-2026", "forenses-2026"):
            with self.subTest(product=key):
                # Synthetic free edition independent of the live calendar.
                self.assertEqual(self.admin("/product/"+key, "PUT", json={
                    "title": "Clase gratuita QA", "group": "events", "kind": "Clase",
                    "description": "Solo asistencia virtual", "generalPrice": 0,
                }).status_code, 200)
                offer = self.client.get(PREFIX+"offer/"+key)
                self.assertEqual(offer.status_code, 200)
                saved = self.client.post(PREFIX+"registrations", headers=HEADERS, json={
                    "email": "asistencia@example.test", "product": key, "tariff": "general",
                    "name": "Asistente QA", "privacy": True, "modality": offer.json()["modalities"][0],
                })
                self.assertEqual(saved.status_code, 202)
                headers = {**HEADERS, "Authorization": "Bearer "+saved.json()["tracking"].split("#")[1]}
                self.assertEqual(self.client.post(PREFIX+"verification", headers=headers).status_code, 200)
                record = self.client.get(PREFIX+"registration", headers=headers).json()
                path = "/registration/" + record["id"]
                self.assertEqual(self.admin(path, "POST", json={
                    "action": "quote", "amount": 0, "evidence": "Asistencia gratuita QA",
                }).status_code, 200)
                self.assertEqual(self.receipt(headers, "FREE-"+key, 1, "blue").status_code, 409)
                self.assertEqual(self.admin(path, "POST", json={"action":"enroll"}).status_code, 200)
                status = self.client.get(PREFIX+"registration", headers=headers).json()
                self.assertEqual((status["state"], status["amount"], status["paid"]), ("enrolled", 0, 0))
                self.assertFalse(status["receipts"])
                self.assertFalse(status["certificate"])
                self.assertFalse(status["classroom"])

    def test_all_catalog_forms(self):
        for key in academy.BASE:
            with self.subTest(product=key):
                with academy.database() as db:
                    item = academy.product(db, key)
                offer = self.client.get(PREFIX+"offer/"+key)
                if not academy.enrollment_open(item):
                    self.assertEqual(offer.status_code, 404)
                    continue
                self.assertEqual(offer.status_code, 200)
                self.assertEqual(offer.json()["title"], item["title"])
                response = self.client.post(PREFIX+"registrations", headers=HEADERS, json={
                    "email": "catalog@example.test", "product": key, "tariff": "general",
                    "privacy": True, "name": "Participante de prueba",
                    "modality": offer.json()["modalities"][0],
                })
                self.assertEqual(response.status_code, 202, response.text)
                self.assertTrue(response.json()["tracking"])

    def test_purchase_and_authorized_fulfillment(self):
        self.assertEqual(self.client.get("/academy/admin").status_code, 401)
        self.assertEqual(self.client.get(PREFIX+"admin").status_code, 401)
        self.assertEqual(self.client.get(PREFIX+"admin/receipt/1").status_code, 401)
        self.assertEqual(self.client.post(PREFIX+"verification", headers={**HEADERS, "Origin":"https://other.example"}).status_code, 403)
        self.assertEqual(self.register("real@example.com").status_code, 422)
        self.assertEqual(self.client.get(PREFIX+"offer/ados-adi").status_code, 200)
        saved = self.register()
        self.assertEqual(saved.status_code, 202, saved.text)
        duplicate = self.register("ALUMNA@example.test")
        self.assertIsNone(duplicate.json()["tracking"])
        token = saved.json()["tracking"].split("#")[1]
        headers = {**HEADERS,"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get(PREFIX+"registration").status_code, 401)
        initial = self.client.get(PREFIX+"registration", headers=headers).json()
        record = initial["id"]
        admin_path = f"/registration/{record}"
        self.assertEqual(initial["state"], "received")
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"quote","amount":30}).status_code, 409)
        self.assertEqual(self.client.post(PREFIX+"verification",headers=headers).status_code, 200)
        quote = self.admin(admin_path, "POST", json={"action":"quote","amount":30,"instructions":"Transferencia ficticia."})
        self.assertEqual(quote.status_code, 200, quote.text)
        self.assertEqual(self.receipt(headers, "PRUEBA-1", 5, "red").status_code, 201)
        self.assertEqual(self.receipt(headers, "PRUEBA-2", 5, "red").status_code, 409)
        self.assertEqual(self.receipt(headers, "PRUEBA-1", 5, "green").status_code, 409)
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"enroll"}).status_code, 409)
        self.assertEqual(self.admin("/receipt/1", "POST", json={
            "approved":True,"bank_reference":"BANCO-001","amount":5,"evidence":"Abono sintético.",
        }).status_code, 200)
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"enroll"}).status_code, 409)
        self.assertEqual(self.receipt(headers, "PRUEBA-3", 25, "green").status_code, 201)
        receipts = self.admin(admin_path).json()["receipts"]
        self.assertEqual([r["reference"] for r in receipts], ["PRUEBA-1", "PRUEBA-3"])
        # PostgreSQL sequences also advance on rejected duplicate inserts.
        second = f"/receipt/{receipts[1]['id']}"
        self.assertEqual(self.admin(second, "POST", json={
            "approved":True,"bank_reference":"BANCO-001","amount":25,"evidence":"Abono sintético.",
        }).status_code, 409)
        self.assertEqual(self.admin(second, "POST", json={
            "approved":True,"bank_reference":"BANCO-002","amount":25,"evidence":"Abono sintético.",
        }).status_code, 200)
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"enroll"}).status_code, 200)
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"enroll"}).status_code, 409)
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"access","evidence":"Invitación ficticia"}).status_code, 409)
        fields = {"group":"courses","title":"Formación ADOS-2 y ADI-R","kind":"Formación","description":"Capacitación de prueba.",
                  "generalPrice":30,"preferredPrice":20,"classroom":"https://classroom.google.com/c/FICTICIO"}
        self.assertEqual(self.admin("/product/ados-adi", "PUT", json=fields).status_code, 200)
        self.assertNotIn("FICTICIO", self.client.get(PREFIX+"catalog").text)
        self.assertNotIn("FICTICIO", self.client.get(PREFIX+"registration", headers=headers).text)
        for action in ("access","complete","certificate"):
            evidence = "CERT-FICTICIO" if action=="certificate" else "Validación académica ficticia"
            result = self.admin(admin_path, "POST", json={"action":action,"evidence":evidence})
            self.assertEqual(result.status_code, 200, result.text)
        status = self.client.get(PREFIX+"registration", headers=headers).json()
        self.assertEqual(status["paid"], 3000)
        self.assertEqual(status["state"], "certificate")
        self.assertEqual(status["certificate"], "CERT-FICTICIO")
        dashboard = self.admin("").json()
        self.assertEqual(dashboard["report"][0]["registrations"], 1)
        self.assertEqual(dashboard["report"][0]["enrolled"], 1)
        self.assertEqual(dashboard["report"][0]["sales"], 3000)
        self.assertEqual(len([entry for entry in self.admin(admin_path).json()["mail"] if entry["kind"]=="welcome"]), 1)
        with TestClient(academy.app) as restarted:
            self.assertEqual(restarted.get(PREFIX+"registration", headers=headers).json()["state"], "certificate")

    def test_concurrency_and_catalog_controls(self):
        with ThreadPoolExecutor(max_workers=6) as workers:
            results = list(workers.map(lambda _: self.register(), range(6)))
        self.assertTrue(all(result.status_code==202 for result in results))
        self.assertEqual(sum(bool(result.json()["tracking"]) for result in results),1)
        item = {"group":"events","title":"Evento ficticio","kind":"Curso","description":"Ficha agregada desde el panel."}
        saved = self.admin("/product/capacitacion-de-prueba", "PUT", json=item)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.admin("/cover/capacitacion-de-prueba", "PUT", content=image("blue")).status_code, 200)
        self.assertEqual(self.client.get(PREFIX+"cover/capacitacion-de-prueba").headers["content-type"], "image/jpeg")
        item.update(registrationUrl="https://forms.gle/FormularioDePrueba")
        self.assertEqual(self.admin("/product/capacitacion-de-prueba", "PUT", json=item).status_code, 200)
        self.assertEqual(self.client.get(PREFIX+"offer/capacitacion-de-prueba").status_code, 404)
        item.update(active=False)
        self.assertEqual(self.admin("/product/capacitacion-de-prueba", "PUT", json=item).status_code, 200)
        self.assertEqual(self.client.get(PREFIX+"catalog").json()["changes"], [{"id":"capacitacion-de-prueba","active":False}])
        self.assertEqual(self.client.get(PREFIX+"cover/capacitacion-de-prueba").status_code, 404)


if __name__ == "__main__":
    unittest.main()
