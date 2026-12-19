"""Run only as python -m academy.check_enrollments on disposable local PostgreSQL."""
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://rep-plataforma.onrender.com"
API = "https://rep-academy-api.onrender.com"
PREFIX = "/api/academy/"


def run():
    # Exercise production code paths without using any deployed resource.
    admin = "qa@example.invalid"
    password = secrets.token_hex(24)
    os.environ.update(REP_ACADEMY_MODE="production", REP_ACADEMY_ADMIN=admin,
                      REP_ACADEMY_ADMIN_SECRET=password, REP_ACADEMY_PUBLIC_ORIGIN=SITE,
                      REP_ACADEMY_ORIGIN=API, REP_ACADEMY_MAIL_SECRET=secrets.token_hex(24),
                      REP_ACADEMY_MAIL_URL="https://script.google.com/macros/s/QA_ONLY/exec",
                      REP_ACADEMY_DATABASE_URL="postgresql://postgres@127.0.0.1:5432/academy_test")
    from academy import app
    from academy.test_academy import image
    assert app.DATABASE_URL == os.environ["REP_ACADEMY_DATABASE_URL"]
    app.SCHEMA = "e2e_" + secrets.token_hex(10)
    inbox = []

    def capture(url, secret, **message):
        assert message["email"].endswith("@example.test")
        inbox.append(message)
        return "accepted"

    def route_local(route):
        req = route.request
        parts = urlsplit(req.url)
        if req.url.startswith(API + PREFIX):
            headers = {k: v for k, v in req.all_headers().items()
                       if k in {"authorization", "content-type", "origin", "x-rep-academy",
                                "access-control-request-method", "access-control-request-headers"}}
            response = client.request(req.method, parts.path, headers=headers, content=req.post_data_buffer)
            route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)
        elif req.url.startswith(SITE + "/") and parts.path in {
                "/", "/academy/enrollment.html", "/academy/enrollment.js", "/academy/academy.css"}:
            route.fulfill(path=ROOT / (parts.path.lstrip("/") or "index.html"))
        else:
            route.abort()

    def staff(path, body=None, method=None, expected=200):
        result = client.request(method or ("POST" if body else "GET"), PREFIX+"admin"+path,
                                json=body, headers={"X-REP-Academy": "1"}, auth=(admin, password))
        assert result.status_code == expected, (path, result.status_code, result.text[:200])
        return result.json()

    with patch.object(app.mail, "dispatch", capture), TestClient(app.app, base_url=API) as client, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        assert len(app.BASE) == 15
        for i, (key, (group, item)) in enumerate(app.BASE.items(), 1):
            print(key, end=" ", flush=True)
            page = browser.new_page(viewport={"width": 375 if i % 2 else 1280, "height": 840},
                                    service_workers="block")
            page.set_default_timeout(6000)
            page.route("**/*", route_local)
            page.goto(SITE + "/#academy")
            link = page.locator(f'a[href="/academy/enrollment.html?programa={key}"]')
            link.click()
            expect(page.locator("#title")).to_have_text(item["title"])
            email = f"qa{i}@example.test"
            page.fill('[name=name]', "Participante QA")
            page.fill('[name=email]', email)
            member = i % 2 == 0
            if member:
                page.select_option('[name=tariff]', "member")
            page.check('[name=privacy]')
            with page.expect_response("**/api/academy/registrations") as submitted:
                page.click("#register button")
            assert submitted.value.status == 202 and submitted.value.json()["tracking"] is None
            assert inbox[-1]["email"] == email and inbox[-1]["kind"] == "verify"
            tracking = inbox[-1]["body"].splitlines()[-1]
            assert tracking.startswith(SITE + "/academy/enrollment.html?seguimiento=1#")
            page.goto(tracking)
            page.click("#verify")
            expect(page.locator("#verify")).to_be_hidden()
            headers = {"Authorization": "Bearer " + urlsplit(tracking).fragment}

            def status():
                return client.get(PREFIX + "registration", headers=headers).json()

            record = status()
            assert record["verified"] and record["title"] == item["title"]
            path = "/registration/" + record["id"]
            quote = {"action": "quote", "amount": 1, "instructions": "Transferencia simulada QA",
                     "evidence": "Importe sintético QA"}
            if member:
                staff(path, quote, expected=409)
                quote["membership_verified"] = True
            staff(path, quote)
            page.reload()
            page.fill('[name=reference]', f"TEST-{i}")
            page.fill('[name=amount]', "1")
            page.set_input_files('[name=file]', {"name": "qa.png", "mimeType": "image/png",
                                                 "buffer": image((i * 16, 60, 90))})
            page.click("#receipt button")
            expect(page.locator("#receipts")).to_contain_text("Por conciliar")
            staff(path, {"action": "enroll"}, expected=409)
            assert not status()["classroom"] and status()["paid"] == 0
            receipt, = staff(path)["receipts"]
            staff("/receipt/" + str(receipt["id"]), {"approved": True, "bank_reference": f"BANK-{i}",
                  "amount": 1, "evidence": "Conciliación ficticia"})
            staff(path, {"action": "enroll"})
            assert status()["paid"] == 100 and not status()["classroom"]
            room = f"https://classroom.google.com/c/FICTICIO{i}"
            staff("/product/" + key, {"group": group, "title": item["title"], "kind": "QA",
                  "description": "Datos de prueba", "classroom": room}, method="PUT")
            staff(path, {"action": "access", "evidence": "Invitación simulada"})
            page.reload()
            expect(page.locator("#classroom")).to_be_visible()
            expect(page.locator("#classroom")).to_have_attribute("href", room)
            detail = staff(path)
            assert {r["action"] for r in detail["audit"]} >= {
                "received", "email_verified", "quoted", "receipt_received", "payment_verified", "enrolled", "access"}
            assert [m["kind"] for m in inbox if m["email"] == email] == ["verify", "quote", "welcome"]
            assert all(m["state"] == "accepted" for m in detail["mail"])
            print("OK", flush=True)
            page.close()
        dashboard = staff("")
        assert all(dashboard["deployment"]["checks"].values())
        assert len(dashboard["report"]) == 15
        assert all(row["enrolled"] == row["registrations"] == 1 and row["sales"] == 100
                   for row in dashboard["report"])
        print("15 matrículas, 15 conciliaciones, 45 mensajes simulados")
        browser.close()


if __name__ == "__main__":
    run()
