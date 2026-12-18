"""Rehearse a disabled-by-default switch with an in-memory browser receiver."""

import json

from playwright.sync_api import expect
from test_browser import Running

from academy.build import DIST, ROOT


def test_OptionalPublicMetrics(tmp_path):
    """Keep forms, private pages and non-consenting views outside the receiver."""

    script = ROOT / "prototypes/public-metrics.js"
    assert not (DIST / "public" / script.name).exists()

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(reduced_motion="reduce")
        intercepted = []
        outside = []
        receiver = server.origin + "/metrics-demo-receiver"

        def LocalOnly(route):
            """Record only synthetic events and prevent any external traffic."""

            request = route.request

            if request.url == receiver:
                intercepted.append(request)
                route.fulfill(status=204)

            elif request.url == server.origin + "/" + script.name:
                route.fulfill(path=script, content_type="application/javascript")

            elif request.url.startswith(server.origin + "/"):
                route.continue_()

            else:
                outside.append(request.resource_type)
                route.abort()

        page.route("**/*", LocalOnly)
        page.goto(server.origin + "/?lang=ru#catalog")
        expect(page.locator(".shop-link")).to_be_visible()
        expect(page.locator("#metrics-demo")).to_have_count(0)
        page.add_script_tag(url="/" + script.name)
        panel = page.locator("#metrics-demo")
        panel.get_by_text("Отказаться").press("Enter")
        page.goto(server.origin + "/#preview/algebra")
        expect(page.locator(".announcement")).to_be_visible()
        page.locator("#en").press("Enter")
        expect(panel.get_by_text("Allow", exact=True)).to_be_visible()
        assert not intercepted
        page.evaluate("document.cookie='fixture=private'")

        with page.expect_response(receiver):
            panel.get_by_text("Allow", exact=True).press("Enter")

        page.goto(server.origin + "/#zero/beacon")
        expect(page.locator("#buy")).to_be_visible()
        expect(panel).to_be_hidden()
        page.click("#recover")
        page.fill("#token", "synthetic")
        page.click("#close")
        assert len(intercepted) == 1

        with page.expect_response(receiver):
            page.click("#catalog")

        # The app can replace a payment fragment with the catalog during the same event.
        for result in ("success", "fail"):
            landing = page.evaluate("""result => new Promise(resolve => {
                addEventListener('hashchange', () => resolve(location.hash), {once:true});
                location.hash = result;
            })""", result)
            assert landing == "#catalog"
            expect(page.locator(".shop-link")).to_be_visible()
            expect(page).to_have_url(server.origin + "/#catalog")

        assert len(intercepted) == 2

        panel.get_by_text("Withdraw consent").press("Enter")
        page.goto(server.origin + "/#preview/algebra")
        expect(page.locator(".announcement")).to_be_visible()
        page.reload()
        expect(page.locator(".announcement")).to_be_visible()
        assert not outside
        assert [json.loads(r.post_data) for r in intercepted] == [
            {"event": "announcement_view"}, {"event": "catalog_view"},
        ]
        assert all(r.method == "POST" and not {"cookie", "referer"} & r.all_headers().keys() for r in intercepted)
