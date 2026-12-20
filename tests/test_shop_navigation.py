"""Reproduce an interrupted shop read on a localized first visit without external requests."""

import pytest
from playwright.sync_api import expect
from test_browser import Running


@pytest.mark.windows_acceptance
def test_InterruptedShop(tmp_path):
    """Retry a transient shop GET only once and leave invalid responses to manual recovery."""

    with Running(tmp_path) as (server, browser):
        for fault, attempts, success in (("reset", 2, True), (503, 2, True), (503, 2, False),
                                         (404, 1, False), ("malformed", 1, False), ("shape", 1, False)):
            page = browser.new_page(reduced_motion="reduce", locale="en-GB")
            calls = []
            posts = []
            page.on("request", lambda r: posts.append(r.method) if r.method != "GET" else None)

            def Interrupt(route):
                """Serve the real second response only for a recoverable interruption."""

                calls.append(route.request.method)

                if success and len(calls) == 2:
                    route.continue_()

                elif fault == "reset":
                    route.abort("connectionreset")

                elif fault in ("malformed", "shape"):
                    route.fulfill(content_type="application/json", body="[" if fault == "malformed" else "[]")

                else:
                    route.fulfill(status=fault, body="")

            page.route(server.origin + "/shop.json", Interrupt)
            page.goto(server.origin + "/?lang=ru#shop")

            if success:
                expect(page.locator(".store h1")).to_have_text("Магазин")
                expect(page.locator(".product")).to_have_count(4)
                expect(page.locator("#reload")).to_have_count(0)

            else:
                expect(page.locator("#reload")).to_have_text("Обновить")
                expect(page.locator(".product")).to_have_count(0)

            assert calls == ["GET"] * attempts and not posts
            page.context.close()


def test_ShopNavigationInFlight(tmp_path):
    """Share one in-flight request across language changes and discard delayed errors after leaving."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(reduced_motion="reduce")
        held = []

        def Hold(route):
            """Signal arrival after storing the route, without using a timer."""

            held.append(route)
            page.evaluate("n => document.body.dataset.held = n", len(held))

        page.route(server.origin + "/shop.json", Hold)
        page.goto(server.origin + "/?lang=ru#shop")
        expect(page.locator("body")).to_have_attribute("data-held", "1")
        page.click("#en")
        assert len(held) == 1
        held[0].continue_()
        expect(page.locator(".store h1")).to_have_text("Shop")
        page.click("#catalog")
        expect(page.locator(".shop-link")).to_be_visible()

        page.click(".shop-link")
        expect(page.locator("body")).to_have_attribute("data-held", "2")
        assert len(held) == 2
        page.click("#catalog")
        expect(page.locator(".shop-link")).to_be_visible()

        # Wait for the application to consume the failure. Chromium can discard an unread 404 body.
        page.evaluate("() => { window.shopResult = shopLoad.then(() => 'loaded', () => 'rejected'); }")
        held[-1].fulfill(status=404, body="")
        assert page.evaluate("() => window.shopResult") == "rejected"
        expect(page.locator(".shop-link")).to_be_visible()
        expect(page.locator("#reload")).to_have_count(0)
