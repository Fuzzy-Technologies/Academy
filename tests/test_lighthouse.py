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
    font = files.pop("objects/public/math.woff2")
    assert font.startswith(b"wOF2")

    with pytest.raises(ValueError, match="Missing formula font"):
        CheckPublic(files)

    files["objects/public/math.woff2"] = font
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
    assert (course["id"], course["content_version"], course["assessment_version"]) == ("zero", 5, 3)
    assert (course["access"], course["price"], course["completion"]) == ("demo", "10.00", "all")
    assert sum(step["minutes"] for step in steps.values()) == 15
    assert all(len(set(steps[key]["quiz"]["options"])) == 4 for key in ("flash", "silence", "fractions"))
    assert [steps[key]["quiz"]["correct"] for key in ("flash", "silence", "fractions")] == ["2", "0", "0.5"]
    assert set(steps["silence"]["quiz"]["labels"]) == {"0", "1", "2", "?"}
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
def test_ChoiceFeedback(tmp_path):
    """Show only the selected explanation after submission and keep further help optional."""

    steps = Read(ROOT / "courses/zero/course.json")["steps"]

    with Running(tmp_path) as (server, browser):
        for lang, width in (("ru", 360), ("en", 1366)):
            page = browser.new_page(viewport={"width": width, "height": 800}, reduced_motion="reduce")
            page.goto(server.origin + "/?lang=" + lang + "#zero/flash")

            for index, step in enumerate(steps[:3]):
                quiz = step["quiz"]
                feedback = page.locator("#feedback")
                expect(page.locator(".current")).to_have_attribute("data-step", step["id"])
                expect(feedback).to_be_empty()
                expect(page.locator("#body")).not_to_contain_text(quiz["why"][lang])

                for answer, explanation in quiz["feedback"].items():
                    page.check(f'#quiz input[value="{answer}"]')
                    page.click("#check")
                    expect(feedback.locator(".notice")).to_have_text(explanation[lang])
                    expect(feedback).not_to_contain_text(quiz["why"][lang])
                    expect(page.locator("#progress")).to_contain_text(f"{index}/6")
                    hint = feedback.locator("details p")
                    expect(hint).to_be_hidden()
                    feedback.locator("summary").press("Enter")
                    expect(hint).to_be_visible()
                    expect(hint).to_have_text(quiz["hint"][lang])
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

                page.check(f'#quiz input[value="{quiz["correct"]}"]')
                page.click("#check")
                expect(feedback.locator(".ok")).to_have_text(quiz["why"][lang])
                expect(feedback.locator("details")).to_have_count(0)
                expect(page.locator("#progress")).to_contain_text(f"{index + 1}/6")
                page.click("#lesson-nav .article-navigation__link--next")

            expect(page.locator("#buy")).to_be_visible()
            page.context.close()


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
            page.locator('[data-step="silence"]').press("Enter")
            page.locator('[value="0"]').press("Space")
            page.locator("#check").press("Enter")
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

                expect(page.locator("#progress")).to_contain_text("2/6")
                expect(page.locator(".reveal > p").first).to_contain_text("10")
                expect(page.locator(".reveal > p a")).to_have_attribute("href", "#zero/flash")
                expect(page.locator(".reveal > p a")).to_contain_text("20")
                expect(page.locator(".reveal > p").last).to_contain_text("2, 8")

            assert page.request.get(server.origin + "/api/zero/files/watch.json").status == 403
            assert not Export(server.app.db)["orders"]
            page.context.close()


def CheckCaption(page, selector):
    """Match the visible caption to the enlarged chart, including keyboard dismissal."""

    figure = page.locator(selector)
    caption = figure.locator("figcaption")
    expect(caption).to_be_visible()
    button = figure.locator("button")
    button.press("Enter")
    expect(page.locator("#zoom-caption")).to_have_text(caption.inner_text())
    expect(page.locator("#zoom-caption")).to_be_in_viewport()
    assert page.evaluate("""() => {
        const image = document.querySelector('#zoom img').getBoundingClientRect();
        const text = document.querySelector('#zoom-caption').getBoundingClientRect();
        return image.height > 0 && image.bottom < text.top && text.bottom <= innerHeight;
    }""")
    page.keyboard.press("Escape")
    expect(button).to_be_focused()


@pytest.mark.windows_acceptance
def test_LessonLayout(tmp_path):
    """Exercise the phone and desktop lesson controls without a checkout."""

    with Running(tmp_path) as (server, browser):
        for width, lang in ((360, "ru"), (390, "en"), (1366, "ru"), (1366, "en")):
            page = browser.new_page(viewport={"width": width, "height": 800}, reduced_motion="reduce")
            page.goto(server.origin + f"/?lang={lang}#zero")
            expect(page.locator(".light-log + #outline-heading")).to_be_visible()
            CheckCaption(page, ".course-lead figure")
            CheckCaption(page, ".light-log figure")
            page.click("#begin")
            following = page.locator(".article-navigation__link--next")
            expect(following).to_have_attribute("aria-disabled", "true")
            expect(page.locator("#lesson-nav a[href]")).to_have_attribute("href", "#zero")
            page.check('[value="2"]')
            page.click("#check")
            expect(following).to_have_attribute("href", "#zero/silence")
            following.press("Enter")
            expect(page.locator(".current")).to_have_attribute("data-step", "silence")
            expect(page.locator(".step-intro")).to_have_text(page.evaluate("current.summary[lang]"))
            expect(page.locator(".course-actions button")).to_have_count(3)
            assert page.locator(".course-actions button").evaluate_all(
                "buttons => buttons.map(b=>b.id)") == ["transfer", "recover", "restart"]
            assert page.locator("#recover").evaluate("""button => {
                const b = button.getBoundingClientRect();
                const row = button.parentElement.getBoundingClientRect();
                return Math.abs(b.left+b.right-row.left-row.right)<2 && b.height>=40 &&
                    parseFloat(getComputedStyle(button).fontSize)<parseFloat(getComputedStyle(document.body).fontSize);
            }""")
            expect(page.locator("#quiz .choice")).to_have_count(4)
            assert all(len(text) > 10 for text in page.locator("#quiz .choice").all_text_contents())

            for value in ("1", "?", "2"):
                page.check(f'#quiz input[value="{value}"]')
                page.click("#check")
                expect(page.locator("#feedback .notice:not(.ok)")).to_be_visible()
                expect(following).to_have_attribute("aria-disabled", "true")
                assert following.get_attribute("href") is None

            for _ in range(2):
                page.evaluate("document.fonts.ready")
                assert page.evaluate("""() => {
                    const el = document.querySelector('.formula math');
                    const math = el.getBoundingClientRect();
                    const text = getComputedStyle(document.querySelector('.prose p'));
                    return math.top - document.querySelector('.light-log').getBoundingClientRect().bottom >= 12 &&
                        document.querySelector('.light-cards').getBoundingClientRect().top - math.bottom >= 12 &&
                        getComputedStyle(el).color===text.color && document.fonts.check('16px KaTeXMain') &&
                        document.documentElement.scrollWidth <= innerWidth;
                }""")
                CheckCaption(page, ".light-log figure")
                page.click("#theme")

            page.check('[name=gap][value="0"]')
            page.click("#check")
            expect(following).to_have_attribute("href", "#zero/fractions")
            page.locator("#lesson-nav a").first.press("Enter")
            expect(page.locator(".current")).to_have_attribute("data-step", "flash")
            expect(page.locator("#progress")).to_contain_text("2/6")
            page.context.close()


def test_QuizRevision(tmp_path):
    """Retain the unchanged exam edition and evidence without granting access to the lab."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/?lang=ru#zero/beacon")
        expect(page.locator("#check")).to_be_visible()
        before = dict(version=1, course="zero", done=["flash", "silence", "fractions", "beacon", "drift", "watch"],
                      drafts=[["beacon", "# earlier code"]], first_completion=dict(content_version=3, assessment_version=2),
                      exam_version=2)
        assert page.evaluate("data=>restoreSnapshot(course,data)", before)
        page.evaluate("""localStorage.setItem('certificate-work-zero-2',JSON.stringify({work:{silence:'0'}}))""")
        page.goto(server.origin + "/?lang=ru#zero/beacon")
        expect(page.locator("#progress")).to_contain_text("6/6")
        expect(page.locator("#buy")).to_be_visible()
        expect(page.locator("#edit, #print-certificate")).to_have_count(0)
        assert page.evaluate("snapshot(course)") == before
        assert page.evaluate("savedWork(course).work") == {"silence": "0"}
        page.evaluate("localStorage.setItem('exam-version-zero','3')")
        assert page.evaluate("data=>restoreSnapshot(course,data)", before)
        assert page.evaluate("snapshot(course).exam_version") == 3
        page.on("dialog", lambda dialog: dialog.accept())
        page.click("#restart")
        expect(page.locator("#progress")).to_contain_text("0/6")
        assert page.evaluate("savedWork(course).work") == {}


def test_EarlierWork(tmp_path):
    """Preserve all original work without treating it as a new exam result or grant."""

    draft = "def Average(values):\n    return sum(values) / len(values)\n\nprint(2 * Average(flashes))"
    first = dict(content_version=1, assessment_version=1)
    original = dict(version=1, course="zero", done=["flash", "silence", "fractions", "beacon", "drift", "watch"],
                    drafts=[["drift", draft]], first_completion=first)

    with Running(tmp_path) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/?lang=en#zero/watch")
        expect(page.locator("#check")).to_be_visible()
        assert page.evaluate("old=>restoreSnapshot(course,old)", original)
        page.evaluate("sessionStorage.setItem('attempt-zero-watch', JSON.stringify({radio:'9'}))")
        page.goto(server.origin + "/?lang=en#zero/watch")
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
        assert revised["first_completion"] == first and revised["exam_version"] == 3
        assert page.evaluate("JSON.parse(sessionStorage.getItem('attempt-zero-watch'))") == {"radio": "9"}
        other = browser.new_page()
        other.goto(server.origin + "/?lang=en#zero/watch")
        expect(other.locator("#check")).to_be_visible()
        assert other.evaluate("data=>restoreSnapshot(course,data)", revised)
        other.goto(server.origin + "/?lang=en#zero/watch")
        expect(other.locator("#progress")).to_contain_text("6/6")
        expect(other.locator("#buy")).to_be_visible()
        expect(other.locator("#exam")).to_have_count(0)
