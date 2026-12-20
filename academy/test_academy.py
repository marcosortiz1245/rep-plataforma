"""Integration tests with temporary storage and simulated transfers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256
import hmac
from io import BytesIO
import json
from pathlib import Path
import os
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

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


class MailTest(unittest.TestCase):
    def test_signed_dispatch_and_retry_classification(self):
        secret = secrets.token_urlsafe(32)
        job = "a" * 32

        def reply(result, origin="https://script.googleusercontent.com/test"):
            response = BytesIO(json.dumps(result).encode())
            response.url = origin
            return response

        def dispatch():
            return academy.mail.dispatch("https://script.google.com/macros/s/ficticio/exec", secret,
                                         job=job, kind="profile_reset", email="qa@example.test",
                                         body="Recuperación ficticia")

        with patch.object(academy.mail, "urlopen", return_value=reply({"id": job, "ok": True})) as send:
            self.assertEqual(dispatch(), "accepted")
            request = send.call_args.args[0]
            envelope = json.loads(request.data)
            self.assertEqual(envelope["signature"], hmac.new(secret.encode(), envelope["payload"].encode(), sha256).hexdigest())
            self.assertEqual(json.loads(envelope["payload"])["to"], "qa@example.test")

        for result, origin, expected in [
            ({"id": job, "error": "quota"}, "https://script.google.com/test", "queued"),
            ({"id": job, "error": "review"}, "https://script.google.com/test", "review"),
            ({"id": "otro", "ok": True}, "https://script.google.com/test", "review"),
            ({"id": job, "ok": True}, "https://ejemplo.test/test", "review"),
        ]:
            with self.subTest(result=result, origin=origin):
                with patch.object(academy.mail, "urlopen", return_value=reply(result, origin)):
                    self.assertEqual(dispatch(), expected)


class AcademyTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite"
        self.secret = secrets.token_urlsafe(32)
        self.saved = {key: getattr(academy, key) for key in ("DB", "PREVIEW", "QA_PILOT", "ENABLE_PROFILES", "ADMIN", "ADMIN_SECRET", "ORIGIN", "PUBLIC_ORIGIN", "SCHEMA", "DATABASE_URL")}
        academy.DB = self.path
        academy.PREVIEW = True
        academy.QA_PILOT = False
        academy.ENABLE_PROFILES = False
        academy.ADMIN = ADMIN
        academy.ADMIN_SECRET = self.secret
        academy.ORIGIN = "http://testserver"
        academy.PUBLIC_ORIGIN = ""
        academy.DATABASE_URL = os.getenv("REP_ACADEMY_TEST_DSN", "")
        if academy.DATABASE_URL:
            academy.SCHEMA = "rep_test_" + secrets.token_hex(8)
            self.addCleanup(self.drop_test_schema, academy.DATABASE_URL, academy.SCHEMA)
        academy.limits.clear()
        self.client = self.enterContext(TestClient(academy.app))
        self.credentials = ADMIN, self.secret
        self.addCleanup(self.restore)

    def restore(self):
        for key, value in self.saved.items():
            setattr(academy, key, value)

    def drop_test_schema(self, dsn, schema):
        with academy.storage.psycopg.connect(dsn) as connection:
            connection.execute(academy.storage.psycopg.sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE")
                               .format(academy.storage.psycopg.sql.Identifier(schema)))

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

    def test_forenses_free_live_is_not_a_purchase(self):
        clock = self.enterContext(patch.object(academy, "datetime", wraps=datetime))
        clock.now.return_value = datetime(2026, 12, 18, tzinfo=ZoneInfo("America/Guayaquil"))
        person = {"name":"Asistente de prueba", "email":"directo@example.test", "privacy":True,
                  "product":"forenses-2026", "tariff":"general", "modality":"Asistencia gratuita"}

        def submit(**changes):
            return self.client.post(PREFIX+"registrations", headers=HEADERS, json={**person, **changes})

        optional = {"modality":"Paquete académico opcional"}
        self.assertEqual(submit(**optional).status_code, 422)
        self.assertEqual(submit(package_consent=True).status_code, 422)
        self.assertEqual(submit(tariff="member").status_code, 422)
        saved = submit()
        self.assertEqual(saved.status_code, 202, saved.text)
        token = saved.json()["tracking"].split("#")[1]
        headers = {**HEADERS, "Authorization":"Bearer "+token}
        self.client.post(PREFIX+"verification", headers=headers).raise_for_status()
        def status():
            return self.client.get(PREFIX+"registration", headers=headers).json()
        path = "/registration/"+status()["id"]
        def review(action, **changes):
            return self.admin(path, "POST", json={"action":action, "evidence":"Ensayo", **changes})
        self.assertIsNone(submit(**optional, package_consent=True).json()["tracking"])
        self.assertEqual(review("quote", amount=5, instructions="Prueba").status_code, 422)
        self.assertEqual(review("quote", amount=0, instructions="Prueba").status_code, 422)
        self.assertEqual(review("quote", amount=0).status_code, 200)
        self.assertFalse(status()["can_upload"])
        self.assertEqual(review("enroll").status_code, 200)
        self.assertEqual(review("access").status_code, 409)
        self.assertEqual(review("complete").status_code, 200)
        self.assertEqual(review("certificate").status_code, 409)
        self.assertEqual(submit(**optional, package_consent=True, email="otro@example.test").status_code, 202)
        clock.now.return_value = academy.FORENSES_LIVE_END
        self.assertEqual(self.client.get(PREFIX+"offer/forenses-2026").status_code, 404)
        self.assertEqual(submit(email="tarde@example.test").status_code, 422)
        self.assertEqual(status()["state"], "complete")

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
        first_receipt = "/receipt/" + str(self.admin(admin_path).json()["receipts"][0]["id"])
        self.assertEqual(self.receipt(headers, "PRUEBA-2", 5, "red").status_code, 409)
        self.assertEqual(self.receipt(headers, "PRUEBA-1", 5, "green").status_code, 409)
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"enroll"}).status_code, 409)
        report = self.admin("").json()["report"][0]
        self.assertEqual((report["paying_registrations"], report["pending_receipts"], report["sales"]), (0, 1, 0))
        self.assertEqual(self.admin(first_receipt, "POST", json={
            "approved":True,"bank_reference":"BANCO-001","amount":5,"evidence":"Abono sintético.",
        }).status_code, 200)
        self.assertEqual(self.admin(admin_path, "POST", json={"action":"enroll"}).status_code, 409)
        self.assertEqual(self.receipt(headers, "PRUEBA-3", 25, "green").status_code, 201)
        second_receipt = "/receipt/" + str(self.admin(admin_path).json()["receipts"][0]["id"])
        self.assertEqual(self.admin(second_receipt, "POST", json={
            "approved":True,"bank_reference":"BANCO-001","amount":25,"evidence":"Abono sintético.",
        }).status_code, 409)
        self.assertEqual(self.admin(second_receipt, "POST", json={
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
        export = self.admin("/finance-report.csv")
        self.assertEqual(export.status_code, 200)
        self.assertIn(",1,1,1,0,3000", export.text)
        self.assertNotIn("alumna@example.test", export.text)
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

    def test_commercial_approval_and_separate_operator_permissions(self):
        catalog = ("catalogo@example.test", secrets.token_urlsafe(30))
        finance = ("finanzas@example.test", secrets.token_urlsafe(30))
        operators = {catalog[0]:(catalog[1], frozenset({"catalog"})),
                     finance[0]:(finance[1], frozenset({"finance"}))}
        product = {"group":"events","title":"Preparación EHEP","kind":"Preparación",
                   "description":"Ficha académica ficticia","generalPrice":30}
        with patch.dict(academy.OPERATORS, operators), patch.object(academy, "PREVIEW", False):
            self.assertEqual(self.client.get(PREFIX+"offer/ehep").status_code, 404)
            self.assertNotIn("ehep", self.client.get(PREFIX+"catalog").json()["enrollment_programs"])
            for auth in (catalog, finance):
                blocked = self.client.put(PREFIX+"admin/product/ehep", auth=auth, headers=HEADERS,
                                          json={**product,"commercialApproved":True})
                self.assertEqual(blocked.status_code, 403)
            response = self.admin("/product/ehep", "PUT", json={**product,"commercialApproved":True})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn("ehep", self.client.get(PREFIX+"catalog").json()["enrollment_programs"])
            self.assertEqual(self.client.get(PREFIX+"offer/ehep").status_code, 200)
            self.assertEqual(self.client.get(PREFIX+"admin/receipt/1", auth=catalog).status_code, 403)
            self.assertEqual(self.client.get(PREFIX+"admin/product/ehep", auth=finance).status_code, 403)
            self.assertEqual(self.client.get(PREFIX+"admin/finance-report.csv", auth=catalog).status_code, 403)
            self.assertEqual(self.client.get(PREFIX+"admin/finance-report.csv", auth=finance).status_code, 200)
            self.assertEqual(self.client.post(PREFIX+"admin/mail/unknown", auth=finance, headers=HEADERS).status_code, 403)

    def test_one_profile_ehep_then_esquemas_with_manual_receipts(self):
        clock = self.enterContext(patch.object(academy, "datetime", wraps=datetime))
        clock.now.return_value = datetime(2026, 12, 21, tzinfo=ZoneInfo("America/Guayaquil"))
        academy.QA_PILOT = True
        self.assertEqual(self.client.get(PREFIX+"offer/ados-adi").status_code, 404)
        email = "persona@example.test"
        person = {"name": "Participante de prueba", "email": email, "privacy": True}
        password = "sintetica QA inicial 2026"
        new_password = "sintetica QA restaurada 2026"
        credentials = {"email": email, "password": password}
        ehep = {**person, "product": "ehep", "modality": "Preparación EHEP", "tariff": "general"}
        self.assertEqual(self.client.post(PREFIX+"registrations", headers=HEADERS, json=ehep).status_code, 401)
        created = self.client.post(PREFIX+"profile", headers=HEADERS, json={**person, "password": password})
        activation = created.json()["activation"]
        self.assertTrue(activation)
        activation_path = PREFIX+"profile/activation"
        self.assertEqual(self.client.post(activation_path, headers=HEADERS, json={"token": activation}).status_code, 422)
        self.assertEqual(self.client.post(activation_path, headers=HEADERS,
                                         json={"token": activation, "password": new_password}).status_code, 401)
        proof = {"token": activation, "password": password}
        activated = self.client.post(activation_path, headers=HEADERS, json=proof)
        self.assertTrue(activated.json()["active"])
        self.assertEqual(self.client.post(activation_path, headers=HEADERS, json=proof).status_code, 401)
        self.assertEqual(self.client.post(PREFIX+"registrations", headers=HEADERS, json={**ehep, "email": "otra@example.test"}).status_code, 401)
        self.admin("/product/ehep", "PUT", json={
            "group":"events", "title":"REP EHEP Academy", "kind":"Preparación", "description":"Piloto ficticio",
            "modality":"Preparación EHEP", "classroom":"https://classroom.google.com/c/AulaFicticia",
        }).raise_for_status()

        def register_course(payload):
            response = self.client.post(PREFIX+"registrations", headers=HEADERS, json=payload)
            response.raise_for_status()
            tracking = response.json()["tracking"]
            record = tracking.split("?solicitud=")[-1]
            return "/registration/"+record, {**HEADERS, "X-REP-Registration": record}

        def follow(headers):
            return self.client.get(PREFIX+"registration", headers=headers).json()

        def review(path, **body):
            return self.admin(path, "POST", json=body)

        def reconcile(receipt_id, amount, reference):
            review("/receipt/"+str(receipt_id), approved=True, amount=amount,
                   bank_reference=reference, evidence="Conciliación ficticia").raise_for_status()

        path, headers = register_course(ehep)
        self.assertTrue(follow(headers)["verified"])
        self.assertFalse(follow(headers)["can_upload"])
        self.assertEqual(self.receipt(headers, "EHEP-UNO", 30, "red").status_code, 409)
        review(path, action="quote", amount=30, instructions="Transferencia ficticia").raise_for_status()
        self.assertEqual(self.receipt(headers, "EHEP-UNO", 10, "red").status_code, 422)
        self.receipt(headers, "EHEP-UNO", 30, "red").raise_for_status()
        self.assertFalse(follow(headers)["can_upload"])
        self.assertEqual(follow(headers)["paid"], 0)
        self.assertEqual(follow(headers)["classroom"], "")
        entry = self.admin(path).json()["receipts"][0]
        self.assertEqual(entry["state"], "pending")
        self.assertEqual(self.admin("/receipt/"+str(entry["id"])).headers["content-type"], "image/jpeg")
        self.assertEqual(review(path, action="enroll").status_code, 409)
        reconcile(entry["id"], 30, "BANCO-EHEP")
        review(path, action="enroll").raise_for_status()
        with academy.database(True) as db:
            db.execute("UPDATE audit SET created_at=? WHERE subject=? AND action='enrolled'",
                       ("2026-12-21 12:00:00+00:00", headers["X-REP-Registration"]))
        review(path, action="access", evidence="Invitación simulada").raise_for_status()
        start = clock.now.return_value
        last_day = start + timedelta(days=179)
        clock.now.return_value = last_day
        self.assertTrue(follow(headers)["classroom"].endswith("/AulaFicticia"))
        clock.now.return_value = last_day + timedelta(days=1)
        self.assertEqual(follow(headers)["access_end"], clock.now.return_value.date().isoformat())
        self.assertEqual(follow(headers)["classroom"], "")
        clock.now.return_value = start

        scheme = {**person, "product": "esquemas-2026", "modality": "Mensualidad", "tariff": "general"}
        path, headers = register_course(scheme)
        self.assertFalse(follow(headers)["can_upload"])
        self.assertEqual(review(path, action="quote", amount=30, instructions="Simulación").status_code, 422)
        review(path, action="quote", amount=30, instructions="Simulación", periods=["2026-11","2026-12"]).raise_for_status()
        self.assertEqual([r["period"] for r in follow(headers)["periods"]], ["2026-11", "2026-12"])
        self.receipt(headers, "ESQ-INICIAL", 30, "green").raise_for_status()
        self.assertEqual([r["state"] for r in follow(headers)["periods"]], ["pending", "pending"])
        first_receipt = self.admin(path).json()["receipts"][0]["id"]
        reconcile(first_receipt, 30, "BANCO-ESQ-1")
        review(path, action="enroll").raise_for_status()
        self.assertEqual(review(path, action="monthly_quote", amount=15, instructions="Simulación", periods=["2026-12"]).status_code, 409)
        review(path, action="monthly_quote", amount=15, instructions="Simulación", periods=["2027-01"]).raise_for_status()
        self.receipt(headers, "ESQ-ENERO", 15, "blue").raise_for_status()
        second_receipt = self.admin(path).json()["receipts"][0]["id"]
        reconcile(second_receipt, 15, "BANCO-ESQ-2")
        result = follow(headers)
        self.assertEqual(result["state"], "enrolled")
        self.assertEqual(result["paid"], 4500)
        self.assertEqual([r["state"] for r in result["periods"]], ["verified"]*3)
        self.assertEqual(len(self.client.get(PREFIX+"profile").json()["registrations"]), 2)
        self.client.patch(PREFIX+"profile", headers=HEADERS, json={"name":"Nombre de QA actualizado"}).raise_for_status()
        self.assertEqual(self.client.get(PREFIX+"profile").json()["profile"]["name"], "Nombre de QA actualizado")
        self.client.post(PREFIX+"profile/logout", headers=HEADERS).raise_for_status()
        self.assertEqual(self.client.get(PREFIX+"registration", headers=headers).status_code, 401)
        self.client.post(PREFIX+"profile/login", headers=HEADERS, json=credentials).raise_for_status()
        session = self.client.cookies.get("rep_academy_profile")
        reset = self.client.post(PREFIX+"profile/reset", headers=HEADERS, json={"email":email}).json()["reset"]
        body = {"token":reset, "password":new_password}
        self.client.post(PREFIX+"profile/reset/complete", headers=HEADERS, json=body).raise_for_status()
        self.assertEqual(self.client.post(PREFIX+"profile/reset/complete", headers=HEADERS, json=body).status_code, 401)
        self.assertEqual(self.client.get(
            PREFIX+"registration", headers={**headers, "Cookie":f"rep_academy_profile={session}"}
        ).status_code, 401)
        self.assertEqual(self.client.post(PREFIX+"profile/login", headers=HEADERS, json=credentials).status_code, 401)
        self.client.post(PREFIX+"profile/login", headers=HEADERS,
                         json={**credentials,"password":new_password}).raise_for_status()
        self.assertIsNone(self.client.post(PREFIX+"profile/reset", headers=HEADERS,
                                          json={"email":"no-existe@example.test"}).json()["reset"])
        self.assertEqual(self.client.get(PREFIX+"registration", headers={**HEADERS, "X-REP-Registration": "0"*20}).status_code, 401)
        self.assertEqual(follow(headers)["paid"], 4500)
        self.assertFalse(self.client.get("/healthz").json()["payments_enabled"])


if __name__ == "__main__":
    unittest.main()
