"""Ensayo HTTP de matrícula y conciliación de EHEP y Esquemas con datos ficticios."""
import os
from io import BytesIO
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from urllib.parse import parse_qs, urlsplit

from PIL import Image
from playwright.sync_api import sync_playwright, expect

from qa_browser import verify_public_catalog

ADMIN = "finanzas@example.test"
API_ADMIN = "/api/academy/admin"


def exercise(page, base, width, admin):
    email = f"qa{width}@example.test"
    password = "Prueba local 2026"
    page.set_default_timeout(6000)
    page.goto(base + "/academy/perfil")

    def submit(form, **fields):
        panel = page.locator("#" + form)
        for key, value in fields.items():
            field = panel.locator(f"[name={key}]")
            if value is True:
                field.check()
            else:
                field.fill(value)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), form
        panel.locator("button").click()

    submit("profile-create", name="Ensayo local", email=email, password=password, privacy=True)
    page.get_by_text("Activar mi perfil", exact=True).click()
    submit("profile-activate", password=password)
    expect(page.locator("#profile-summary")).to_be_visible()

    def register(program, modality=None):
        page.goto(base + "/academy/inscripcion?programa=" + program)
        expect(page.locator("#register [name=email]")).to_have_value(email)
        if modality:
            page.locator("#register [name=modality]").select_option(label=modality)
        submit("register", privacy=True)
        page.get_by_text("Abrir seguimiento", exact=True).click()
        expect(page.locator("#tracking")).to_be_visible()
        return parse_qs(urlsplit(page.url).query)["solicitud"][0]

    def review(record, action, **fields):
        return admin.post(API_ADMIN + "/registration/" + record, data={"action": action, **fields})

    def approve_quote(record, amount, *, action="quote", periods=()):
        expect(page.locator("#receipt")).to_be_hidden()
        expect(review(record, action, amount=amount, instructions="Transferencia ficticia de QA",
                      periods=list(periods))).to_be_ok()
        page.reload()
        expect(page.locator("#receipt")).to_be_visible()
        expect(page.locator("#receipt [name=amount]")).to_have_value(f"{amount:.2f}")
        for period in periods:
            month = {"11": "noviembre", "12": "diciembre", "01": "enero"}[period[5:]]
            expect(page.locator("#receipt-periods")).to_contain_text(month)

    def reconcile(record, amount, sequence, color):
        buffer = BytesIO()
        Image.new("RGB", (width//10, 32), color).save(buffer, "PNG")
        receipt = page.locator("#receipt")
        receipt.locator("[name=reference]").fill(f"QA-{width}-{sequence}")
        receipt.locator("[name=file]").set_input_files({
            "name": "comprobante-ficticio.png", "mimeType": "image/png", "buffer": buffer.getvalue(),
        })
        receipt.get_by_role("button", name="Registrar comprobante").click()
        expect(page.locator("#receipts")).to_contain_text("Por conciliar")
        assert review(record, "enroll").status == 409
        response = admin.get(API_ADMIN + "/registration/" + record)
        expect(response).to_be_ok()
        pending = [row for row in response.json()["receipts"] if row["state"] == "pending"]
        assert len(pending) == 1
        expect(admin.post(API_ADMIN + "/receipt/" + str(pending[0]["id"]), data={
            "approved": True, "bank_reference": f"SINTETICO-{width}-{sequence}", "amount": amount,
            "evidence": "Conciliación ficticia en QA",
        })).to_be_ok()
        page.reload()
        expect(page.locator("#receipts")).to_contain_text("Verificado")

    ehep = register("ehep")
    unauthenticated = admin.get("/api/academy/registration", headers={"X-REP-Registration": ehep})
    assert unauthenticated.status == 401
    expect(page.locator("#classroom")).to_be_hidden()
    approve_quote(ehep, 30)
    reconcile(ehep, 30, 1, "blue")
    expect(review(ehep, "enroll")).to_be_ok()
    expect(review(ehep, "access", evidence="Invitación ficticia en QA")).to_be_ok()
    page.reload()
    expect(page.locator("#classroom")).to_have_attribute("href", "https://classroom.google.com/c/EHEP-FICTICIO")
    expect(page.locator("#access-end")).to_be_visible()

    esquemas = register("esquemas-2026", "Mensualidad")
    assert esquemas != ehep
    approve_quote(esquemas, 30, periods=("2026-11", "2026-12"))
    reconcile(esquemas, 30, 2, "green")
    expect(review(esquemas, "enroll")).to_be_ok()
    page.reload()
    expect(page.locator("#state")).to_contain_text("Matrícula confirmada")
    approve_quote(esquemas, 15, action="monthly_quote", periods=("2027-01",))
    reconcile(esquemas, 15, 3, "red")
    expect(page.locator("#periods li")).to_have_count(3)
    expect(page.locator("#periods li").filter(has_text="Abono verificado")).to_have_count(3)
    assert register("esquemas-2026", "Mensualidad") == esquemas

    page.goto(base + "/academy/perfil")
    expect(page.locator("#profile-registrations li")).to_have_count(2)
    page.click("#profile-logout")
    submit("profile-reset", email=email)
    page.get_by_role("link", name="Restablecer contraseña", exact=True).click()
    submit("profile-reset-complete", password=password + " nueva")
    submit("profile-login", email=email, password=password + " nueva")
    expect(page.locator("#profile-registrations li")).to_have_count(2)
    print(f"Chromium {width}px: EHEP, Esquemas y recuperación aprobados")


def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        base = "http://127.0.0.1:" + port
        secret = secrets.token_urlsafe(36)
        dsn = os.environ.get("REP_ACADEMY_BROWSER_TEST_DSN", "")
        if dsn and (urlsplit(dsn).hostname not in {"localhost", "127.0.0.1"}
                    or urlsplit(dsn).path != "/academy_browser_qa"):
            raise ValueError("El navegador requiere una base PostgreSQL desechable de QA en loopback.")
        env = {k: v for k, v in os.environ.items() if not k.startswith("REP_")}
        env.update(REP_ACADEMY_MODE="preview", REP_ACADEMY_ORIGIN=base,
                   REP_ACADEMY_QA_PILOT="1", REP_ACADEMY_DB=str(Path(temp)/"test.sqlite"),
                   REP_ACADEMY_ADMIN=ADMIN, REP_ACADEMY_ADMIN_SECRET=secret, REP_ACADEMY_DATABASE_URL=dsn)
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "academy.app:app",
                                   "--host", "127.0.0.1", "--port", port, "--no-access-log"],
                                  cwd=Path(__file__).resolve().parents[1], env=env)
        try:
            for _ in range(80):
                if server.poll() is not None:
                    raise RuntimeError("No inició la API local")
                try:
                    with urlopen(base + "/healthz", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(.1)
            else:
                raise TimeoutError("API local sin respuesta")
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            admin = pw.request.new_context(base_url=base,
                http_credentials={"username": ADMIN, "password": secret},
                extra_http_headers={"X-REP-Academy": "1"})
            health = admin.get("/healthz").json()
            assert health["preview"] and health["payments_enabled"] is False
            assert health["database"] == ("postgresql" if dsn else "sqlite")
            ehep = admin.get(API_ADMIN + "/product/ehep").json()
            expect(admin.put(API_ADMIN + "/product/ehep", data={
                **ehep, "generalPrice": 30, "classroom": "https://classroom.google.com/c/EHEP-FICTICIO",
            })).to_be_ok()
            for width in (390, 1366):
                page = browser.new_page(viewport={"width": width, "height": 844})
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
                exercise(page, base, width, admin)
                page.close()
                page = browser.new_page(viewport={"width": width, "height": 844})
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
                verify_public_catalog(page, base)
                page.close()
            browser.close()
            admin.dispose()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
