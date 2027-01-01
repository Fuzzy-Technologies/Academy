"""Private browser sessions using only generated course and grading records."""

import json
import sys
import threading
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection

import pytest
from playwright.sync_api import expect, sync_playwright

from academy.build import ROOT, Read, Write
from academy.maintenance import Export
from academy.preview import Main
from academy.rehearsal import Rehearse
from academy.sample import Example
from academy.serve import PilotServer


@contextmanager
def Running(root, port=0):
    """Run the actual preview on a system-assigned loopback port."""

    with Rehearse(root, port=port) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        try:
            yield server

        finally:
            server.shutdown()
            thread.join()


def AssertSafe(value):
    """Verify nested client objects rather than searching for answer-like visible values."""

    if isinstance(value, dict):
        assert not value.keys() & {"answer", "review", "correct", "feedback", "why", "keys", "solution"}

        for item in value.values():
            AssertSafe(item)

    elif isinstance(value, list):
        for item in value:
            AssertSafe(item)


@pytest.mark.windows_acceptance
def test_StartupBurst(tmp_path):
    """Queue browser assets plus an unpaid request before the first accept, without retries."""

    Example(tmp_path / "courses")
    paths = ("/", "/app.js", "/shell.js", "/style.css", "/lessons.js", "/progress.js",
             "/catalog.json", "/api/counting/files/groups-2.json")

    with Rehearse(tmp_path) as server, ExitStack() as stack:
        headers = {"Cookie": f"{server.cookie_name}={server.ticket}"}
        clients = []

        for path in paths:
            client = HTTPConnection(*server.server_address, timeout=5)
            stack.callback(client.close)
            client.request("GET", path, headers=headers)
            clients.append(client)

        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        try:
            assert [client.getresponse().status for client in clients] == [200] * 7 + [403]

        finally:
            server.shutdown()
            thread.join()


@pytest.mark.windows_acceptance
def test_AssetConnections(tmp_path):
    """Reuse a socket for startup scripts and close it after the first API call."""

    Example(tmp_path / "courses")

    with Running(tmp_path) as server:
        headers = {"Cookie": f"{server.cookie_name}={server.ticket}"}
        client = HTTPConnection(*server.server_address, timeout=5)

        try:
            client.connect()
            connection = client.sock

            for path in ("/", "/shell.js", "/effects.js", "/app.js", "/catalog.json"):
                client.request("GET", path, headers=headers)
                response = client.getresponse()
                assert response.status == 200 and response.read()
                assert client.sock is connection and not response.will_close

            client.request("GET", "/api/counting/files/groups-2.json", headers=headers)
            response = client.getresponse()
            assert response.status == 403 and response.will_close
            response.read()
            assert client.sock is None

        finally:
            client.close()


def test_PrivateBoundaries(tmp_path):
    """Deny uninvited clients, untrusted hosts, callbacks and unpaid material or grading."""

    Example(tmp_path / "courses")
    folder = tmp_path / "courses/counting"
    (folder / "notes.txt").write_text("PRIVATE-NOTE", encoding="utf-8")
    initial = {p: p.read_bytes() for p in folder.iterdir()}

    with Running(tmp_path) as server:
        assert not server.sample and server.app.merchant.local
        assert server.server_address[0] == "127.0.0.1"
        work = server.app.db.path.parent
        assert not work.is_relative_to(ROOT)
        headers = {"Cookie": f"{server.cookie_name}={server.ticket}", "Origin": server.origin,
                   "Content-Type": "application/json"}

        def Status(path, method="GET", data=None, **extra):
            """Send a request without following redirects."""

            conn = HTTPConnection(*server.server_address, timeout=5)

            try:
                conn.request(method, path, headers=headers | extra, body=json.dumps(data) if data else None)
                response = conn.getresponse()
                response.read()
                return response.status

            finally:
                conn.close()

        assert Status("/catalog.json", Cookie="") == 403
        assert Status("/catalog.json", Host="example.invalid") == 403
        assert Status("/catalog.json", Origin="https://example.invalid") == 403
        assert Status("/api/result", "POST") == 403
        assert Status("/server.json") == Status("/notes.txt") == Status("/paid/counting/groups-2.json") == 404

        for file in ("groups-2", "test-2", "groups-3", "test-3", "total"):
            assert Status(f"/materials/counting/{file}.json") == 404
            assert Status(f"/api/counting/files/{file}.json") == 403
            assert Status("/api/counting/exam", "POST", {"step": file, "answers": {}}) == 403

        assert Status("/api/counting/exam", "POST", {"step": "total", "answers": {"combined": "10"}}) == 403
        assert Status("/api/counting/exam", "POST", {"step": "groups-1", "answers": {"three-1": "6"}}) == 200
        assert not Export(server.app.db)["orders"]

        for file in server.files.values():
            if file.suffix == ".json":
                AssertSafe(Read(file))

        for file in (work / "site/paid").rglob("*.json"):
            AssertSafe(Read(file))

        assert "PRIVATE-NOTE" not in (work / "site/server.json").read_text(encoding="utf-8")

    assert not work.exists()
    assert initial == {p: p.read_bytes() for p in folder.iterdir()}


def test_PrivateCommand(tmp_path, monkeypatch, capsys):
    """Keep the CLI modes distinct and dispose of state when the author presses Ctrl+C."""

    Example(tmp_path / "courses")
    args = ["preview", "--courses", str(tmp_path)]
    locations = []

    def Interrupt(server):
        """Stop the real CLI at the point where it waits for incoming requests."""

        assert server.app.merchant.local and not server.sample
        assert server.start_url.startswith("http://127.0.0.1:")
        locations.append(server.app.db.path.parent)
        raise KeyboardInterrupt

    monkeypatch.setattr(PilotServer, "serve_forever", Interrupt)
    monkeypatch.setattr(sys, "argv", args)
    Main()
    capsys.readouterr()
    assert len(locations) == 1 and not locations[0].exists()

    for extra in (["--demo"], ["--provider", "unused"], ["--port", "65536"]):
        monkeypatch.setattr(sys, "argv", args + extra)

        with pytest.raises(SystemExit) as error:
            Main()

        assert error.value.code == 2

    assert len(locations) == 1


def test_InventoryAndRejection(tmp_path):
    """Only an inventory with no manifest can select the labelled synthetic sample."""

    folder = tmp_path / "courses/placeholder"
    folder.mkdir(parents=True)

    with pytest.raises(ValueError, match="No course"):
        with Rehearse(tmp_path):
            pytest.fail()

    Write(folder / "plan.json", {"stage": "inventory"})

    with Rehearse(tmp_path) as server:
        assert server.sample and list(server.app.courses) == ["counting"]

    (folder / "course.json").write_text('{"title":1,"title":2}', encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate JSON"):
        with Rehearse(tmp_path):
            pytest.fail()

    with pytest.raises(ValueError, match="separate checkout"):
        with Rehearse(ROOT):
            pytest.fail()


def test_LegacyQuiz(tmp_path):
    """Keep practice grading keys and feedback out of the lecture served to a browser."""

    Example(tmp_path / "courses")
    folder = tmp_path / "courses/counting"
    manifest = Read(folder / "course.json")
    first = manifest["steps"][0]
    del first["pages"]
    first["text"] = "markdown"
    first["formula"] = "1+2"
    first["quiz"] = Read(ROOT / "courses/zero/course.json")["steps"][0]["quiz"]

    for lang in ("en", "ru"):
        (folder / f"groups-1-{lang}.md").write_text(f"Test {lang}", encoding="utf-8")

    Write(folder / "course.json", manifest)

    with Rehearse(tmp_path) as server:
        spec = Read(server.files["/materials/counting/groups-1.json"])
        AssertSafe(spec)
        assert spec["pages"][0]["text"]["ru"] == "Test ru\n\n$$1+2$$"
        assert server.app.exams["counting"]["groups-1"]


def test_EditorialDraft(tmp_path):
    """Use one explicitly selected manuscript, with no staging in either source directory."""

    Example(tmp_path / "preview")
    folder = tmp_path / "preview/counting"
    manuscript = tmp_path / "courses/counting/modules/period-2/lessons/task"
    manuscript.mkdir(parents=True)

    for lang in ("en", "ru"):
        (manuscript / f"{lang}.md").write_text(f"Draft {lang}", encoding="utf-8")

    Write(tmp_path / "courses/counting/plan.json", {"stage": "inventory"})
    data = Read(folder / "course.json")
    data["steps"][2]["pages"][0]["text"] = "draft"
    Write(folder / "course.json", data)

    with Rehearse(tmp_path) as server:
        assert not server.sample
        assert b"Draft en" not in server.files["/catalog.json"].read_bytes()
        assert b"Draft en" in server.app.read("counting/groups-2.json")

    (manuscript / "en.md").unlink()

    with pytest.raises(FileNotFoundError), Rehearse(tmp_path):
        pytest.fail()

    Write(tmp_path / "courses/counting/course.json", data)

    with pytest.raises(ValueError, match="one manifest directory"), Rehearse(tmp_path):
        pytest.fail()


def test_PeriodStructure(tmp_path):
    """Reject missing assessments, malformed pages and misplaced review references."""

    Example(tmp_path / "courses")
    folder = tmp_path / "courses/counting"
    manifest = folder / "course.json"
    original = Read(manifest)

    for mutation in ("duplicate", "missing", "extra", "language", "traversal", "access", "navigation"):
        data = Read(manifest)
        steps = data["steps"]
        pages = steps[0]["pages"]

        if mutation == "duplicate":
            pages[1]["id"] = pages[0]["id"]

        elif mutation == "missing":
            del steps[1]

        elif mutation == "extra":
            pages[0]["solution"] = "PRIVATE-NOTE"

        elif mutation == "language":
            del pages[0]["text"]["ru"]

        elif mutation == "access":
            data["open_modules"].append("period-2")

        elif mutation == "navigation":
            data["navigation"] = "free"

        else:
            pages[0]["id"] = "../instructor"

        Write(manifest, data)

        with pytest.raises(ValueError), Rehearse(tmp_path):
            pytest.fail()

        Write(manifest, original)

    spec = Read(folder / "groups-1.json")
    spec["questions"][0]["review"] = "groups-2"
    Write(folder / "groups-1.json", spec)

    with pytest.raises(ValueError, match="Invalid question"), Rehearse(tmp_path):
        pytest.fail()


@pytest.mark.parametrize("width", [360, 1366])
@pytest.mark.parametrize("language", ["ru", "en"])
def test_LectureJourney(tmp_path, width, language):
    """Complete an open period, fail a simulated purchase, retry, and sit the final."""

    Example(tmp_path / "courses")

    with Running(tmp_path) as server, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 850})
        page.set_default_timeout(6000)
        errors = []
        external = []
        page.on("pageerror", lambda error: errors.append(error))
        page.on("request", lambda request: external.append(True) if not request.url.startswith(server.origin + "/") else None)
        page.goto(server.start_url)
        page.click("#" + language)

        if width == 360:
            page.click("#theme")

        page.click("[data-start]")
        expect(page.locator(".course-outline h3")).to_have_count(4)
        page.click("#begin")
        page.evaluate("location.hash = '#counting/total'")
        expect(page.locator(".current")).to_have_attribute("data-step", "groups-1")
        next_step = "#lesson-nav .article-navigation__link--next[href]"

        for i, size in enumerate((2, 3, 5), 1):
            expect(page.locator("#page-next")).to_be_visible()
            assert not page.locator("#exam").count()
            assert not page.locator(next_step).count()
            page.press("#page-next", "Enter")
            expect(page.locator("#exam")).to_be_visible()
            expect(page.locator(".lecture-page math")).to_have_count(1)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            if i == 1:
                page.click("#page-back")
                page.click("#page-next")
                page.reload()
                expect(page.locator("#exam")).to_be_visible()
                page.click("#en" if language == "ru" else "#ru")
                expect(page.locator("#exam")).to_be_visible()
                page.click("#" + language)
                page.fill("#exam input", "0")

                with page.expect_response("**/api/counting/exam") as attempt:
                    page.click("#submit")

                assert not attempt.value.json()["passed"]
                expect(page.locator("#score")).to_contain_text("0 / 1")
                assert not page.locator(next_step).count()

            page.fill("#exam input", str(3 * size))
            page.click("#submit")
            page.click(next_step)
            expect(page.locator(".current")).to_have_attribute("data-step", f"test-{i}")
            page.locator(".question label").filter(has_text=str(4 * size)).click()
            page.click("#submit")
            page.click(next_step)

            if i == 1:
                expect(page.locator("#buy")).to_be_visible()
                assert not Export(server.app.db)["orders"]
                page.click("#buy")
                page.click("#reject")
                page.click("#buy")
                page.click("#pay")
                page.click("#saved")

        expect(page.locator(".current")).to_have_attribute("data-step", "total")
        page.fill("#exam input", "10,0" if language == "ru" else "10.0")
        page.click("#submit")
        expect(page.locator(".success")).to_be_visible()
        expect(page.locator("#progress")).to_contain_text("7/7")
        assert not external and not errors
        assert page.evaluate("localStorage.length") == 0
        browser.close()
