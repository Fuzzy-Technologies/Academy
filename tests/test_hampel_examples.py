"""Exercise the stand-alone documents directly from disk, with no HTTP server."""

import json

import nbformat
import pytest
from playwright.sync_api import expect, sync_playwright

from examples.hampel.build import DEST, Build


@pytest.fixture(scope="module", autouse=True)
def Documents():
    """Build the two pages separately from the Academy catalog."""

    Build()


@pytest.fixture(name="offline")
def Offline():
    """Reject external resource requests and uncaught script errors."""

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(offline=True, viewport={"width": 1366, "height": 950})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None)

        try:
            yield page

        finally:
            browser.close()
            assert not errors


def CheckLayout(page):
    """Check font rendering and both layouts on the current document."""

    page.evaluate("document.fonts.ready")
    assert page.locator(".katex-display .katex-html").count() > 0
    assert page.locator(".katex-error").count() == 0
    assert page.evaluate("document.fonts.check('16px KaTeX_Main') && document.fonts.check('16px Fira Code')")

    for width in (320, 390, 1366):
        page.set_viewport_size({"width": width, "height": 950})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_Lab(offline):
    """Change both parameters, answer a question and compare symmetric sections."""

    page = offline
    page.goto((DEST / "Hampel-Lab.html").as_uri())
    metric = page.locator("#hampel .metric")
    expect(metric).to_have_text("6 из 75")
    CheckLayout(page)

    for window, count in ((45, 1), (75, 5)):
        page.click(f'#hampel [data-v="{window}"]')
        expect(metric).to_have_text(f"{count} из 75")

    page.press("#hampel .second", "ArrowRight")
    expect(metric).to_have_text("3 из 75")
    page.click('#hampel [data-choice="0"]')
    expect(page.locator("#hampel .feedback")).to_contain_text("порога")
    page.click('#hampel [data-choice="2"]')
    expect(page.locator("#hampel .feedback")).to_contain_text("Верно")
    page.click("#tab-wave")
    page.click("#theme")
    page.click("#en")
    CheckLayout(page)
    page.click('#wave [data-v="1"]')
    profile = page.locator("#wave .result").first
    before = profile.inner_text()
    page.click('#wave [data-v="-1"]')
    assert before == profile.inner_text()
    page.press("#wave .flat", "ArrowRight")
    assert before != profile.inner_text()
    page.press("#wave .solid", "ArrowLeft")
    page.click('#wave [data-choice="0"]')
    expect(page.locator("#wave .feedback")).to_contain_text("Correct")


def test_Notebook(offline):
    """Run real Python, recover from an error and validate an edited notebook export."""

    page = offline
    page.goto((DEST / "Hampel-Notebook.html").as_uri())
    status = page.locator("#status")
    expect(status).to_contain_text("6 / 6", timeout=60000)
    expect(page.locator("#wave .visual")).to_be_visible(timeout=20000)
    worker, = page.workers
    expect(page.locator("#compare .out")).to_contain_text("U = 5.426")
    CheckLayout(page)
    first = page.locator("#samples textarea")
    initial = first.input_value()
    first.fill(initial.replace("x = Wicks(candles)", ""))
    first.press("Shift+Enter")
    expect(page.locator("#samples .error")).to_contain_text("NameError", timeout=60000)
    first.fill(initial)
    area = page.locator("#compare textarea")
    code = area.input_value()
    area.fill(code.replace("5, 3", "6, 3"))
    area.press("Shift+Enter")
    expect(page.locator("#compare .error")).to_contain_text("ValueError", timeout=60000)
    area.fill(code.replace("5, 3", "75, 3"))
    page.click("#compare .run")
    expect(page.locator("#compare .out")).to_contain_text("U = 4.351", timeout=60000)
    page.fill("#hypothesis textarea", page.input_value("#hypothesis textarea").replace("None", "False"))
    page.click("#runAll")
    expect(page.locator("#hypothesis .feedback")).to_contain_text("Верно", timeout=60000)
    expect(page.locator("#wave .visual")).to_be_visible(timeout=20000)
    page.click("#theme")
    page.click("#en")
    CheckLayout(page)
    expect(page.locator("#hypothesis .feedback")).to_contain_text("Correct")
    assert page.workers == [worker]

    with page.expect_download() as save:
        page.click("#save")

    notebook = json.loads(save.value.path().read_text(encoding="utf-8"))
    nbformat.validate(notebook)
    assert any("prediction = False" in cell["source"] for cell in notebook["cells"])
    assert all(not cell.get("outputs") for cell in notebook["cells"])
