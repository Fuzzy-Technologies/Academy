"""Rehearse contextual help and voluntary synthetic reporting on loopback."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from playwright.sync_api import expect
from test_browser import Running

from academy.build import DIST, Read
from academy.maintenance import Export
from academy.practice_help import LIMIT, WINDOW, PracticeReports


def test_HelpBeforeReporting(tmp_path):
    """Keep local counters disabled and open key recovery without contact details."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(viewport={"width": 375, "height": 812}, reduced_motion="reduce")
        page.goto(server.origin + "/?lang=ru#zero/beacon")
        page.locator("#practice-help summary").press("Enter")
        expect(page.locator("#practice-help")).to_contain_text("Не создавайте второй заказ")
        expect(page.locator("#report-step")).to_have_count(0)
        page.locator("#help-key").press("Enter")
        expect(page.locator("#token")).to_be_visible()
        assert page.request.post(server.origin + "/api/practice-feedback", data={}).status == 404
        assert not Export(server.app.db)["orders"]


def test_OptionalCounter(tmp_path):
    """Send only the four permitted fields, without cookies, URLs, answers or automatic retries."""

    with Running(tmp_path, practice_reports=True) as (server, browser):
        page = browser.new_page(reduced_motion="reduce")
        reports = []
        page.on("request", lambda r: reports.append(r) if r.url.endswith("/practice-feedback") else None)
        page.goto(server.origin + "/?lang=en#zero/flash")
        page.locator("#practice-help summary").press("Enter")
        page.check('[value="5"]')
        page.click("#check")
        expect(page.locator("#feedback .ok")).to_be_visible()
        assert not reports
        page.evaluate("document.cookie='demo=synthetic'")
        page.click("#report-step")
        expect(page.locator("#practice-help [role=status]")).to_contain_text("recorded locally")
        expect(page.locator("#report-step")).to_be_disabled()
        request, = reports
        assert request.post_data_json == dict(course="zero", revision=1, step="flash", category="lesson")
        assert not {"referer", "cookie"} & request.all_headers().keys()
        assert server.reports.seen == {("zero", 1, "flash", "lesson")}
        url = server.origin + "/api/practice-feedback"
        assert page.request.post(url, data=request.post_data_json).status == 400
        assert page.request.post(url, headers={"Origin": server.origin}, data={"answer": 5}).status == 400
        assert len(server.reports.seen) == 1


def test_ReportLimits():
    """Bound repeated concurrent reports and reject all non-vocabulary fields."""

    course, = Read(DIST / "public/catalog.json")
    now = [0]
    reports = PracticeReports({"zero": course}, lambda: now[0])
    event = dict(course="zero", revision=1, step="flash", category="lesson")
    body = json.dumps(event).encode()

    with ThreadPoolExecutor(max_workers=8) as workers:
        assert {r.status for r in workers.map(reports.Accept, [body] * 16)} == {202}

    assert len(reports.seen) == 1

    for bad in (dict(answer="private"), dict(order="private"), dict(step="other"), dict(revision=True),
                dict(revision=2), dict(category="email"), dict(course="other"), dict(category=[])):
        assert reports.Accept(json.dumps(event | bad).encode()).status == 400

    for data in (b"[]", b"{", b" " * 513, body[:-1] + b', "step":"flash"}'):
        assert reports.Accept(data).status == 400

    for step in course["steps"][1:LIMIT]:
        assert reports.Accept(json.dumps(dict(event, step=step["id"], category=step["kind"])).encode()).status == 202

    extra = json.dumps(dict(event, step="watch", category="exam")).encode()
    assert reports.Accept(extra).status == 429
    assert reports.Accept(body).status == 202
    now[0] += WINDOW
    assert reports.Accept(extra).status == 202
    assert len(reports.seen) == 1

    with pytest.raises(ValueError):
        PracticeReports({"zero": dict(course, access="paid")})


def test_CategoryWindow():
    """Expose one category per accepted combination without IDs, timestamps or stale counts."""

    now = [0]
    course, = Read(DIST / "public/catalog.json")
    reports = PracticeReports({"zero": course}, clock=lambda: now[0])

    def Report(step, category):
        """Send a known combination through the normal validator."""

        body = dict(course="zero", revision=course["content_version"], step=step, category=category)
        assert reports.Accept(json.dumps(body).encode()).status == 202

    Report("flash", "lesson")
    Report("silence", "lesson")
    Report("flash", "lesson")
    Report("watch", "access")
    stream = reports.Categories()
    assert next(stream) == "access"
    assert not reports.lock.locked()
    Report("watch", "exam")
    assert list(stream) == ["lesson", "lesson"]
    assert list(reports.Categories()) == ["access", "exam", "lesson", "lesson"]
    deferred = reports.Categories()
    now[0] = WINDOW
    assert list(deferred) == []
    assert not reports.seen
    Report("watch", "exam")
    assert list(reports.Categories()) == ["exam"]


def test_DisabledHelp(tmp_path):
    """Direct preview readers to open material without offering recovery or reporting."""

    with Running(tmp_path) as (server, browser):
        server.app.merchant = None
        page = browser.new_page(viewport={"width": 320, "height": 800}, reduced_motion="reduce")
        page.goto(server.origin + "/?lang=ru#zero/beacon")
        help_panel = page.locator("#practice-help")
        help_panel.locator("summary").press("Enter")
        expect(help_panel).to_contain_text("Выберите открытый урок")
        expect(page.locator("#help-key, #report-step, #buy, #recover:visible")).to_have_count(0)
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        page.click("#en")
        help_panel.locator("summary").press("Enter")
        expect(help_panel).to_contain_text("Choose a free lesson")
        assert not Export(server.app.db)["orders"]
