"""Offline Chromium check. Run from the repository root with Playwright installed."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

html = (Path(__file__).resolve().parents[1] / "index.html").read_text()
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    for width in (375, 1280):
        page = browser.new_page(viewport={"width": width, "height": 810})

        def local(route):
            if route.request.resource_type == "document":
                route.fulfill(content_type="text/html", body=html)
            elif route.request.url.endswith("/api/academy/catalog"):
                route.fulfill(json={"preview": True, "changes": []})
            else:
                route.abort()

        page.on("pageerror", lambda error: print(error))
        page.route("**/*", local)
        page.goto("http://localhost/#academy")
        page.wait_for_function("academyReady",timeout=5000)
        keys = page.evaluate("data.events.concat(data.courses).map(i=>i.id)")
        assert len(keys) == len(set(keys)) >= 15
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        for key in keys:
            card = page.locator(".event-card").filter(
                has=page.locator(f'a[href$="/{key}"], a[href="#{key}"]'))
            assert card.count() == 1, key
            link = card.get_by_role("link", name="Inscribirme", exact=True)
            if page.evaluate("id=>academyCanEnroll(academicRecord(id))", key):
                assert link.get_attribute("href") == "/academy/inscripcion?programa=" + key
            else:
                assert not link.count()
        page.evaluate("""()=>{
            const item=data.events.find(i=>i.id==='esquemas-2026');
            item.endDate='2000-01-01';
            item.recordingsAvailable=false;
            filterCatalog();
        }""")
        event = page.locator('.event-card').filter(has=page.locator('a[href="#evento/esquemas-2026"]'))
        assert event.get_by_text("Inscripciones cerradas").count() == 1
        page.evaluate("academicRecord('esquemas-2026').recordingsAvailable=true;filterCatalog()")
        assert event.get_by_text("Inscribirme").count() == 1
        print(width, len(keys), "OK")
        page.close()
    # Simulate the public origin entirely offline, including the CORS preflight.
    assets = Path(__file__).resolve().parent
    for preview in (True, False, None):
        page = browser.new_page()
        origin = "https://rep-plataforma.onrender.com"

        def public_form(route):
            url = route.request.url
            if url.startswith(origin + "/academy/enrollment.html?"):
                route.fulfill(path=assets / "enrollment.html")
            elif url == origin + "/academy/enrollment.js":
                route.fulfill(path=assets / "enrollment.js")
            elif url.endswith("/api/academy/offer/ehep"):
                route.fulfill(headers={"Access-Control-Allow-Origin": origin,
                                       "Access-Control-Allow-Headers": "X-REP-Academy"},
                              json={"title": "EHEP", "modalities": ["Virtual"],
                                    "general": 3000, "member": 2000, "preview": preview})
            else:
                route.abort()

        page.route("**/*", public_form)
        page.goto(origin + "/academy/enrollment.html?programa=ehep")
        if preview is False:
            page.locator("#register").wait_for(timeout=5000)
            assert "Miembros" in page.locator("#prices").inner_text()
        else:
            page.locator("#message").wait_for(timeout=5000)
            assert "no está habilitada" in page.locator("#message").inner_text()
            assert page.locator("#register").is_hidden()
        page.close()
    browser.close()
