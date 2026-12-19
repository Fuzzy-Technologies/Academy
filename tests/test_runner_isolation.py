"""Verify the synthetic lab boundary in Chromium without contacting an external service."""

import time

from playwright.sync_api import expect
from test_browser import Running

from academy.build import DIST, Read
from academy.maintenance import Export, Revoke


def WaitForCleanup(page):
    """Worker destruction is reported asynchronously after the frame is detached."""

    expect(page.locator("iframe")).to_have_count(0)
    deadline = time.monotonic() + 3

    while page.workers and time.monotonic() < deadline:
        page.wait_for_timeout(20)

    assert not page.workers


def CheckSandbox(frame, probe):
    """Verify both the declared policy and Chromium's enforcement on a local URL."""

    assert frame and frame.evaluate("origin === 'null'")
    policy = frame.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute("content")
    directives = {part.strip() for part in policy.split(";")}
    assert {"default-src 'none'", "worker-src blob:", "connect-src 'none'"} <= directives
    assert frame.evaluate("""() => {
        try { document.cookie; return false; } catch (e) { return e.name === 'SecurityError'; }
    }""")
    frame.evaluate("""async url => {
        addEventListener('securitypolicyviolation', e => window.blockedDirective = e.effectiveDirective,
            {once: true});
        try { await fetch(url); } catch {}
    }""", probe)
    frame.wait_for_function("window.blockedDirective === 'connect-src'", timeout=3000)


def test_RunnerIsolation(tmp_path, free_navigation):
    """Keep the parent session, network and entitlements separate from local Python results."""

    public = DIST / "public"
    manifest = Read(public / "runtime.json")
    sizes = {name: sum((public / part).stat().st_size for part in parts) for name, parts in manifest.items()}

    with Running(tmp_path, free_navigation) as (server, browser):
        page = browser.new_page(reduced_motion="reduce")
        probe = server.origin + "/isolation-test"
        notebook = server.origin + "/api/zero/files/beacon-en.ipynb"
        runtime = {server.origin + "/" + part for parts in manifest.values() for part in parts}
        runtime.add(server.origin + "/runtime.json")
        fetched, blocked = set(), []

        def Loopback(route):
            """Reject all probe traffic and require the parent to load the local runtime."""

            request = route.request

            if request.url == probe or not request.url.startswith(server.origin + "/"):
                blocked.append("unexpected request")
                route.abort()

            elif request.url in runtime and request.frame != page.main_frame:
                blocked.append("unexpected runtime client")
                route.abort()

            else:
                if request.url in runtime:
                    fetched.add(request.url)

                route.continue_()

        page.route("**/*", Loopback)
        # Inspect the handoff before the buffers are transferred. Never report payload values.
        page.add_init_script("""if (parent !== window) addEventListener('message', ({data}) => {
            const sizes = Object.fromEntries(Object.entries(data.files).map(([k, v]) => [k, v.byteLength]));
            window.matchesInput = expected =>
                Object.keys(data).sort().join(',') === 'code,entry,files,tests' &&
                data.code === expected.code && data.entry === expected.entry &&
                JSON.stringify(data.tests) === JSON.stringify(expected.tests) &&
                Object.keys(sizes).length === Object.keys(expected.sizes).length &&
                Object.keys(sizes).every(k => sizes[k] === expected.sizes[k]);
        }, {once: true})""")
        page.goto(server.origin + "/?lang=en#zero/beacon")
        assert page.request.get(notebook).status == 403

        for control in ("#buy", "#pay", "#saved"):
            page.click(control)

        source = page.input_value("#edit").replace("return sum(values)", "return sum(values) / len(values)")
        assert page.request.get(notebook).status == 200
        page.evaluate("document.cookie='isolation=synthetic'")
        assert page.evaluate("document.cookie.includes('isolation=synthetic')")
        page.clock.install()
        # Keep the first run busy briefly while advancing the parent's clock to its actual deadline.
        busy = "import time\nend = time.monotonic() + 10\nwhile time.monotonic() < end:\n    pass\n" + source
        page.fill("#edit", busy)

        with page.expect_event("worker") as started:
            page.click("#run")

        first = started.value
        assert fetched == runtime
        assert page.locator("iframe").get_attribute("sandbox") == "allow-scripts"
        frame = page.frame(url=server.origin + "/runner.html")
        CheckSandbox(frame, probe)

        lab = DIST / "paid" / "zero"
        setup = Read(lab / "beacon-en.ipynb")["cells"][1:-1]
        spec = Read(lab / "beacon.json")
        code = "\n".join([cell["source"] for cell in setup] + [busy])
        payload_matches = frame.evaluate("expected => window.matchesInput(expected)", {
            "code": code, "entry": spec["function"], "tests": spec["examples"], "sizes": sizes,
        })
        assert payload_matches

        expect(page.locator("#lab-status")).to_have_attribute("data-state", "running", timeout=30000)
        page.clock.fast_forward(20_001)
        expect(page.locator("#output")).to_contain_text("Time limit reached")
        expect(page.locator("#progress")).to_contain_text("0/6")
        WaitForCleanup(page)

        # A language change replaces this lesson while Python is still running.
        with page.expect_event("worker") as interrupted:
            page.click("#run")

        assert interrupted.value != first
        page.click("#ru")
        expect(page.locator("html")).to_have_attribute("lang", "ru")
        expect(page.locator("#edit")).to_have_value(busy)
        WaitForCleanup(page)
        page.clock.fast_forward(20_001)
        expect(page.locator("#progress")).to_contain_text("0/6")
        expect(page.locator("#lab-status")).to_have_attribute("data-state", "idle")
        expect(page.locator("#lab-status")).to_be_empty()
        expect(page.locator("#output pre")).to_be_hidden()
        page.click("#en")
        expect(page.locator("html")).to_have_attribute("lang", "en")
        expect(page.locator("#edit")).to_have_value(busy)

        # Revocation must remain authoritative even when a downloaded exercise passes locally.
        database = server.app.db
        order, = Export(database)["orders"]
        database.Run(lambda tx: Revoke(tx, order["id"]))
        assert page.request.get(notebook).status == 403
        page.fill("#edit", f"""from js import globalThis, XMLHttpRequest
print("isolated", globalThis.origin == "null" and not hasattr(globalThis, "document"))
request = XMLHttpRequest.new()
request.open("GET", "{probe}", False)
try:
    request.send()
except Exception:
    print("offline")
""" + source)

        with page.expect_event("worker") as restarted:
            page.click("#run")

        assert restarted.value != first
        expect(page.locator("#output")).to_contain_text("Both checks passed", timeout=30000)
        expect(page.locator("#output pre")).to_contain_text("isolated True")
        expect(page.locator("#output pre")).to_contain_text("offline")
        expect(page.locator("#progress")).to_contain_text("1/6")
        WaitForCleanup(page)
        assert not blocked
        assert page.request.get(notebook).status == 403
        assert [row["status"] for row in Export(database)["orders"]] == ["revoked"]
