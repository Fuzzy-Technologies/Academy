"""Verify course terms and language-specific public links."""

import shutil
from copy import deepcopy

import pytest
from playwright.sync_api import expect
from test_browser import Running

from academy.build import DIST, ROOT, Build, Read, Write


def test_RequireConditions(tmp_path):
    """Block incomplete translations, unsupported issuance and extra promises."""

    source = tmp_path / "source"
    shutil.copytree(ROOT / "courses/zero", source / "zero")
    path = source / "zero/course.json"
    sample = Read(path)
    info = sample.pop("conditions")
    invalid = [None, dict(info, document="included"), dict(info, tutor=True)]

    for field in ("goal", "audience", "prerequisites"):
        invalid.append(dict(info, **{field: {"en": "Example"}}))
        invalid.append(dict(info, **{field: {"ru": "Пример", "en": "   "}}))

    for fields in invalid:
        Write(path, dict(sample, conditions=fields))

        with pytest.raises(ValueError):
            Build(source, tmp_path / "dist", runtime=False)

    Write(path, sample)

    with pytest.raises(ValueError):
        Build(source, tmp_path / "dist", runtime=False)

    baseline = tmp_path / "previous.json"
    old = deepcopy(Read(DIST / "server.json"))
    old["courses"][0].pop("conditions")
    Write(baseline, old)
    Write(path, dict(sample, conditions=info))
    Build(source, tmp_path / "dist", runtime=False, previous=baseline)


def test_CourseLinks(tmp_path):
    """Keep the explicit locale, content and access labels across keyboard navigation."""

    course, = Read(DIST / "public/catalog.json")

    with Running(tmp_path) as (server, browser):
        for width in (320, 1366):
            page = browser.new_page(viewport={"width": width, "height": 820}, reduced_motion="reduce",
                                    locale="en-US", timezone_id="America/New_York")
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            page.goto(server.origin + "/?lang=ru#zero")
            expect(page.locator("html")).to_have_attribute("lang", "ru")
            expect(page.locator(".course-conditions dt").last).to_have_text("Сертификат")
            expect(page.locator(".course-conditions dd").last).to_contain_text("4 из 4")
            expect(page.locator(".course-conditions dd").last).to_contain_text("PDF с пометкой «Демо-курс»")
            expect(page.locator(".step-access.open")).to_have_count(3)
            expect(page.locator(".step-access:not(.open)")).to_have_count(3)

            for lang in ("ru", "en"):
                page.locator("#" + lang).press("Enter")
                expect(page.locator(".course-conditions")).to_contain_text(course["conditions"]["goal"][lang])
                expect(page).to_have_url(server.origin + f"/?lang={lang}#zero")

                for theme in ("dark", "light"):
                    expect(page.locator("html")).to_have_attribute("data-theme", theme)
                    assert page.evaluate("document.body.scrollWidth <= innerWidth")
                    page.screenshot(path=tmp_path / f"conditions-{width}-{theme}-{lang}.png",
                                    full_page=True, animations="disabled")
                    page.locator("#theme").press("Enter")

            page.locator("#begin").press("Enter")
            expect(page.locator("#check")).to_be_visible()
            page.locator("#ru").press("Enter")
            expect(page).to_have_url(server.origin + "/?lang=ru#zero/flash")
            page.evaluate("localStorage.setItem('language','en')")
            page.reload()
            expect(page.locator(".current")).to_have_attribute("data-step", "flash")
            expect(page.locator("html")).to_have_attribute("lang", "ru")
            description = page.locator('meta[name="description"]')
            expect(description).to_have_attribute("content", course["steps"][0]["summary"]["ru"])

            for code, lang in (("en-US", "en"), ("ru", "ru")):
                link = page.locator(f'link[rel="alternate"][hreflang="{code}"]')
                expect(link).to_have_attribute("href", f"/?lang={lang}#zero/flash")

            page.locator("#catalog").press("Enter")
            expect(page.locator("[data-course-meta]")).to_have_count(0)
            assert all(url.startswith(server.origin + "/") for url in requests)
            page.context.close()
