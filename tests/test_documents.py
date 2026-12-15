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
                           dict(content_version=2), dict(assessment_version=2)):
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
        assert issued["revision"] == issued["assessment_version"] == issued["content_version"] == 1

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


@pytest.mark.parametrize("change", ["details='{}'", "pdf=x'00'", "sha256='wrong'", "decision='other'"])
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


def test_LegacySample():
    """Read an existing bilingual record without changing its PDF or checksum."""

    token = "z" * 43
    pdf = b"%PDF-1.7 old %%EOF"
    details = json.dumps(dict(title_en="Tide", title_ru="Прилив", issued="2026-12-15",
                              content_version=1, assessment_version=1, revision=1))
    digest = Digest(pdf)
    checksum = documents.Checksum(token, "demo", "original", details, digest)

    with closing(sqlite3.connect(":memory:")) as db:
        registry = Samples(db, Pilot(), ORIGIN)
        db.execute("INSERT INTO samples VALUES (?, 'demo', 'original', ?, ?, ?, ?, 'active')",
                   (token, details, digest, pdf, checksum))
        assert registry.Download("demo") == pdf
        assert registry.Verify(token) == dict(json.loads(details), sha256=digest)


def test_LocalCommands(tmp_path, monkeypatch, capsys):
    """Reopen the private registry between commands and never overwrite a local PDF."""

    monkeypatch.setattr(document_demo, "DIRECTORY", tmp_path)
    monkeypatch.setattr(documents, "RenderPdf", Stub)
    monkeypatch.setattr(sys, "argv", ["document_demo", "issue", "--lang", "ru"])
    document_demo.Main()
    document_demo.Run("download")
    original = (tmp_path / "sample.pdf").read_bytes()
    monkeypatch.setattr(sys, "argv", ["document_demo", "download"])

    with pytest.raises(SystemExit):
        document_demo.Main()

    with pytest.raises(ValueError):
        document_demo.Run("download", lang="en")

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
@pytest.mark.parametrize("lang,other,title", [("ru", "en", "Сигнал маяка"), ("en", "ru", "The lighthouse signal")])
def test_FreshVerifier(lang, other, title):
    """Download identical files, then use an independent script-free phone to check each link."""

    service = Pilot()
    decision = Complete(service, "demo", lang).decision_id
    service.Describe("demo", decision, other)

    with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db, VerificationServer(
        0, lambda token: registry.Verify(token), lambda: registry.Download("demo")
    ) as server:
        registry = Samples(db, service, server.origin)
        token = registry.Issue("demo", decision, requested=True)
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
