"""Real offline Chromium walkthrough, including Python/WebAssembly."""

import json
import threading
from contextlib import contextmanager

from playwright.sync_api import expect, sync_playwright

from academy.maintenance import Export, Revoke
from academy.serve import Create
from academy.store import SQLite


@contextmanager
def Running(tmp_path):
    """Use a fresh loopback server and forbid external requests during the journey."""

    with Create(port=0, store=SQLite(tmp_path / "test.db")) as server, sync_playwright() as pw:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch()

        try:
            yield server, browser

        finally:
            browser.close()
            server.shutdown()
            thread.join()


def test_MobileRetryAndRead(tmp_path):
    """A phone-sized touch browser can answer, retry and download without Python."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
        page.goto(server.origin)
        page.tap("#ru")
        page.tap(".hero a")
        page.tap('[value="15"]')
        page.tap("#check")
        expect(page.locator("#feedback")).to_contain_text("15")
        page.tap('[value="5"]')
        page.tap("#check")
        expect(page.locator("#feedback")).to_contain_text("Верно")
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        page.tap("#feedback a")
        page.tap("#buy")
        expect(page.locator("#body")).to_contain_text("Ждём подтверждения")
        page.tap("#reject")
        expect(page.locator("#body")).to_contain_text("Платёж не прошёл")
        page.tap("#buy")
        page.tap("#pay")
        page.tap("#saved")
        expect(page.locator("#run")).to_be_hidden()
        expect(page.locator("#download")).to_be_visible()
        assert page.evaluate("document.body.scrollWidth <= innerWidth")

        with page.expect_download() as download:
            page.tap("#download")

        assert download.value.suggested_filename == "beacon-ru.ipynb"


def test_UnaidedCourse(tmp_path):
    """Run the actual student cells and exercise recovery and revocation."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page()
        requests = []
        page.on("request", lambda r: requests.append(r.url))
        page.goto(server.origin)
        page.click(".hero a")
        page.click('[value="3"]')
        page.click("#check")
        expect(page.locator("#feedback")).to_contain_text("Share")
        page.click('[value="5"]')
        page.click("#check")
        page.click("#feedback a")
        page.click("#buy")
        page.click("#pay")
        key = page.inner_text("#key")
        page.click("#saved")
        page.click("#run")
        expect(page.locator("#output")).to_contain_text("28", timeout=30000)
        expect(page.locator("#output")).to_contain_text("len(values)")
        initial = page.input_value("#edit")
        solution = initial.replace("return sum(values)", "return sum(values) / len(values)")
        page.fill("#edit", solution)
        page.click("#ru")
        expect(page.locator("#edit")).to_have_value(solution)
        page.reload()
        expect(page.locator("#edit")).to_have_value(solution)
        page.click("#run")
        expect(page.locator("#output .ok")).to_contain_text("Обе проверки", timeout=30000)
        expect(page.locator("#output pre")).to_contain_text("7.0")

        with page.expect_download() as download:
            page.click("#download")

        book = json.loads(download.value.path().read_bytes())
        assert book["cells"][2]["source"] == solution
        assert key not in page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
        assert all(key not in url and url.startswith(server.origin) for url in requests if url.startswith("http"))
        assert page.evaluate("document.cookie") == ""
        assert page.locator("iframe").count() == 0
        page.click('[data-step="watch"]')
        page.check('[value="peak"]')
        page.fill('[name="shift"]', "26")
        page.click("#submit")
        expect(page.locator("#score")).to_contain_text("0 / 2")
        expect(page.locator("#score a")).to_have_count(2)
        page.check('[value="count"]')
        page.fill('[name="shift"]', "6,5")
        page.click("#submit")
        expect(page.locator(".success")).to_contain_text("Курс пройден")

        other = browser.new_page()
        other.goto(server.origin + "/#zero/watch")
        expect(other.locator("#buy")).to_be_visible()
        other.click("#have")
        other.fill("#token", key)
        other.click("#restore button")
        expect(other.locator("#exam")).to_be_visible()
        other.click('[data-step="beacon"]')
        expect(other.locator("#edit")).to_have_value(initial)
        other.click("#ru")
        expect(other.locator("#edit")).to_have_value(initial)
        db = server.app.db
        invoice = Export(db)["orders"][0]["id"]
        db.Run(lambda tx: Revoke(tx, invoice))
        other.reload()
        expect(other.locator("#body")).to_contain_text("Доступ отозван")
        assert page.request.get(server.origin + "/api/zero/files/beacon-en.ipynb").status == 403
