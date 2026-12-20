"""Exercise committed status transitions and interrupted Test checkouts on loopback."""

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from playwright.sync_api import expect
from test_contract import FILE, Client
from test_provider_journey import CHECKOUT, TestStage

from academy.maintenance import Counts, Export, Main, Restore, Revoke
from academy.payments import Merchant


def Notification(invoice):
    """Make a synthetic signed test notification without browser state."""

    signature = hashlib.sha256(f"10.00:{invoice}:test-two".encode()).hexdigest()

    return dict(InvId=invoice, OutSum="10.00", SignatureValue=signature)


@pytest.mark.parametrize("state", ["failed", "unknown", "revoked"])
def test_ConflictingStatus(tmp_path, state):
    """Never reconcile failed, unknown or revoked ledger entries into a new entitlement."""

    customer = Client(tmp_path / "test.db", merchant=Merchant("shop", "test-one", "test-two", False))
    customer.Send("order")
    store = customer.api.db
    order, = Export(store)["orders"]
    invoice = order["id"]
    form = Notification(invoice)

    if state == "revoked":
        assert customer.Confirm(form).status == 200
        token = json.loads(customer.Send("status").body)["key"]
        store.Run(lambda tx: Revoke(tx, invoice))
        store.Run(lambda tx: Revoke(tx, invoice))
        assert customer.Send("recover", key=token).status == 403

    else:
        store.Run(lambda tx: tx.Put("o:" + invoice, dict(order, status=state)))

    previous = Export(store)
    response_status = customer.Confirm(form).status
    assert response_status == (200 if state == "revoked" else 403)
    assert customer.Send(FILE).status == 403
    assert customer.Send("order").status == 403
    assert Export(store) == previous

    if state == "unknown":
        with pytest.raises(ValueError):
            Counts(store)

    else:
        assert Counts(store)[state] == 1


def test_StatusCounts(tmp_path, monkeypatch, capsys):
    """Only a matching test notification can issue a grant, with no identifiable status output."""

    client = Client(tmp_path / "test.db", merchant=Merchant("shop", "test-one", "test-two", False))
    client.Send("order")
    store = client.api.db
    order, = Export(store)["orders"]
    form = Notification(order["id"])

    for extra in ({"Status": "failed"}, {"PaymentStatus": "revoked"}, {"IsTest": "0"},
                  {"istest": "0"}, {"invid": "0"}, {"PaymentState": "failed"}):
        response_status = client.Confirm(dict(form, **extra)).status
        assert response_status == 403
        assert client.Send(FILE).status == 403

    assert Counts(store) == dict(pending=1, paid=0, failed=0, revoked=0)

    for _ in range(2):
        response_status = client.Confirm(dict(form, Email="synthetic@example.test")).status
        assert response_status == 200
        assert Counts(store) == dict(pending=0, paid=1, failed=0, revoked=0)

    assert Export(store)["orders"] == [dict(order, status="paid")]
    assert client.Send(FILE).status == 200
    monkeypatch.setattr(sys, "argv", ["maintenance", "--db", str(tmp_path / "test.db"), "counts"])
    Main()
    assert json.loads(capsys.readouterr().out) == dict(pending=0, paid=1, failed=0, revoked=0)


@pytest.mark.parametrize("schema", ["", "CREATE TABLE other (k TEXT)", "CREATE TABLE records (k TEXT, v TEXT)"])
def test_CountsRequirePilot(tmp_path, monkeypatch, capsys, schema):
    """Refuse unrelated files without writing a table or reporting misleading zero totals."""

    path = tmp_path / "unrelated #1.db"
    path.touch()

    if schema:
        with closing(sqlite3.connect(path)) as db:
            db.execute(schema)

    previous = path.read_bytes()
    monkeypatch.setattr(sys, "argv", ["maintenance", "--db", str(path), "counts"])

    with pytest.raises(ValueError, match="pilot schema"):
        Main()

    assert path.read_bytes() == previous
    assert not capsys.readouterr().out


def test_ConflictingLedger(tmp_path):
    """Keep ambiguous pending and failed orders offline until independently reconciled."""

    client = Client(tmp_path / "demo.db")
    client.Send("order")
    snapshot = Export(client.api.db)
    order, = snapshot["orders"]
    new = Client(tmp_path / "new.db")

    for state in ("paid", "failed", "unknown"):
        ledger = {order["id"]: dict(order, status=state)}

        with pytest.raises(ValueError):
            new.api.db.Run(lambda tx: Restore(tx, snapshot, ledger))

        assert not Export(new.api.db)["orders"]
        assert new.Send(FILE).status == 403


@pytest.mark.windows_acceptance
def test_PollingBudget(tmp_path, monkeypatch, free_navigation):
    """Bound polling across language switches and resume the same grant manually after the last pause."""

    with TestStage(tmp_path, monkeypatch, free_navigation) as (server, browser, provider, invitation):
        page = browser.new_page(reduced_motion="reduce")
        page.clock.install()
        origin = server.origin
        status = origin + "/api/zero/status"
        checks, orders, submits = [], [], []

        def Offline(route):
            """Record counts only, and never reach a provider."""

            request = route.request

            if request.url == CHECKOUT:
                submits.append(1)
                route.fulfill(content_type="text/html", body=f'<a href="{origin}/fail">Back</a>')

            elif request.url == origin + "/api/zero/order":
                orders.append(1)
                route.continue_(headers={**request.headers, "x-academy-test": invitation})

            elif request.url.startswith(origin + "/"):
                if request.url == status:
                    checks.append(1)

                route.continue_()

            else:
                route.abort()

        page.route("**/*", Offline)
        page.goto(origin + "/?lang=ru#zero/beacon")
        page.clock.pause_at(datetime.now(UTC) + timedelta(minutes=1))
        page.click("#buy")
        page.click("a:text-is('Back')")
        refresh = page.locator("#check-payment")
        expect(refresh).to_be_enabled()

        for delay in (4000, 8000, 16000, 32000):
            before = len(checks)
            page.clock.fast_forward(delay - 1)
            assert len(checks) == before

            with page.expect_response(status, timeout=3000):
                page.clock.fast_forward(1)

            expect(refresh).to_be_enabled()
            assert len(checks) == before + 1

        expect(page.locator("#body")).to_contain_text("Автоматические проверки завершены")
        page.click("#en")
        expect(page.locator("#body")).to_contain_text("Automatic checks have ended")
        count = len(checks)
        page.clock.fast_forward(300000)
        assert len(checks) == count
        order, = Export(server.app.db)["orders"]
        assert order["status"] == "pending"
        assert provider.post("/api/result", form=Notification(order["id"])).status == 200
        refresh.click()
        expect(page.locator("#key")).to_be_visible()
        page.click("#saved")
        expect(page.locator("#edit")).to_be_visible()
        assert len(orders) == len(submits) == len(Export(server.app.db)["orders"]) == 1


@pytest.mark.windows_acceptance
@pytest.mark.parametrize("fault", ["denied", "lost", "invalid"])
def test_UncertainOrder(tmp_path, monkeypatch, fault, free_navigation):
    """Keep the original order and never submit a doubtful form or repeat an uncertain POST."""

    with TestStage(tmp_path, monkeypatch, free_navigation) as (server, browser, provider, invitation):
        origin = server.origin
        page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True)
        orders, outside, errors = [], [], []
        page.on("pageerror", lambda _: errors.append(1))

        def Intercept(route):
            """Simulate denial, an interrupted response or an unsafe test-mode flag."""

            request = route.request

            if request.url == origin + "/api/zero/order":
                orders.append(1)

                if fault == "denied":
                    route.continue_()
                    return

                reply = route.fetch(headers={**request.headers, "x-academy-test": invitation})

                if fault == "lost":
                    route.abort()
                    return

                data = reply.json()
                data["checkout"]["fields"]["IsTest"] = "0"
                route.fulfill(response=reply, json=data)

            elif request.url.startswith(origin + "/"):
                route.continue_()

            else:
                outside.append(1)
                route.abort()

        page.route("**/*", Intercept)
        page.goto(origin + "/?lang=en#zero/beacon")
        expect(page.locator("#buy")).to_be_enabled()

        if fault == "invalid":
            assert page.evaluate("""() => {
                const url = 'https://auth.robokassa.ru/Merchant/Index.aspx';
                const fields = {MerchantLogin:'shop', Description:'Academy zero', IsTest:'1',
                    InvId:'123456789', OutSum:'10.00', SignatureValue:'a'.repeat(64)};
                return validTestCheckout({url, fields}, course)
                    && !validTestCheckout({url:url+'?extra=1', fields}, course)
                    && !validTestCheckout({url, fields}, {...course, id:'other'})
                    && [{MerchantLogin:''}, {IsTest:1}, {OutSum:'11.00'}, {InvId:'abc'}, {extra:'1'},
                        {Description:'other'}, {SignatureValue:'short'}, {IsTest:undefined}]
                        .every(changes=>!validTestCheckout({url, fields:{...fields,...changes}}, course));
            }""")

        page.click("#buy")
        refresh = page.locator("#check-payment")
        expect(refresh).to_be_enabled()
        expect(page.locator("#body")).to_contain_text("Do not pay again")
        expect(page.locator("#buy,#edit,#key")).to_have_count(0)
        refresh.click()
        expect(refresh).to_be_enabled()
        page.reload()
        expect(refresh).to_be_enabled()
        expect(page.locator("#buy,#edit,#key")).to_have_count(0)
        expect(page.locator("#have")).to_be_visible()
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        assert len(Export(server.app.db)["orders"]) == int(fault != "denied")
        assert len(orders) == 1 and not outside and not errors
