"""Exercise the local six-step certificate independently of saved client marks."""

import json
import sqlite3
from contextlib import closing
from unittest.mock import patch

from playwright.sync_api import expect
from test_browser import Running, SolveExam

from academy.certificates import Supported
from academy.completion_view import DEMO_TEMPLATE, Paper

WORK = dict(flash="2", silence="0", fractions="0.5", beacon=[0.5, 1], drift=[0.5, 0.5])


def test_RequireAllSteps(tmp_path, free_navigation):
    """Reject incomplete evidence, a 3/4 exam and answers sent for a different order."""

    with Running(tmp_path, free_navigation) as (server, browser):
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.goto(server.origin + "/?lang=en#zero/watch")
        url = server.origin + "/api/zero/certificate"

        def Request(work, **fields):
            """Send numeric results and open quiz choices, never notebook code."""

            return page.request.post(url, headers={"Origin": server.origin}, data=dict(lang="en", work=work, **fields))

        assert Request(WORK).status == page.request.get(url).status == 403
        page.click("#buy")
        assert Request(WORK).status == 403
        page.click("#pay")
        page.click("#saved")
        assert Request(WORK, grade=4).status == Request(dict(WORK, watch=True)).status == 403
        assert Request(WORK).json() == {"missing": ["watch"]}
        SolveExam(page, "0.5")
        page.check('[name="vessel"][value="y"]')
        page.click("#submit")
        expect(page.locator("#score")).to_contain_text("3 / 4")
        assert Request(WORK).json() == {"missing": ["watch"]}
        page.check('[name="vessel"][value="x"]')
        page.click("#submit")
        expect(page.locator(".success")).to_contain_text("4 / 4")
        expect(page.locator("#print-certificate")).to_have_count(0)

        for key in WORK:
            assert Request({k: v for k, v in WORK.items() if k != key}).json() == {"missing": [key]}

        assert Request(dict(WORK, silence="?", drift=[0, 0])).json() == {"missing": ["silence", "drift"]}
        assert Request(dict(WORK, beacon=[0.5, True])).json() == {"missing": ["beacon"]}
        page.evaluate("""() => course.steps.forEach(s=>localStorage.setItem('done-zero-'+s.id,'1'))""")
        page.reload()
        page.click("#print-certificate")
        expect(page.locator("#certificate a")).to_have_count(5)
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        assert "certificate" not in page.evaluate("JSON.stringify(snapshot(course))")
        assert not list(tmp_path.glob("*.pdf"))
        path = server.app.certificates.path

        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 0

        response = Request(WORK)
        assert response.status == 200 and response.body().startswith(b"%PDF-")
        link = response.headers["x-academy-verification"]
        record = page.request.get(server.origin + link)
        assert record.status == 200 and 'lang="en"' in record.text() and "The Lighthouse Mix-Up" in record.text()
        assert page.request.get(server.origin + link + "?other").status == 404
        assert page.request.get(server.origin + "/verify/" + "a" * 43).status == 404

        with closing(sqlite3.connect(path)) as db:
            row, = db.execute("SELECT details FROM samples").fetchall()
            details = json.loads(row[0])
            assert details["template"] == DEMO_TEMPLATE and details["course_lang"] == "en"
            assert "DEMO COURSE CERTIFICATE" in Paper(details, server.origin + link)
            assert b"%PDF-" not in db.serialize()

        page = browser.new_page()
        page.goto(server.origin + "/?lang=en#zero/watch")
        page.click("#buy")
        page.click("#pay")
        page.click("#saved")
        assert Request(WORK).json() == {"missing": ["watch"]}


def test_NoPrinter(tmp_path):
    """Keep reading and the simulator available without advertising an unavailable printer."""

    with patch("academy.certificates.PrinterReady", return_value=False), Running(tmp_path) as (server, browser):
        course = server.app.courses["zero"]
        assert Supported(course)
        assert not Supported(dict(course, access="paid"))
        assert not Supported(dict(course, id="other"))
        assert not Supported(dict(course, completion="exam"))
        assert not Supported(dict(course, steps=course["steps"][1:]))
        page = browser.new_page()
        page.goto(server.origin + "/?lang=ru#zero")
        expect(page.locator(".course-conditions dd").last).to_contain_text("сертификат недоступен")
        page.click("#begin")
        expect(page.locator("#check")).to_be_visible()
        assert "x-academy-demo-certificate" not in page.request.get(server.origin + "/catalog.json").headers
        assert page.request.get(server.origin + "/verify/" + "a" * 43).status == 404
