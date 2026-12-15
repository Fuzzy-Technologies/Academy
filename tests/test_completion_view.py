"""Verify the synthetic completion document and its script-free bilingual status page."""

import re
from hashlib import sha256

import pytest
from playwright.sync_api import sync_playwright

from academy.completion_view import Paper, RenderPdf, RenderStatus

RECORD = {
    "title_en": "The lighthouse signal", "title_ru": "Сигнал маяка", "issued": "2026-12-15",
    "content_version": 1, "assessment_version": 2, "revision": 3,
}
URL = "http://127.0.0.1:8765/verify/" + "x" * 43


def test_DocumentFields():
    """Keep immutable bilingual facts, escape markup and omit all fields outside the public projection."""

    record = dict(RECORD, title_en="Tide & <wave>", name="synthetic-private", sha256="d" * 64)

    for markup in (Paper(record, URL), RenderStatus(record)):
        assert "SAMPLE / ОБРАЗЕЦ" in markup and "no qualification" in markup
        assert "Tide &amp; &lt;wave&gt;" in markup and RECORD["title_ru"] in markup
        assert "synthetic-private" not in markup and "<script" not in markup
        assert RECORD["issued"] in markup
        assert all(f"<dd>{value}</dd>" in markup for value in (1, 2, 3))

    assert "d" * 64 not in Paper(record, URL)
    assert "d" * 64 in RenderStatus(record)
    refused = RenderStatus(None)
    assert "Record unavailable" in refused and "Запись недоступна" in refused
    assert "<code>" not in refused and RECORD["issued"] not in refused


def test_UnexpectedVerificationLink():
    """Admit only the local verifier with exactly one opaque URL-safe identifier."""

    for url in (URL + "?extra", URL + "#fragment", URL.replace("8765", "65536"), URL[:-1], URL + '"',
                URL.replace("127.0.0.1", "other.invalid"), URL.replace("/verify/", "/")):
        with pytest.raises(ValueError):
            Paper(RECORD, url)


@pytest.mark.windows_acceptance
def test_CompletionPrintAndViewport():
    """Print one A4 landscape page and verify the checksum fits both themes without a network."""

    pdf = RenderPdf(RECORD, URL)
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
                    page.set_content(RenderStatus(dict(RECORD, sha256=digest)))
                    assert page.locator("code").inner_text() == digest
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("a,script,form,iframe").count() == 0
                    assert page.locator("img").evaluate("img => img.naturalWidth > 0")

            assert all(url.startswith("data:") for url in requests)

        finally:
            browser.close()
