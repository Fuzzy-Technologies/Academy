"""Acceptance checks for the two synthetic lighthouse recordings and their revised exam."""

import json
from statistics import mean
from xml.etree import ElementTree

import pytest
from playwright.sync_api import expect
from test_browser import Running, SolveExam
from test_contract import Client

from academy.build import DIST, ROOT, Read, Timeline
from academy.maintenance import Export
from academy.release_check import CheckPublic


def test_CoverCompatibility():
    """Keep earlier builds readable and require the illustration when referenced."""

    public = DIST / "public"
    files = {f"objects/public/{p.relative_to(public).as_posix()}": p.read_bytes()
             for p in public.rglob("*") if p.is_file()}
    CheckPublic(files)
    files.pop("objects/public/lumen.svg")

    with pytest.raises(ValueError, match="Missing course cover"):
        CheckPublic(files)

    catalog = Read(public / "catalog.json")
    catalog[0]["cover"] = "coast"
    files["objects/public/catalog.json"] = json.dumps(catalog).encode()
    CheckPublic(files)


def test_LightTimes():
    """Compute independent half-open bins from times, then check charts, means and lab data."""

    course = Read(ROOT / "courses/zero/course.json")
    steps = {step["id"]: step for step in course["steps"]}
    assert list(steps) == ["flash", "silence", "fractions", "beacon", "drift", "watch"]
    assert (course["id"], course["content_version"], course["assessment_version"]) == ("zero", 3, 2)
    assert (course["access"], course["price"], course["completion"]) == ("demo", "10.00", "all")
    assert sum(step["minutes"] for step in steps.values()) == 15
    logs = {"A": [1, 3, 11, 13], "B": [1, 6, 11, 16]}
    exam = Read(DIST / "paid/zero/watch.json")
    fresh = {"X": [2, 7, 12, 17], "Y": [2, 4, 12, 14]}
    assert exam["timeline"]["records"] == fresh
    assert [q["kind"] for q in exam["questions"]] == ["choice", "number", "number", "choice"]
    assert all("answer" not in q and "review" not in q for q in exam["questions"])
    assert steps["flash"]["samples"]["records"] == logs
    assert steps["silence"]["samples"]["records"] == {"A": logs["A"]}
    assert steps["fractions"]["samples"]["records"] == {k: v[:2] for k, v in logs.items()}

    for tag, times in (logs | fresh).items():
        assert [b-a for a, b in zip(times, times[1:])] == ([2, 8, 2] if tag in "AY" else [5, 5, 5])

        for width, expected in ((10, 2), (2.5, 0.5)):
            assert mean(sum(i <= t < i + width for t in times) for i in
                        [j * width for j in range(int(20 / width))]) == expected

    for key in ("flash", "silence", "fractions", "watch"):
        if key == "watch":
            diagram, data = ElementTree.fromstring(exam["diagram"]), exam["timeline"]

        else:
            diagram = ElementTree.parse(DIST / f"public/pulse-zero-{key}.svg").getroot()
            data = steps[key]["samples"]

        points = [(float(c.get("cx")), float(c.get("cy"))) for c in diagram.findall(".//{*}circle[@r='7']")]
        assert points == [(54 + 520 * t / data["seconds"], 35 + row * 46)
                          for row, values in enumerate(data["records"].values()) for t in values]

    for key, counts in (("beacon", [1, 1, 0, 0]), ("drift", [1, 0, 1, 0])):
        checks = Read(DIST / f"paid/zero/{key}.json")["examples"]
        assert checks[0]["samples"] == counts
        assert len({len(item["samples"]) for item in checks}) > 1
        assert all(mean(item["samples"]) == item["expected"] for item in checks)


@pytest.mark.parametrize("times", [[False], [-1], [1, 1], [3, 1], [20], [float("nan")], ["1"]])
def test_InvalidTimes(times):
    """Refuse duplicate, reversed and out-of-range instants before writing a diagram."""

    with pytest.raises(ValueError, match="flash times"):
        Timeline(dict(seconds=20, window=10, records={"A": times}))


def test_ExamEdition(tmp_path):
    """Reject the previous answer set and distinguish a single error from a four-point pass."""

    client = Client(tmp_path / "pilot.db")
    answers = dict(sensor="zero", ten="2", window="0.5", vessel="x")
    assert client.Send("exam", step="watch", answers=answers).status == 403
    client.Buy()
    old = dict(units="count", shift="6.5", blackout="3", radio="9")
    assert client.Send("exam", step="watch", answers=old).status == 403

    for key, wrong, topic in [("sensor", "missing", "silence"), ("ten", "4", "beacon"),
                              ("window", "0", "fractions"), ("vessel", "y", "flash")]:
        result = client.Send("exam", step="watch", answers=answers | {key: wrong})
        assert json.loads(result.body) == dict(score=3, total=4, threshold=4, review=[topic], passed=False)

    for fraction in ("0,5", "0.5"):
        result = client.Send("exam", step="watch", answers=dict(answers, window=fraction))
        assert json.loads(result.body) == dict(score=4, total=4, threshold=4, review=[], passed=True)


@pytest.mark.windows_acceptance
def test_PhoneInvestigation(tmp_path):
    """Compare both log formats on narrow screens and at desktop 200% effective width."""

    with Running(tmp_path) as (server, browser):
        for width, scale in ((360, 1), (390, 1), (640, 2), (1366, 1)):
            page = browser.new_page(viewport={"width": width, "height": 800}, device_scale_factor=scale,
                                    reduced_motion="reduce")
            page.goto(server.origin + "/?lang=ru#zero/flash")
            expect(page.locator("#check")).to_be_visible()
            assert page.evaluate("bins([0,2.5,4.99,5,7.5,10],10,2.5)") == [1, 2, 1, 1]
            page.locator('[value="4"]').press("Space")
            page.locator("#check").press("Enter")
            expect(page.locator("#feedback")).to_contain_text("Разделите")
            page.locator('[value="2"]').press("Space")
            page.locator("#check").press("Enter")
            page.locator(".light-facts > summary").press("Enter")
            expect(page.locator(".light-cards strong")).to_have_text(["Эддистон · Fl (2) 10s", "Гринвич · Fl 5s"])
            expect(page.locator(".light-facts")).to_contain_text("время между вспышками")
            page.locator(".light-facts details summary").press("Enter")
            expect(page.locator(".light-facts a")).to_have_count(4)
            expect(page.locator(".light-facts")).to_contain_text("1882")
            page.reload()
            expect(page.locator("#progress")).to_contain_text("1/6")
            page.locator('[data-step="fractions"]').press("Enter")

            for lang in ("ru", "en"):
                page.click("#" + lang)
                expect(page.locator(".current")).to_have_attribute("data-step", "fractions")
                page.locator(".reveal summary").press("Space")
                expect(page.locator(".postcard")).to_be_visible()
                expect(page.locator(".pulse-table td")).to_have_text(list("11001010"))
                expect(page.locator(".light-labels b").last).to_have_text("B · Гринвич" if lang == "ru" else "B · Greenwich")

                for _ in range(2):
                    page.click("#theme")
                    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
                      [...document.querySelectorAll('.light-log, .postcard, table, .stamps, .light-labels')]
                        .every(el=>el.scrollWidth <= el.clientWidth+1)""")

                expect(page.locator("#progress")).to_contain_text("1/6")

            assert page.request.get(server.origin + "/api/zero/files/watch.json").status == 403
            assert not Export(server.app.db)["orders"]
            page.context.close()


def test_EarlierWork(tmp_path):
    """Preserve all original work without treating it as a new exam result or grant."""

    draft = "def Average(values):\n    return sum(values) / len(values)\n\nprint(2 * Average(flashes))"
    first = dict(content_version=1, assessment_version=1)
    original = dict(version=1, course="zero", done=["flash", "silence", "fractions", "beacon", "drift", "watch"],
                    drafts=[["drift", draft]], first_completion=first)

    with Running(tmp_path) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/?lang=en#zero/watch")
        expect(page.locator("#buy")).to_be_visible()
        assert page.evaluate("old=>restoreSnapshot(course,old)", original)
        page.evaluate("sessionStorage.setItem('attempt-zero-watch', JSON.stringify({radio:'9'}))")
        page.reload()
        expect(page.locator("#progress")).to_contain_text("5/6")
        expect(page.locator("#earlier-pass")).to_be_visible()
        page.click("#buy")
        page.click("#pay")
        page.click("#saved")
        expect(page.locator('[name="ten"]')).to_have_value("")
        assert page.evaluate("snapshot(course)") == original
        page.click('[data-step="drift"]')
        expect(page.locator("#edit")).to_have_value(draft)
        page.click("#update-print")
        assert page.input_value("#edit").startswith(draft.split("print")[0])
        page.click('[data-step="watch"]')
        SolveExam(page, "0.5")
        page.check('[name="vessel"][value="y"]')
        page.click("#submit")
        expect(page.locator("#score")).to_contain_text("3 / 4")
        expect(page.locator("#score a")).to_have_attribute("href", "#zero/flash")
        expect(page.locator(".postcard")).to_have_count(0)
        page.reload()
        expect(page.locator('[value="y"]')).to_be_checked()
        page.check('[value="x"]')
        page.click("#submit")
        expect(page.locator(".light-labels b")).to_have_text(["Y · Eddystone", "X · Greenwich"])
        expect(page.locator("#progress")).to_contain_text("6/6")
        revised = page.evaluate("snapshot(course)")
        assert revised["first_completion"] == first and revised["exam_version"] == 2
        assert page.evaluate("JSON.parse(sessionStorage.getItem('attempt-zero-watch'))") == {"radio": "9"}
        other = browser.new_page()
        other.goto(server.origin + "/?lang=en#zero/watch")
        expect(other.locator("#buy")).to_be_visible()
        assert other.evaluate("data=>restoreSnapshot(course,data)", revised)
        other.reload()
        expect(other.locator("#progress")).to_contain_text("6/6")
        expect(other.locator("#buy")).to_be_visible()
        expect(other.locator("#exam")).to_have_count(0)
