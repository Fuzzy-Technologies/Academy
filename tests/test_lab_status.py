"""Check isolated Python runs, progress and cancellation in real Chromium."""

import json

import pytest
from playwright.sync_api import expect
from test_browser import Running

from academy.build import DIST, Read


def HoldRequest(page, pattern):
    """Wait for interception before checking the number of runtime requests."""

    held = []

    def Hold(route):
        """Keep the request pending until the test releases it."""

        held.append(route)
        page.evaluate("document.documentElement.dataset.runtimeHeld = 'yes'")

    page.route(pattern, Hold)
    page.click("#run")
    expect(page.locator("html")).to_have_attribute("data-runtime-held", "yes")
    return held


def OpenLab(server, browser, lang):
    """Unlock a synthetic lab and record even transient progress and status changes."""

    page = browser.new_page(reduced_motion="reduce")
    page.goto(server.origin + f"/?lang={lang}#zero/beacon")

    for control in ("#buy", "#pay", "#saved"):
        page.click(control)

    page.wait_for_selector("#edit")
    page.evaluate("""() => {
        const status = document.querySelector('#lab-status');
        const progress = document.querySelector('#progress');
        window.states = [];
        window.changes = [];
        new MutationObserver(() => changes.push(progress.textContent)).observe(progress, {childList:true});
        new MutationObserver(() => {
            states.push([status.dataset.state, status.classList.contains('ok'), progress.textContent]);
        }).observe(status, {attributeFilter:['data-state']});
    }""")
    return page


def test_LabCheckStates(tmp_path, free_navigation):
    """Hold startup, reject duplicate clicks, then check a failed and a successful worker run."""

    with Running(tmp_path, free_navigation) as (server, browser):
        page = OpenLab(server, browser, "en")
        status = page.locator("#output").get_by_role("status")
        expect(status).to_have_attribute("aria-atomic", "true")
        starter = page.input_value("#edit")
        # A notebook can post arbitrary messages while the checker is still running.
        page.fill("#edit", 'from js import postMessage\npostMessage("debug")\n' + starter)
        page.evaluate("states.length = 0")
        held = HoldRequest(page, "**/runtime.json")
        page.dispatch_event("#run", "click")
        expect(page.locator("#run")).to_be_disabled()
        expect(status).to_have_text("Starting Python in your browser…")
        expect(page.locator("#output .ok")).to_have_count(0)
        expect(page.locator("#progress")).to_contain_text("0/6")
        assert len(held) == 1
        held[0].continue_()
        # Keep interception enabled until Chromium finishes the burst of chunk requests.
        expect(status).to_have_attribute("data-state", "failed", timeout=30000)
        expect(status).to_contain_text("len(values)")
        assert len(held) == 1
        page.unroute("**/runtime.json")
        assert page.evaluate("states") == [
            [state, False, "Completed · 0/6"] for state in ("starting", "running", "failed")
        ]
        assert page.evaluate("changes") == []

        code = starter.replace("return sum(values)", "return sum(values) / len(values)")
        page.fill("#edit", code)

        for _ in range(2):
            page.evaluate("states.length = 0")
            page.click("#run")
            expect(status).to_have_attribute("data-state", "passed", timeout=30000)
            expect(page.locator("#output .ok")).to_contain_text("Both checks passed")
            assert page.evaluate("states.map(([state, ok]) => [state, ok])") == [
                ["starting", False], ["running", False], ["passed", True]
            ]
            assert page.evaluate("changes") == ["Completed · 1/6"]
            expect(page.locator("iframe")).to_have_count(0)


@pytest.mark.parametrize("chunk", [False, True])
def test_LabStartupTimeout(tmp_path, chunk, free_navigation):
    """Cancel a stalled manifest or chunk before retrying the same exercise."""

    with Running(tmp_path, free_navigation) as (server, browser):
        page = OpenLab(server, browser, "en")
        page.clock.install()
        script = Read(DIST / "public" / "runtime.json")["pyodide.js"][0]
        pattern = "**/" + (script if chunk else "runtime.json")
        source = page.input_value("#edit").replace("return sum(values)", "return sum(values) / len(values)")
        page.fill("#edit", source)
        held = HoldRequest(page, pattern)
        status = page.locator("#lab-status")
        expect(status).to_have_attribute("data-state", "starting")
        assert len(held) == 1

        with page.expect_event("requestfailed", predicate=lambda req: req == held[0].request):
            page.clock.fast_forward(30_001)

        expect(status).to_contain_text("too long to start")
        expect(page.locator("#run")).to_be_enabled()
        expect(page.locator("iframe")).to_have_count(0)
        assert page.evaluate("changes") == []
        page.unroute(pattern)
        page.click("#run")
        expect(status).to_have_attribute("data-state", "passed", timeout=30000)
        assert page.evaluate("changes") == ["Completed · 1/6"]


def test_LabInterrupted(tmp_path, free_navigation):
    """Interrupt the real worker at its running event, including an edit undone before the result."""

    with Running(tmp_path, free_navigation) as (server, browser):
        page = OpenLab(server, browser, "ru")
        page.click("#theme")
        code = page.input_value("#edit").replace("return sum(values)", "return sum(values) / len(values)")
        page.fill("#edit", code)
        page.evaluate("""() => {
            const status = document.querySelector('#lab-status');
            const editor = document.querySelector('#edit');
            let edited = false;
            new MutationObserver(() => {
                if (status.dataset.state !== 'running') return;
                if (edited) {
                    document.querySelector('[data-step="drift"]').click();
                    return;
                }
                edited = true;
                const original = editor.value;
                for (const text of [original + '# edit', original]) {
                    editor.value = text;
                    editor.dispatchEvent(new Event('input'));
                }
            }).observe(status, {attributeFilter:['data-state']});
        }""")
        page.click("#run")
        expect(page.locator("#lab-status")).to_contain_text("Код изменён", timeout=30000)
        expect(page.locator("#edit")).to_have_value(code)
        expect(page.locator("#run")).to_be_enabled()
        expect(page.locator("iframe, #output .ok")).to_have_count(0)
        page.click("#run")
        expect(page.locator(".current")).to_have_attribute("data-step", "drift", timeout=30000)
        expect(page.locator("#lab-status")).to_have_attribute("data-state", "idle")
        expect(page.locator("#progress")).to_contain_text("0/6")
        assert page.evaluate("changes") == []
        expect(page.locator("iframe, #output .ok")).to_have_count(0)


def test_LabStartupFailure(tmp_path, free_navigation):
    """A missing runtime leaves the notebook readable and downloadable at phone width."""

    with Running(tmp_path, free_navigation) as (server, browser):
        page = OpenLab(server, browser, "ru")
        page.route("**/runtime.json", lambda route: route.abort())
        page.click("#run")
        expect(page.locator("#lab-status")).to_contain_text("Не удалось запустить Python")
        expect(page.locator("#run")).to_be_enabled()
        assert page.evaluate("states.map(entry => entry[0])") == ["starting", "failed"]
        assert page.evaluate("changes") == []
        page.set_viewport_size({"width": 375, "height": 812})
        expect(page.locator("#run")).to_be_hidden()
        expect(page.locator("#edit")).to_be_visible()
        assert page.evaluate("document.body.scrollWidth <= innerWidth")

        with page.expect_download() as download:
            page.click("#download")

        notebook = json.loads(download.value.path().read_bytes())
        assert notebook["cells"][-1]["source"] == page.input_value("#edit")
