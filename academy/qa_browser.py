"""Prueba local con Playwright y Chromium. No admite destinos ni cuentas externos."""
import os
from datetime import datetime, timezone
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect


def verify_public_catalog(page, base):
    page.route("**/api/academy/catalog", lambda route: route.abort())
    page.clock.install(time=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc))
    page.goto(base + "/#academy")
    expect(page.locator("#catalog article.event-card")).to_have_count(15)
    page.get_by_role("searchbox", name="Buscar capacitación").fill("Esquemas")
    expect(page.locator("#catalog article.event-card")).to_have_count(1)

    official_forms = {
        "ehep/inscripcion": ("HAb1Ubo1CuzFcvqQA",),
        "evento/esquemas-2026": ("uSCriR43MmizmHNX8", "uGC2VEe5gVQrEZ2x5"),
        "evento/dece-2027": ("yi4CNWgJXrL74beA6", "bwD4A2SngJuw9JHT8"),
        "evento/suicidio-2026": ("8zuaZXNtex5niYML8",),
    }
    for path, form_ids in official_forms.items():
        page.goto(base + "/#" + path)
        for form_id in form_ids:
            expect(page.locator(f"main a[href='https://forms.gle/{form_id}']")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), path

    page.goto(base + "/#evento/forenses-2026")
    expect(page.get_by_text("Inscripción al directo cerrada", exact=True)).to_be_visible()
    assert page.locator("main a[href*='zoom.us']").count() == 0
    assert page.locator("main a[href*='programa=forenses-2026']").count() == 0


def exercise(page, base, width):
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
    page.goto(base + "/academy/inscripcion?programa=forenses-2026")
    modality = page.locator("[name=modality]")
    consent = page.locator("[name=package_consent]")
    expect(modality).to_have_value("Asistencia gratuita")
    expect(consent).to_be_hidden()
    modality.select_option(label="Paquete académico opcional")
    expect(consent).to_be_visible()
    assert consent.evaluate("c=>c.required && !c.checked")
    consent.check()
    modality.select_option(label="Asistencia gratuita")
    expect(consent).not_to_be_checked()
    expect(consent).to_be_hidden()
    for program in ("ehep", "esquemas-2026", "forenses-2026"):
        page.goto(base + "/academy/inscripcion?programa=" + program)
        expect(page.locator("#register [name=email]")).to_have_value(email)
        submit("register", privacy=True)
        page.get_by_text("Abrir seguimiento", exact=True).click()
        expect(page.locator("#tracking")).to_be_visible()
    page.goto(base + "/academy/perfil")
    expect(page.locator("#profile-registrations li")).to_have_count(3)
    page.click("#profile-logout")
    submit("profile-reset", email=email)
    page.get_by_role("link", name="Restablecer contraseña", exact=True).click()
    submit("profile-reset-complete", password=password + " nueva")
    submit("profile-login", email=email, password=password + " nueva")
    expect(page.locator("#profile-registrations li")).to_have_count(3)
    print(width, "OK")


def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        base = "http://127.0.0.1:" + port
        env = {k: v for k, v in os.environ.items() if not k.startswith("REP_")}
        env.update(REP_ACADEMY_MODE="preview", REP_ACADEMY_ORIGIN=base,
                   REP_ACADEMY_PROFILES="1", REP_ACADEMY_DB=str(Path(temp)/"test.sqlite"))
        # La vigencia de los programas se ensaya en la víspera del congreso.
        runner = """
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
import sys
import uvicorn
from academy import app
with patch.object(app, "datetime", wraps=datetime) as clock:
    clock.now.return_value = datetime(2026, 12, 18, tzinfo=ZoneInfo("America/Guayaquil"))
    uvicorn.run(app.app, host="127.0.0.1", port=int(sys.argv[1]), access_log=False)
"""
        server = subprocess.Popen([sys.executable, "-c", runner, port],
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
            for width in (390, 1366):
                page = browser.new_page(viewport={"width": width, "height": 844})
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
                exercise(page, base, width)
                page.close()
                page = browser.new_page(viewport={"width": width, "height": 844})
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
                verify_public_catalog(page, base)
                page.close()
            browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
