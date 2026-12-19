"""Exercise the synthetic chart alternative without relying on imagery or a pointer."""

import shutil

import pytest
from playwright.sync_api import expect
from test_browser import Running

from academy.build import ROOT, BuildCourse, Read, Write


def test_ObservationLimits(tmp_path):
    """Reject malformed or oversized observations before emitting a learner chart."""

    folder = tmp_path / "source"
    shutil.copytree(ROOT / "courses/zero", folder)
    path = folder / "course.json"
    original = Read(path)
    invalid = [[], [3] * 9, [True], [-1], [13], [1.5], ["1"], {"count": 1}, "3,0,6"]

    for index, samples in enumerate(invalid):
        destination = tmp_path / str(index)
        (destination / "public").mkdir(parents=True)
        original["steps"][0]["samples"] = samples
        Write(path, original)

        with pytest.raises(ValueError, match="pulse counts"):
            BuildCourse(folder, destination, False)

        assert not list((destination / "public").iterdir())


def test_ObservationTable(tmp_path, free_navigation):
    """Keep the zero interval and the quiz available even when the local image fails."""

    with Running(tmp_path, free_navigation) as (server, browser):
        for width, lang in ((320, "ru"), (1366, "en")):
            page = browser.new_page(viewport={"width": width, "height": 810}, reduced_motion="reduce")
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            page.route("**/pulse-zero-silence.svg", lambda route: route.abort())
            page.goto(server.origin + f"/?lang={lang}#zero/silence")
            table = page.locator(".pulse-table")
            summary = table.locator("summary")
            expect(summary).to_be_visible()
            expect(table.get_by_role("table")).to_have_count(0)
            summary.focus()
            page.keyboard.press("Enter")
            name = "Число вспышек по интервалам" if lang == "ru" else "Flashes per interval"
            expect(table.get_by_role("table", name=name)).to_be_visible()
            expect(table.get_by_role("rowheader")).to_have_text(["A"])
            expect(table.get_by_role("cell")).to_have_text(["2", "0", "2", "0"])
            expect(table.get_by_role("columnheader")).to_have_count(5)
            expect(page.locator("#progress")).to_contain_text("0/6")
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            page.locator("#theme").press("Enter")
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            summary.press("Space")
            expect(table.get_by_role("table")).to_have_count(0)

            for value, progress in (("?", "0/6"), ("0", "1/6")):
                page.locator(f'#quiz input[value="{value}"]').press("Space")
                page.locator("#check").press("Enter")
                expect(page.locator("#feedback [role=status]")).to_be_visible()
                expect(page.locator("#progress")).to_contain_text(progress)

            expect(page.locator("#feedback .ok")).to_contain_text("ноль" if lang == "ru" else "zero")
            assert all(url.startswith(server.origin + "/") for url in requests)
            page.context.close()
