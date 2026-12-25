"""Verify synthetic offline reports without any live source, user or network."""

import pytest
from playwright.sync_api import expect, sync_playwright

from academy.report_demo import Render, Sample
from academy.reporting import Attempt, OrderState, Reports, View


def test_ReportsStopBeforeReading():
    """Keep unknown viewers, unrelated roles and conflicting snapshots out of the report."""

    reports = Reports({7: frozenset({View.LEARNING}), 8: frozenset({View.DELIVERY})})

    def Unread():
        """Fail if a denied request consumes data."""

        raise AssertionError("Premature read")
        yield

    for viewer in (None, 7, 9):
        with pytest.raises(PermissionError):
            Render(reports, viewer, View.DELIVERY, "ru", Unread(), Unread())

    with pytest.raises(ValueError):
        Render(reports, 8, View.DELIVERY, "ru", [OrderState(101, "paid", True)], [])

    with pytest.raises(ValueError):
        Render(reports, 7, View.LEARNING, "other", Unread())

    blank = Render(reports, 7, View.LEARNING, "en", [])
    assert blank.count("No data") == 2 and "<progress" not in blank
    result = Render(reports, 7, View.LEARNING, "ru", [Attempt(123456, 654321, True)])
    assert "123456" not in result and "654321" not in result
    assert "1 / 1 · 100,0%" in result


def test_OfflineReportLayouts(tmp_path):
    """Render each localized view alone with no script, remote request or horizontal overflow."""

    expected = {
        View.DELIVERY: (("Payments and access", "Платежи и доступ"), ["1", "1"], 4),
        View.LEARNING: (("Exercise results", "Результаты задания"), ["3", "4"], 2),
        View.SERVICE: (("Reported problems", "Сообщения о проблемах"), ["4", "3"], 4),
    }

    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        for width, theme in ((320, "dark"), (1366, "light")):
            page = browser.new_page(viewport={"width": width, "height": 830}, color_scheme=theme,
                                    java_script_enabled=False, offline=True)
            requests = []
            page.on("request", lambda request: requests.append(request.url))

            for view, (titles, cards, count) in expected.items():
                for lang in ("en", "ru"):
                    report = tmp_path / f"{view.value}-{lang}.html"
                    report.write_text(Sample(view, lang), encoding="utf-8")
                    requests.clear()
                    page.goto(report.as_uri())
                    expect(page.locator("html")).to_have_attribute("lang", lang)
                    expect(page.get_by_role("heading")).to_have_text(titles[1 if lang == "ru" else 0])
                    expect(page.locator("dd")).to_have_text(cards)
                    expect(page.get_by_role("rowheader")).to_have_count(count)
                    expect(page.locator("script, a, form, iframe")).to_have_count(0)
                    assert page.evaluate("document.body.scrollWidth <= innerWidth")

                    if view is View.LEARNING:
                        rates = ["2 / 3 · 66.7%", "2 / 4 · 50.0%"]
                        expect(page.locator("td")).to_have_text(
                            [rate.replace(".", ",") for rate in rates] if lang == "ru" else rates)

                    assert requests == [report.as_uri()]
                    page.screenshot(path=tmp_path / f"{view.value}-{lang}-{theme}.png", full_page=True)

            page.context.close()

        browser.close()
