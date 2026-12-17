"""Verify the synthetic completion document and its localized status page."""

import re
from hashlib import sha256

import pytest
from playwright.sync_api import sync_playwright

from academy.completion_view import Paper, RenderPdf, RenderStatus, Stamp

RECORD = {
    "title": "The Lighthouse Mix-Up", "course_lang": "en", "issued": "2026-12-15",
    "content_version": 1, "assessment_version": 2, "revision": 3,
}
URL = "http://127.0.0.1:8765/verify/" + "x" * 43


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_DocumentFields(lang):
    """Check all captions and disclaimers without relying on the browser locale."""

    en = ("SAMPLE", "Issue date", "Content version", "Assessment version", "Policy version", "no qualification")
    ru = ("ОБРАЗЕЦ", "Дата выдачи", "Версия курса", "Версия заданий", "Версия правил", "не подтверждает квалификацию")
    present, absent = (en, ru) if lang == "en" else (ru, en)
    record = dict(RECORD, course_lang=lang, title="A & <B>", name="synthetic-private", sha256="d" * 64)
    paper = Paper(record, URL)
    status = RenderStatus(record)

    for markup in (paper, status):
        assert f'<html lang="{lang}">' in markup
        assert all(text in markup for text in present)
        assert all(text not in markup for text in absent)
        assert "A &amp; &lt;B&gt;" in markup
        assert "synthetic-private" not in markup and "<script" not in markup
        assert RECORD["issued"] in markup
        assert all(f"<dd>{value}</dd>" in markup for value in (1, 2, 3))

    assert ("COURSE COMPLETION" in paper) == ("Verify this sample" in paper) == (lang == "en")
    assert ("ПРОХОЖДЕНИЕ КУРСА" in paper) == ("Проверить образец" in paper) == (lang == "ru")
    assert ("Запись действительна" in status) == (lang == "ru")
    assert "d" * 64 not in paper and "d" * 64 in status


def test_MissingLanguage():
    """Never guess the language for a new file, even for an original bilingual record."""

    for invalid in ("", "fr", None):
        with pytest.raises(ValueError):
            Paper(dict(RECORD, course_lang=invalid), URL)

    refused = RenderStatus(None)
    assert "Record unavailable" in refused and "Запись недоступна" in refused
    assert "<code>" not in refused and RECORD["issued"] not in refused


def test_HolderText():
    """Only print an explicit label inside the private template, using literal plain text."""

    assert '<div class="holder">' not in Paper(RECORD, URL)
    record = dict(RECORD, holder="A & <B>")
    assert '<div class="holder">A &amp; &lt;B&gt;</div>' in Paper(record, URL)
    assert "A &amp;" not in RenderStatus(dict(record, sha256="d" * 64))

    for invalid in ("", " ", "name\nline", 123, "x" * 65, "name "):
        with pytest.raises(ValueError):
            Paper(dict(RECORD, holder=invalid), URL)

    with pytest.raises(ValueError):
        Paper(dict(RECORD, template=999), URL)

    with pytest.raises(ValueError):
        Stamp(b"/CreationDate (D:20260101000000) /ModDate (D:20260101000000)", ["bad"])


def test_UnexpectedVerificationLink():
    """Admit only the local verifier with exactly one opaque URL-safe identifier."""

    for url in (URL + "?extra", URL + "#fragment", URL.replace("8765", "65536"), URL[:-1], URL + '"',
                URL.replace("127.0.0.1", "other.invalid"), URL.replace("/verify/", "/")):
        with pytest.raises(ValueError):
            Paper(RECORD, url)


@pytest.mark.windows_acceptance
@pytest.mark.parametrize("lang,title", [("ru", "Дело о двух маяках"), ("en", "The Lighthouse Mix-Up")])
def test_CompletionPrintAndViewport(lang, title):
    """Print one A4 landscape page and verify the checksum fits both themes without a network."""

    record = dict(RECORD, course_lang=lang, title=title)
    pdf = RenderPdf(record, URL)
    assert pdf.startswith(b"%PDF-") and b"/URI" in pdf and URL.encode() in pdf
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
    box = re.search(rb"/MediaBox\s*\[0 0 ([\d.]+) ([\d.]+)\]", pdf)
    assert box and (float(box[1]), float(box[2])) == pytest.approx((842, 595), abs=1)
    digest = sha256(pdf).hexdigest()

    with sync_playwright() as engine:
        browser = engine.chromium.launch()

        try:
            page = browser.new_page(offline=True, java_script_enabled=False, service_workers="block")
            requests = []
            page.on("request", lambda request: requests.append(request.url))

            for width in (375, 1366):
                page.set_viewport_size(dict(width=width, height=800))

                for theme in ("light", "dark"):
                    page.emulate_media(color_scheme=theme)
                    page.set_content(RenderStatus(dict(record, sha256=digest)))
                    assert page.locator("h2").inner_text() == title
                    assert page.locator("code").inner_text() == digest
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("a,script,form,iframe").count() == 0
                    assert page.locator("img").evaluate("img => img.naturalWidth > 0")

            assert all(url.startswith("data:") for url in requests)

        finally:
            browser.close()
