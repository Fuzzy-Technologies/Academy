"""Rehearse the checkout-disabled service with a fresh browser and no provider."""

import pytest
from playwright.sync_api import expect
from test_browser import Running

from academy.maintenance import Export


@pytest.mark.windows_acceptance
def test_PreviewNavigation(tmp_path):
    """Keep the open path usable when the next listed step requires unavailable access."""

    with Running(tmp_path) as (server, browser):
        merchant = server.app.merchant

        for width, lang in ((320, "ru"), (1366, "en")):
            server.app.merchant = None
            page = browser.new_page(viewport={"width": width, "height": 800}, reduced_motion="reduce")
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            home = server.origin + f"/?lang={lang}#zero"
            note = "Оплата отключена" if lang == "ru" else "Checkout is disabled"
            review = "Повторить бесплатные шаги" if lang == "ru" else "Review free steps"
            page.goto(home + "/beacon")
            expect(page.locator(".current")).to_have_attribute("data-step", "flash")
            expect(page.locator("#buy, #pay, #edit, #recover:visible")).to_have_count(0)

            for step, answer in (("flash", "2"), ("silence", "0"), ("fractions", "0.5")):
                expect(page.locator(".current")).to_have_attribute("data-step", step)
                page.locator(f'#quiz input[value="{answer}"]').press("Space")
                page.locator("#check").press("Enter")
                expect(page.locator("#feedback .ok")).to_be_visible()

                if step == "fractions":
                    expect(page.locator("#lesson-nav")).to_contain_text(note)
                    expect(page.locator("#lesson-nav .article-navigation__link--next[href]")).to_have_attribute("href", "#zero")

                page.locator("#lesson-nav .article-navigation__link--next[href]").press("Enter")

            expect(page.locator("#begin")).to_have_text(review)
            expect(page.locator("#begin")).to_have_attribute("href", "#zero/flash")
            expect(page.locator(".demo-info")).to_contain_text(note)
            closed = "Недоступно в режиме просмотра" if lang == "ru" else "Unavailable in preview"
            expect(page.locator(".step-access:not(.open)")).to_have_text([closed] * 3)

            for theme in ("dark", "light"):
                expect(page.locator("html")).to_have_attribute("data-theme", theme)
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
                page.screenshot(path=tmp_path / f"preview-{width}-{theme}.png", full_page=True, animations="disabled")
                page.click("#theme")

            page.goto(home + "/beacon")
            expect(page.locator("#body")).to_contain_text(note)
            expect(page.locator("#buy, #pay, #edit, #recover:visible")).to_have_count(0)
            expect(page.locator("#body .btn")).to_have_attribute("href", "#zero")
            page.locator("#body .btn").press("Enter")
            expect(page.locator("#begin")).to_have_text(review)
            page.click("#catalog")
            expect(page.locator("[data-start]")).to_contain_text(review)
            expect(page.locator("[data-start]")).to_have_attribute("href", "#zero/flash")
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            assert all(url.startswith(server.origin + "/") for url in requests)
            assert {url for url in requests if "/api/" in url} == {server.origin + "/api/zero/status"}
            assert not Export(server.app.db)["orders"]

            # A later status must replace the preview hint without an order or storage reset.
            server.app.merchant = merchant
            page.goto(home + "/beacon")
            expect(page.locator("#buy")).to_be_visible()
            page.click(".article-content .eyebrow a")
            expect(page.locator("#begin")).to_have_attribute("href", "#zero/beacon")
            expect(page.locator(".demo-info")).not_to_contain_text(note)
            assert not Export(server.app.db)["orders"]
            page.context.close()
