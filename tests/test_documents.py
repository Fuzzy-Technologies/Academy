"""Verify the synthetic lifecycle across independent student, verifier and restore sessions."""

import json
import sqlite3
import sys
from contextlib import closing
from threading import Thread
from unittest.mock import patch

import pytest
from playwright.sync_api import sync_playwright

from academy import document_demo, documents
from academy.completion import LIGHTHOUSE, Pilot
from academy.completion_demo import Complete
from academy.completion_view import Paper, RenderStatus
from academy.documents import CheckRestored, Digest, Samples
from academy.verification import VerificationServer

ORIGIN = "http://127.0.0.1:8765"


def Stub(record, link):
    """Provide distinct test bytes for lifecycle tests without a browser."""

    return b"%PDF-1.7 " + link.encode() + b" %%EOF"


def test_EligibilityAndChoice(tmp_path):
    """Only opt-in, correctly scoped work can issue a sample."""

    service = Pilot()
    rejected = service.Decide("7", LIGHTHOUSE.revision, course_lang="en")
    accepted = Complete(service, "7").decision_id
    course = json.loads(documents.COURSE.read_bytes())
    path = tmp_path / "course.json"

    with closing(sqlite3.connect(":memory:")) as db, patch.object(documents, "RenderPdf", Stub):
        for origin in ("https://example.invalid", "http://127.0.0.1:65536"):
            with pytest.raises(ValueError):
                Samples(db, service, origin)

        db.autocommit = True

        with pytest.raises(ValueError):
            Samples(db, service, ORIGIN)

        db.autocommit = sqlite3.LEGACY_TRANSACTION_CONTROL
        registry = Samples(db, service, ORIGIN)

        with pytest.raises(ValueError):
            registry.Issue("7", accepted)

        for subject, decision in (("other", accepted), ("7", rejected.decision_id), ("7", "unknown")):
            with pytest.raises(ValueError):
                registry.Issue(subject, decision, requested=True)

        with patch.object(documents, "COURSE", path):
            for change in (dict(access="free"), dict(access="paid"), dict(id="other"),
                           dict(content_version=1), dict(assessment_version=1)):
                path.write_text(json.dumps(course | change), encoding="utf-8")

                with pytest.raises(ValueError):
                    registry.Issue("7", accepted, requested=True)

        assert db.execute("SELECT COUNT(*) FROM samples").fetchone() == (0,)
        token = registry.Issue("7", accepted, requested=True)

        with pytest.raises(ValueError):
            registry.Issue("7", accepted, requested=True)

        for invalid in ("other", 7, None):
            with pytest.raises(ValueError):
                registry.Download(invalid)

            with pytest.raises(ValueError):
                registry.Revoke(invalid, token)

        assert registry.Current("7") == token
        assert registry.Verify("invalid") is None


@pytest.mark.windows_acceptance
def test_AtomicReplacementAndRestore(tmp_path):
    """Reject stale images, preserve issued metadata, and keep retired links inactive."""

    service = Pilot()
    decision = Complete(service, "demo").decision_id
    course = json.loads(documents.COURSE.read_bytes())
    path = tmp_path / "course.json"

    with closing(sqlite3.connect(":memory:")) as db, patch.object(documents, "RenderPdf", Stub):
        registry = Samples(db, service, ORIGIN)
        old = registry.Issue("demo", decision, requested=True)
        previous = registry.Download("demo")
        issued = registry.Verify(old)
        assert set(issued) == {"course_lang", "title", "issued", "content_version",
                               "assessment_version", "revision", "sha256"}
        assert issued["sha256"] == Digest(previous)
        assert issued["course_lang"] == "en"
        assert issued["title"] == course["title"]["en"]
        assert issued["revision"] == 1 and (issued["assessment_version"], issued["content_version"]) == (3, 5)

        for invalid in ("", "other"):
            with pytest.raises(ValueError):
                registry.Replace("demo", decision, invalid, requested=True)

        with pytest.raises(ValueError):
            registry.Replace("demo", decision, old)

        with patch.object(documents, "RenderPdf", return_value=b"incomplete"), pytest.raises(ValueError):
            registry.Replace("demo", decision, old, requested=True)

        assert registry.Download("demo") == previous
        before = db.serialize()
        assert CheckRestored(before, Digest(before), old) == issued
        course["title"] = {"en": "Changed", "ru": "Изменено"}
        path.write_text(json.dumps(course), encoding="utf-8")

        with patch.object(documents, "COURSE", path):
            assert registry.Verify(old) == issued
            new = registry.Replace("demo", decision, old, requested=True)

        assert old != new and registry.Verify(old) is None
        assert registry.Verify(new)["title"] == "Changed"
        assert registry.Download("demo") != previous
        after = db.serialize()
        assert CheckRestored(after, Digest(after), old) is None
        assert CheckRestored(after, Digest(after), new) == registry.Verify(new)

        with pytest.raises(ValueError):
            CheckRestored(before, Digest(after), old)

        registry.Revoke("demo", new)
        current = db.serialize()
        assert CheckRestored(current, Digest(current), new) is None

        with pytest.raises(ValueError):
            CheckRestored(after, Digest(current), new)

        with pytest.raises(ValueError):
            registry.Issue("demo", decision, requested=True)

        with pytest.raises(ValueError):
            registry.Replace("demo", decision, new, requested=True)

        with pytest.raises(ValueError):
            registry.Download("demo")


@pytest.mark.parametrize("change", ["details='{}'", "subject='other'", "sha256='wrong'", "decision='other'"])
def test_DamagedRecord(change):
    """Report no match if the stored bytes or immutable metadata disagree."""

    service = Pilot()
    decision = Complete(service, "demo").decision_id

    with closing(sqlite3.connect(":memory:")) as db, patch.object(documents, "RenderPdf", Stub):
        registry = Samples(db, service, ORIGIN)
        token = registry.Issue("demo", decision, requested=True)
        db.execute("UPDATE samples SET " + change)
        assert registry.Verify(token) is None

        with pytest.raises(ValueError):
            registry.Download("demo")


def LegacyRecord(db, token, details, pdf):
    """Set up the two historical layout versions without using any existing local registry."""

    db.execute("""CREATE TABLE IF NOT EXISTS samples (
        token TEXT PRIMARY KEY, subject TEXT NOT NULL, decision TEXT NOT NULL,
        details TEXT NOT NULL, sha256 TEXT NOT NULL, pdf BLOB NOT NULL, checksum TEXT NOT NULL,
        state TEXT NOT NULL)""")
    digest = Digest(pdf)
    payload = json.dumps(details)
    checksum = documents.Checksum(token, "demo", "original", payload, digest)
    db.execute("INSERT INTO samples VALUES (?, 'demo', 'original', ?, ?, ?, ?, 'active')",
               (token, payload, digest, pdf, checksum))
    db.commit()


@pytest.mark.parametrize("localized", [True, False])
def test_LegacySample(localized):
    """Migrate both layouts while preserving downloads, status and the original embedded URL."""

    token = "z" * 43
    details = dict(issued="2026-12-15", content_version=1, assessment_version=1, revision=1)
    details.update(dict(course_lang="ru", title="Прилив") if localized else dict(title_en="Tide", title_ru="Прилив"))
    layout = dict(details, template=int(localized))
    pdf = documents.RenderPdf(layout, ORIGIN + "/verify/" + token)

    with closing(sqlite3.connect(":memory:")) as db:
        LegacyRecord(db, token, details, pdf)
        registry = Samples(db, Pilot(), "http://127.0.0.1:8123")
        assert "pdf" not in {row[1] for row in db.execute("PRAGMA table_info(samples)")}
        assert b"%PDF-" not in db.serialize()
        assert registry.Download("demo") == pdf
        assert registry.Verify(token) == dict(details, sha256=Digest(pdf))


@pytest.mark.parametrize("failure", ["checksum", "link", "dates"])
def test_InvalidLegacyRecord(failure):
    """Refuse a damaged migration without dropping the original column."""

    token = "x" * 43
    pdf = b"invalid" if failure == "link" else Stub({}, ORIGIN + "/verify/" + token)

    with closing(sqlite3.connect(":memory:")) as db:
        LegacyRecord(db, token, {}, pdf)

        if failure == "checksum":
            db.execute("UPDATE samples SET sha256='broken'")
            db.commit()

        with pytest.raises(ValueError):
            Samples(db, Pilot(), ORIGIN)

        assert db.execute("SELECT pdf FROM samples").fetchone() == (pdf,)


@pytest.mark.windows_acceptance
def test_PrivateOverlayAndReprint(tmp_path):
    """Share one layout between two learners and replay it after reopening the database."""

    path = tmp_path / "synthetic.db"
    course = Pilot()
    first = Complete(course, "first", "ru")
    second = Complete(course, "second", "ru")
    labels = ("Ученик А", "Ученик Б")

    with closing(sqlite3.connect(path)) as db, patch.object(documents, "RenderPdf", Stub):
        registry = Samples(db, course, ORIGIN)
        a = registry.Issue("first", first.decision_id, holder=labels[0], requested=True)
        b = registry.Issue("second", second.decision_id, holder=labels[1], requested=True)
        rows = [json.loads(row[0]) for row in db.execute("SELECT details FROM samples ORDER BY subject")]
        assert rows[0]["template"] == rows[1]["template"]
        assert [row["holder"] for row in rows] == list(labels)
        assert b"%PDF-" not in db.serialize()
        assert not any(row[2] == "BLOB" for row in db.execute("PRAGMA table_info(samples)"))
        files = [registry.Download(subject) for subject in ("first", "second")]
        assert files[0] != files[1]

    with closing(sqlite3.connect(path)) as db:
        registry = Samples(db, Pilot(), ORIGIN)

        with patch.object(documents, "RenderPdf", side_effect=AssertionError):
            for i, token in enumerate((a, b)):
                status = registry.Verify(token)
                assert status["sha256"] == Digest(files[i])
                assert not ({"holder", "subject", "origin", "dates", "template"} & status.keys())
                assert all(label not in RenderStatus(status) for label in labels)
                sheet = Paper(rows[i], ORIGIN + "/verify/" + token)
                assert labels[i] in sheet and labels[1 - i] not in sheet

        with patch.object(documents, "RenderPdf", side_effect=Stub) as renderer:
            assert registry.Download("first") == registry.Download("first") == files[0]
            assert renderer.call_count == 2

        with patch.object(documents, "RenderPdf", return_value=b"%PDF-1.7 changed %%EOF"), pytest.raises(ValueError):
            registry.Download("first")

        def Withdraw(record, url):
            """Model a concurrent retirement while the renderer is still working."""

            registry.Revoke("first", a)
            return Stub(record, url)

        with patch.object(documents, "RenderPdf", Withdraw), pytest.raises(ValueError):
            registry.Download("first")

        assert registry.Verify(a) is None and registry.Verify(b) is not None


def test_LocalCommands(tmp_path, monkeypatch, capsys):
    """Reopen the private registry between commands and never overwrite a local PDF."""

    monkeypatch.setattr(document_demo, "DIRECTORY", tmp_path)
    monkeypatch.setattr(documents, "RenderPdf", Stub)
    monkeypatch.setattr(sys, "argv", ["document_demo", "issue", "--lang", "ru", "--with-holder"])
    document_demo.Main()
    document_demo.Run("download")
    original = (tmp_path / "sample.pdf").read_bytes()
    monkeypatch.setattr(sys, "argv", ["document_demo", "download"])

    with pytest.raises(SystemExit):
        document_demo.Main()

    with pytest.raises(ValueError):
        document_demo.Run("download", lang="en")

    with pytest.raises(ValueError):
        document_demo.Run("download", with_holder=True)

    document_demo.Run("replace")

    with closing(sqlite3.connect(tmp_path / "samples.db")) as db:
        registry = Samples(db, Pilot(), ORIGIN)
        assert registry.Verify(registry.Current("synthetic"))["course_lang"] == "ru"

    assert (tmp_path / "sample.pdf").read_bytes() == original

    with patch.object(document_demo, "VerificationServer") as constructor, \
            patch.object(document_demo.webbrowser, "open") as opener:
        server = constructor.return_value.__enter__.return_value
        server.serve_forever.side_effect = KeyboardInterrupt
        document_demo.Run("serve", True)
        opener.assert_called_once_with(server.download_url)

    document_demo.Run("revoke")

    with pytest.raises(SystemExit):
        document_demo.Main()

    monkeypatch.setattr(sys, "argv", ["document_demo", "download", "--open-download"])

    with pytest.raises(SystemExit):
        document_demo.Main()

    with pytest.raises(ValueError):
        document_demo.Run("unknown")

    captured = capsys.readouterr()
    assert "127.0.0.1" not in captured.err + captured.out


@pytest.mark.windows_acceptance
@pytest.mark.parametrize("lang,other,title", [("ru", "en", "Дело о двух маяках"), ("en", "ru", "The Lighthouse Mix-Up")])
def test_FreshVerifier(lang, other, title):
    """Download identical files, then use an independent script-free phone to check each link."""

    service = Pilot()
    decision = Complete(service, "demo", lang).decision_id
    service.Describe("demo", decision, other)

    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db, VerificationServer(
        0, lambda token: registry.Verify(token), lambda: registry.Download("demo")
    ) as server:
        registry = Samples(db, service, server.origin)
        token = registry.Issue("demo", decision, requested=True, holder="Learner A" if lang == "en" else "Ученик А")
        url = server.origin + "/verify/" + token
        original = registry.Download("demo")
        assert url.encode() in original
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with sync_playwright() as engine:
                browser = engine.chromium.launch()
                owner = browser.new_context()
                assert owner.request.get(server.download_url).body() == original
                assert owner.request.get(server.download_url).body() == original
                owner.close()
                page = browser.new_page(locale=other, java_script_enabled=False, viewport={"width": 375, "height": 667})
                assert page.goto(url).status == 200
                assert page.locator("code").inner_text() == Digest(original)
                assert page.locator("html").get_attribute("lang") == lang
                assert page.locator("h2").inner_text() == title
                assert server.download_path not in page.content() and decision not in page.content()
                assert "Learner A" not in page.content() and "Ученик А" not in page.content()
                browser.close()

            replacement = registry.Replace("demo", decision, token, requested=True)
            new_url = server.origin + "/verify/" + replacement
            assert new_url.encode() in registry.Download("demo")

            with sync_playwright() as engine:
                browser = engine.chromium.launch()
                page = browser.new_page()
                assert page.goto(url).status == 404
                assert page.goto(new_url).status == 200
                registry.Revoke("demo", replacement)
                assert page.reload().status == 404
                assert page.locator("code").count() == 0
                assert page.request.get(server.download_url).status == 404
                browser.close()

        finally:
            server.shutdown()
            thread.join()
