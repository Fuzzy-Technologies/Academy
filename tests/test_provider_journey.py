"""Rehearse a signed Test checkout on loopback. No external merchant or cloud is contacted."""

import hashlib
import threading
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from playwright.sync_api import expect, sync_playwright

from academy.cloud import AuthorizeOrder
from academy.maintenance import Export, Revoke
from academy.payments import Merchant
from academy.serve import Create
from academy.store import SQLite

pytestmark = pytest.mark.windows_acceptance

CHECKOUT = "https://auth.robokassa.ru/Merchant/Index.aspx"


@contextmanager
def TestStage(tmp_path, monkeypatch):
    """Use the one-order contract and a separate, cookie-free notification client."""

    invitation = "a" * 64
    merchant = Merchant("shop", "test-one", "test-two", False)
    start = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    monkeypatch.setenv("ACADEMY_ORDER_START", start)
    monkeypatch.setenv("ACADEMY_ORDER_DIGEST", hashlib.sha256(invitation.encode()).hexdigest())

    with Create(port=0, store=SQLite(tmp_path / "test.db"), merchant=merchant) as server, sync_playwright() as pw:
        server.app.authorize_order = AuthorizeOrder
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        provider = pw.request.new_context(base_url=server.origin)

        try:
            yield server, browser, provider, invitation

        finally:
            provider.dispose()
            browser.close()
            server.shutdown()
            thread.join()


def DeliverAfterNavigation(page, origin, destination):
    """Release the first paid response only after a newer view has finished rendering."""

    held = []

    def Hold(route):
        """Keep the one-time reply in memory, without exposing its contents in logs or storage."""

        held.append((route, route.fetch()))
        page.evaluate("document.body.dataset.paymentHeld = 'yes'")

    page.route(origin + "/api/zero/status", Hold, times=1)
    page.click("#ru" if destination == "other-render" else "#check-payment")
    expect(page.locator("body")).to_have_attribute("data-payment-held", "yes")
    (route, response), = held
    assert response.status == 200 and bool(response.json().get("key"))

    if destination.startswith("other"):
        page.evaluate("location.hash = '#other/flash'")
        expect(page.locator("#quiz")).to_be_visible()

    else:
        language = "ru" if destination == "rotate" else destination
        page.click("#" + language)
        expect(page.locator("html")).to_have_attribute("lang", language)
        expect(page.locator("#edit")).to_be_visible()

    expect(page.locator("#key")).to_have_count(0)

    if destination == "rotate":
        page.click("#access-tools summary")
        page.click("#rotate")
        expect(page.locator("#key")).to_be_visible()

    with page.expect_request_finished(lambda request: request == route.request):
        route.fulfill(response=response)

    page.clock.run_for(50)


@pytest.mark.parametrize("locale, landing, destination", [
    ("en", "success", None), ("ru", "fail", None),
    ("en", "success", "ru"), ("ru", "fail", "en"), ("en", "success", "rotate"),
    ("en", "success", "other"), ("en", "success", "other-render"),
])
def test_ProviderJourney(tmp_path, monkeypatch, locale, landing, destination):
    """Only a signed server notification unlocks the original order, even after an uncertain return."""

    with TestStage(tmp_path, monkeypatch) as (server, browser, provider, invitation):
        origin = server.origin
        course = origin + f"/?lang={locale}#zero/beacon"
        notebook = origin + f"/api/zero/files/beacon-{locale}.ipynb"
        forms, orders, unexpected, faults = [], [], [], []

        def Offline(route):
            """Intercept the real browser form in memory and allow only this loopback origin on the wire."""

            request = route.request

            if request.url == CHECKOUT and request.method == "POST":
                forms.append(request.post_data_json)
                route.fulfill(content_type="text/html", body=f'<a href="{origin}/{landing}">Return</a>')

            elif request.url == origin + "/catalog.json" and destination in ("other", "other-render"):
                catalog = route.fetch().json()
                other = dict(catalog[0], id="other", access="free", listed=False)
                route.fulfill(json=[*catalog, other])

            elif request.url == origin + "/api/zero/order":
                orders.append(request.method)
                route.continue_(headers={**request.headers, "x-academy-test": invitation})

            elif request.url == origin + "/api/zero/status" and faults:
                route.fulfill(status=faults.pop(), json={})

            elif request.url.startswith(origin + "/"):
                route.continue_()

            else:
                unexpected.append(request.resource_type)
                route.abort()

        mobile = locale == "ru"
        first = browser.new_page(is_mobile=mobile, has_touch=mobile, viewport=dict(width=375 if mobile else 1280,
                                                                                 height=812))
        first.clock.install()
        first.route("**/*", Offline)
        first.goto(course)
        assert first.request.get(notebook).status == 403
        first.clock.pause_at(datetime.now(UTC) + timedelta(minutes=1))
        first.click("#buy")
        first.click("a:text-is('Return')")
        expect(first).to_have_url(origin + "/#zero/beacon")
        expect(first.locator("#have")).to_be_visible()
        assert first.locator("#buy").count() == 0
        expect(first.locator("#pay,#key,#edit")).to_have_count(0)
        refresh = first.locator("#check-payment")
        expect(refresh).to_have_text("Check payment status" if locale == "en" else "Проверить статус оплаты")
        expect(first.locator("#body")).to_contain_text(
            "Waiting for confirmation" if locale == "en" else "Ждём подтверждения"
        )
        assert first.evaluate("document.body.scrollWidth <= innerWidth")
        form, = forms
        order, = Export(server.app.db)["orders"]
        invoice = order["id"]
        assert order["status"] == "pending" and order["course"] == "zero" and order["mode"] == "robokassa-test"
        assert form["InvId"] == invoice and form["IsTest"] == "1" and form["OutSum"] == order["amount"] == "10.00"
        assert form["MerchantLogin"] == "shop"
        assert form["SignatureValue"] == hashlib.sha256(f"shop:10.00:{invoice}:test-one".encode()).hexdigest()

        signature = hashlib.sha256(f"10.000000:{invoice}:test-two".encode()).hexdigest()
        valid = dict(InvId=invoice, OutSum="10.000000", SignatureValue=signature)

        def Notify():
            """Correlate the provider acknowledgment with the original invoice, without browser cookies."""

            reply = provider.post("/api/result", form=valid)
            assert reply.status == 200 and reply.text() == "OK" + invoice
            assert "set-cookie" not in reply.headers

        assert provider.post("/api/result", form=dict(valid, SignatureValue="0" * 64)).status == 403

        faults.append(503)
        first.clock.fast_forward(4000)
        expect(first.locator("#body")).to_contain_text(
            "Payment status unavailable" if locale == "en" else "Статус оплаты недоступен"
        )
        expect(refresh).to_be_enabled()
        expect(first.locator("#reload,#buy,#key,#edit")).to_have_count(0)

        with first.expect_response(origin + "/api/zero/status") as pending:
            refresh.click()

        assert pending.value.json()["status"] == "pending"
        expect(refresh).to_be_enabled()
        assert first.request.get(notebook).status == 403
        Notify()

        if destination:
            DeliverAfterNavigation(first, origin, destination)

            if destination.startswith("other"):
                expect(first.locator("#modal[open],#key,#edit")).to_have_count(0)
                expect(first.locator("#quiz")).to_be_visible()
                assert orders == ["POST"] and len(forms) == 1 and not unexpected

                return

            expect(first.locator("#saved")).to_have_text("I saved the key" if destination == "en" else "Ключ сохранён")

        elif landing == "fail":
            refresh.click()

        else:
            first.clock.fast_forward(4000)

        expect(first.locator("#key")).to_be_visible()
        key = first.inner_text("#key")
        assert first.evaluate("""() => !JSON.stringify([localStorage, sessionStorage])
            .includes(document.querySelector('#key').textContent)""")
        first.click("#saved")
        expect(first.locator("#download")).to_be_visible()
        assert first.request.get(notebook).status == 200
        Notify()

        second = browser.new_page()
        second.route("**/*", Offline)
        second.goto(course)
        assert second.request.get(notebook).status == 403
        second.click("#have")
        second.fill("#token", key)
        second.click("#restore button")
        expect(second.locator("#edit")).to_be_visible()
        assert second.request.get(notebook).status == 200
        assert orders == ["POST"] and len(forms) == 1 and not unexpected
        paid, = Export(server.app.db)["orders"]
        assert paid["id"] == invoice and paid["status"] == "paid"
        server.app.db.Run(lambda tx: Revoke(tx, invoice))
        Notify()
        assert first.request.get(notebook).status == second.request.get(notebook).status == 403
