"""Real offline Chromium walkthrough, including Python/WebAssembly."""

import json
import threading
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from academy.build import DIST
from academy.maintenance import Export, Revoke
from academy.serve import Create
from academy.store import SQLite


@contextmanager
def Running(tmp_path, dist=DIST):
    """Run the journey on a fresh loopback server."""

    with Create(port=0, dist=dist, store=SQLite(tmp_path / "test.db")) as server, sync_playwright() as pw:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch()

        try:
            yield server, browser

        finally:
            browser.close()
            server.shutdown()
            thread.join()


def NextLessons(page, touch=False):
    """Continue through both new lessons by following feedback links."""

    press = page.tap if touch else page.click

    for expected, answer in (("silence", "2"), ("fractions", "5")):
        press("#feedback a")
        expect(page.locator(".current")).to_have_attribute("data-step", expected)
        expect(page.locator("math")).to_be_visible()
        press(f'[value="{answer}"]')
        press("#check")

    press("#feedback a")


def test_MobileRetryAndRead(tmp_path):
    """A phone-sized touch browser can answer, retry and download without Python."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
        page.goto(server.origin)
        page.tap("#ru")
        page.tap("[data-start]")
        page.tap('[value="15"]')
        page.tap("#check")
        expect(page.locator("#feedback")).to_contain_text("15")
        page.tap('[value="5"]')
        page.tap("#check")
        expect(page.locator("#feedback")).to_contain_text("Верно")
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        NextLessons(page, touch=True)
        expect(page.locator("#buy")).to_have_text("Тестовая покупка · 10 ₽")
        page.tap("#buy")
        expect(page.locator("#body")).to_contain_text("Ждём подтверждения")
        page.tap("#reject")
        expect(page.locator("#body")).to_contain_text("Платёж не прошёл")
        page.tap("#buy")
        page.tap("#pay")
        page.tap("#saved")
        expect(page.locator("#run")).to_be_hidden()
        expect(page.locator("#download")).to_be_visible()
        assert page.evaluate("document.body.scrollWidth <= innerWidth")

        with page.expect_download() as download:
            page.tap("#download")

        assert download.value.suggested_filename == "beacon-ru.ipynb"
        page.tap('[data-step="watch"]')
        page.check('[value="count"]')

        for name, value in (("shift", "6,5"), ("radio", "9"), ("blackout", "3")):
            page.fill(f'[name="{name}"]', value)

        page.tap("#submit")
        expect(page.locator(".success h1")).to_have_text("Экзамен сдан")
        expect(page.locator("#progress")).to_have_text("Пройдено · 4/6")
        expect(page.locator("main")).not_to_contain_text("Курс пройден")
        expect(page.locator(".success .row a")).to_have_count(2)
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        page.tap('.success a[href="#zero/beacon"]')
        expect(page.locator("#download")).to_be_visible()
        expect(page.locator("#run")).to_be_hidden()


def test_UnaidedCourse(tmp_path):
    """Run the actual student cells and exercise recovery and revocation."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page()
        requests = []
        page.on("request", lambda r: requests.append(r.url))
        page.goto(server.origin)
        assert page.request.get(server.origin + "/api/zero/files/beacon-en.ipynb").status == 403
        assert page.request.get(server.origin + "/server.json").status == 404
        assert page.request.get(server.origin + "/paid/zero/beacon-en.html").status == 404
        page.click("[data-start]")
        page.click('[value="3"]')
        page.click("#check")
        expect(page.locator("#feedback")).to_contain_text("Share")
        page.click('[value="5"]')
        page.click("#check")
        NextLessons(page)
        expect(page.locator("#buy")).to_have_text("Test purchase · 10 ₽")
        page.click("#buy")
        page.click("#pay")
        key = page.inner_text("#key")
        page.click("#saved")
        page.fill("#edit", "from js import globalThis\nprint('has DOM', hasattr(globalThis, 'document'))\n" +
                  page.input_value("#edit"))
        page.click("#run")
        expect(page.locator("#output")).to_contain_text("28", timeout=30000)
        expect(page.locator("#output")).to_contain_text("has DOM False")
        expect(page.locator("#output")).to_contain_text("len(values)")
        initial = page.input_value("#edit").split("\n", 2)[2]
        solution = initial.replace("return sum(values)", "return sum(values) / len(values)")
        page.fill("#edit", solution)
        page.click("#ru")
        expect(page.locator("#edit")).to_have_value(solution)
        page.reload()
        expect(page.locator("#edit")).to_have_value(solution)
        page.click("#run")
        expect(page.locator("#output .ok")).to_contain_text("Обе проверки", timeout=30000)
        expect(page.locator("#output pre")).to_contain_text("7.0")

        with page.expect_download() as download:
            page.click("#download")

        book = json.loads(download.value.path().read_bytes())
        assert book["cells"][2]["source"] == solution
        assert key not in page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
        assert all(key not in url and url.startswith(server.origin) for url in requests if url.startswith("http"))
        assert page.evaluate("document.cookie") == ""
        assert page.locator("iframe").count() == 0
        page.click('[data-step="drift"]')
        page.wait_for_selector("#edit")
        assert "// len" in page.input_value("#edit")
        page.click("#run")
        expect(page.locator("#output pre")).to_contain_text("6", timeout=30000)
        expect(page.locator("#output")).to_contain_text("округляет")
        page.fill("#edit", page.input_value("#edit").replace("//", "/"))
        page.click("#run")
        expect(page.locator("#output .ok")).to_be_visible(timeout=30000)
        expect(page.locator("#output pre")).to_contain_text("7.0")
        page.click('[data-step="watch"]')
        page.check('[value="peak"]')
        page.fill('[name="shift"]', "26")
        page.fill('[name="blackout"]', "6")
        page.fill('[name="radio"]', "8")
        page.click("#en")
        expect(page.locator('[name="shift"]')).to_have_value("26")
        expect(page.locator('[value="peak"]')).to_be_checked()
        page.click("#ru")
        expect(page.locator("#submit")).to_have_text("Сдать экзамен")
        page.click("#submit")
        expect(page.locator("#score")).to_contain_text("0 / 4")
        expect(page.locator("#score a")).to_have_count(4)
        page.check('[value="count"]')
        page.fill('[name="shift"]', "6,5")
        page.fill('[name="blackout"]', "3")
        page.fill('[name="radio"]', "9")
        page.click("#submit")
        expect(page.locator(".success")).to_contain_text("Курс пройден")
        expect(page.locator("#progress")).to_contain_text("6/6")

        other = browser.new_page()
        other.goto(server.origin + "/#zero/watch")
        expect(other.locator("#buy")).to_be_visible()
        other.click("#have")
        other.fill("#token", key)
        other.click("#restore button")
        expect(other.locator("#exam")).to_be_visible()
        other.click('[data-step="beacon"]')
        expect(other.locator("#edit")).to_have_value(initial)
        other.click("#ru")
        expect(other.locator("#edit")).to_have_value(initial)
        db = server.app.db
        invoice = Export(db)["orders"][0]["id"]
        db.Run(lambda tx: Revoke(tx, invoice))
        other.reload()
        expect(other.locator("#body")).to_contain_text("Доступ отозван")
        assert page.request.get(server.origin + "/api/zero/files/beacon-en.ipynb").status == 403


def Capture(page, target):
    """Check font, media, horizontal fit and absence of private dialogs before capture."""

    page.evaluate("document.fonts.ready")
    page.evaluate("Promise.all(Array.from(document.querySelectorAll('main img'), i=>i.decode()))")
    assert page.evaluate("""document.fonts.check('15px "Fira Code"')""")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    assert page.locator("dialog[open], #key").count() == 0
    page.screenshot(path=target, full_page=True, animations="disabled")


def test_VisualMatrix(tmp_path):
    """Capture the catalog and all steps at two breakpoints in both locales and themes."""

    output = Path("build/screens")
    output.mkdir(exist_ok=True)

    with Running(tmp_path) as (server, browser):
        for device, width in (("desktop", 1366), ("mobile", 375)):
            for locale in ("en", "ru"):
                mobile = device == "mobile"
                page = browser.new_page(viewport={"width": width, "height": 900}, has_touch=mobile,
                                        is_mobile=mobile, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.goto(server.origin)
                page.click("#" + locale)
                page.wait_for_selector(".article-feed-item")
                assert page.evaluate("document.documentElement.lang") == locale
                assert page.locator(".text-glitch-target, .is-corrupting").count() == 0

                def BothThemes(name):
                    """Each capture starts in the default corporate theme."""

                    for theme in ("dark", "light"):
                        assert page.get_attribute("html", "data-theme") == theme
                        Capture(page, output / f"{device}-{locale}-{theme}-{name}.png")
                        page.click("#theme")

                BothThemes("01-catalog")
                page.click("[data-start]")
                page.wait_for_selector("math")
                page.click(".article-lightbox-trigger")
                expect(page.locator("#zoom")).to_be_visible()
                assert page.locator(".is-corrupting").count() == 0
                page.keyboard.press("Escape")
                page.check('[value="5"]')
                page.click("#check")
                expect(page.locator("#feedback a")).to_be_visible()
                BothThemes("02-lesson")
                NextLessons(page)
                page.click("#buy")
                page.click("#pay")
                page.click("#saved")
                page.wait_for_selector("#download")
                expect(page.locator("#key")).to_have_count(0)

                if mobile:
                    expect(page.locator("#run")).to_be_hidden()

                else:
                    page.click("#run")
                    expect(page.locator("#output pre")).to_contain_text("28", timeout=30000)

                BothThemes("03-lab")

                for step, view, ready in (("silence", "04-silence", "math"),
                                          ("fractions", "05-fractions", "math"),
                                          ("drift", "06-drift", "#download"),
                                          ("watch", "07-exam", "#exam")):
                    page.click(f'[data-step="{step}"]')
                    expect(page.locator(".current")).to_have_attribute("data-step", step)
                    page.wait_for_selector(ready)
                    BothThemes(view)

                assert not errors, errors
                page.close()

    assert len(list(output.glob("*-0[1-7]-*.png"))) == 56
    (output / "index.html").write_text(Path("tests/gallery.html").read_text(encoding="utf-8"), encoding="utf-8")


def test_EffectBoundaries(tmp_path):
    """Observe actual pulses and cleanup on route and motion preference changes."""

    output = Path("build/screens")
    output.mkdir(exist_ok=True)

    with Running(tmp_path) as (server, browser):
        context = browser.new_context(viewport={"width": 1200, "height": 960}, reduced_motion="no-preference",
                                      record_video_dir=output, record_video_size={"width": 1200, "height": 960})
        page = context.new_page()
        page.goto(server.origin)
        page.click("#ru")
        page.wait_for_selector(".team-banner-wrap .is-corrupting", state="attached", timeout=8000)
        page.wait_for_timeout(320)
        page.screenshot(path=output / "banner-pulse.png", full_page=True)
        page.wait_for_selector(".article-preview-link .is-corrupting", state="attached", timeout=8000)
        page.wait_for_timeout(310)
        page.screenshot(path=output / "cover-pulse.png", full_page=True)
        page.click("[data-start]")
        page.wait_for_selector("math")
        assert page.locator(".text-glitch-target, .is-corrupting").count() == 0
        page.click(".article-lightbox-trigger")
        page.wait_for_selector("#zoom .is-corrupting", state="attached")
        assert page.locator("main .is-corrupting").count() == 0
        expect(page.locator(".is-corrupting")).to_have_count(0, timeout=1800)
        page.keyboard.press("Escape")
        page.check('[value="3"]')
        page.click("#check")
        page.wait_for_timeout(1000)
        page.check('[value="5"]')
        page.click("#check")
        page.wait_for_timeout(1100)
        assert page.locator(".text-glitch-target, .is-corrupting").count() == 0
        page.click("#catalog")
        page.wait_for_selector(".team-banner")
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_timeout(2100)
        assert page.locator(".text-glitch-target, .is-corrupting").count() == 0
        context.close()
        Path(page.video.path()).replace(output / "catalog.webm")


def test_EmailAcrossDevices(tmp_path):
    """Use a local synthetic mailbox, with no email or code in browser storage."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
        page.goto(server.origin)
        page.click("#ru")
        expect(page.locator(".demo")).to_contain_text("Не покупайте его")
        page.click("[data-start]")
        page.click('[data-step="beacon"]')
        page.click("#buy")
        page.click("#pay")
        page.click("#bindNow")
        expect(page.locator("#modal")).to_contain_text("только для восстановления")
        assert page.evaluate("document.querySelector('dialog').scrollWidth <= innerWidth")
        address = "learner@example.test"
        page.fill("#email", address)
        page.click("#sendCode")
        page.wait_for_selector("#code")
        preview = tmp_path / "latest-code.txt"
        code = preview.read_text()
        assert page.request.get(server.origin + "/.local/latest-code.txt").status == 404
        page.fill("#code", code)
        page.click("#codeForm button[type=submit], #codeForm button:not([type])")
        expect(page.locator("#modal")).to_be_hidden()
        page.click("details:has(#unlink) summary")
        expect(page.locator("#unlink")).to_be_visible()
        other = browser.new_page()
        other.goto(server.origin + "/#zero/drift")
        other.click("#have")
        other.click("#byEmail")
        other.fill("#email", address)
        other.click("#sendCode")
        other.wait_for_selector("#code")
        new_code = preview.read_text()
        assert new_code != code
        other.fill("#code", new_code)
        other.press("#code", "Enter")
        expect(other.locator("#edit")).to_be_visible()

        for device in (page, other):
            data = device.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage) + location.href")
            assert all(value not in data for value in (address, code, new_code))


def test_FreeCourseWithoutOrder(tmp_path):
    """Serve the sanitized notebook statically, then grade without a session."""

    import shutil

    from academy.build import ROOT, Build, Read, Write

    source, dist = tmp_path / "courses", tmp_path / "site"
    shutil.copytree(ROOT / "courses/zero", source / "open")
    path = source / "open/course.json"
    Write(path, dict(Read(path), id="open", price="0.00", access="free"))
    Build(source, dist, runtime=False)

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        calls = []
        page.on("request", lambda r: calls.append(r.url))
        page.goto(server.origin)
        expect(page.locator(".article-feed-item:not(.upcoming) .article-preview-meta")).to_contain_text("Free")
        expect(page.locator("#recover")).to_be_hidden()
        page.click("[data-start]")
        page.click('[data-step="beacon"]')
        expect(page.locator("#edit")).to_be_visible()
        assert server.origin + "/materials/open/beacon-en.ipynb" in calls
        page.click('[data-step="watch"]')
        page.check('[value="count"]')

        for name, value in (("shift", "6.5"), ("radio", "9"), ("blackout", "3")):
            page.fill(f'[name="{name}"]', value)

        page.click("#submit")
        expect(page.locator(".success h1")).to_have_text("Exam passed")
        expect(page.locator("#progress")).to_have_text("Completed · 1/6")
        expect(page.locator(".success .row a")).to_have_count(5)
        assert [url for url in calls if "/api/" in url] == [server.origin + "/api/open/exam"]
        assert not Export(server.app.db)["orders"] and not page.context.cookies()


def test_ExamOnlyCompletion(tmp_path):
    """Respect explicit exam-only completion while retaining actual step counts."""

    import shutil

    from academy.build import ROOT, Build, Read, Write

    source, dist = tmp_path / "courses", tmp_path / "site"
    shutil.copytree(ROOT / "courses/zero", source / "open")
    path = source / "open/course.json"
    Write(path, dict(Read(path), id="open", price="0.00", access="free", completion="exam"))
    Build(source, dist, runtime=False)

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/#open/watch")
        page.check('[value="count"]')

        for name, value in (("shift", "6.5"), ("radio", "9"), ("blackout", "3")):
            page.fill(f'[name="{name}"]', value)

        page.click("#submit")
        expect(page.locator(".success h1")).to_have_text("Course completed")
        expect(page.locator("#progress")).to_have_text("Course completed · 1/6")
        page.click(".success a")
        expect(page.locator("[data-start]")).to_contain_text("Review course")


def test_AnnouncementsAndBanner(tmp_path):
    """Check ribbon text bounds, touch and keyboard captions, deep links and demo navigation."""

    output = Path("build/screens")
    output.mkdir(exist_ok=True)

    with Running(tmp_path) as (server, browser):
        for width, locale in ((1366, "en"), (320, "ru"), (375, "en"), (1024, "ru")):
            mobile = width < 681
            page = browser.new_page(viewport={"width": width, "height": 812}, has_touch=mobile,
                                    is_mobile=mobile, reduced_motion="reduce")
            page.goto(server.origin)
            page.click("#" + locale)
            expect(page.locator(".brand-name")).to_have_text("Fuzzy Technologies Academy")
            expect(page.locator(".upcoming")).to_have_count(4)
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            assert page.evaluate("document.fonts.ready.then(()=>Array.from(document.fonts).every(f=>f.weight==='400'))")
            expect(page.locator(".team-banner-tooltip")).to_be_hidden()
            button = page.locator(".team-toggle")
            tooltip = page.locator("#team-roster")

            if mobile:
                button.tap()
            else:
                button.hover()

            expect(tooltip).to_be_visible()
            expect(tooltip).to_contain_text("Darina" if locale == "en" else "Дарина")
            expect(tooltip).to_contain_text("Aina" if locale == "en" else "АИна")
            Capture(page, output / f"{width}-{locale}-team.png")

            if mobile:
                button.tap()
            else:
                page.mouse.move(0, 0)
                expect(tooltip).to_be_hidden()
                page.keyboard.press("Tab")
                button.focus()
                expect(tooltip).to_be_visible()
                page.keyboard.press("Escape")

            expect(tooltip).to_be_hidden()
            assert page.locator(".ribbon").evaluate_all("""ribbons => ribbons.every(el => {
                const edge = el.parentElement.getBoundingClientRect();
                const range = document.createRange();
                range.selectNodeContents(el);
                const text = range.getBoundingClientRect();
                return text.top >= edge.top && text.left >= edge.left;
            })""")

            for slug in ("history", "algebra", "data", "trading"):
                page.click(f'.article-read-more[href="#preview/{slug}"]')
                expect(page.locator(".announcement li")).to_have_count(3)
                expect(page.locator("#recover")).to_be_hidden()
                expect(page.locator("#buy, #pay, #run, .syllabus, [data-start]")).to_have_count(0)
                expect(page.locator(".ribbon")).to_have_text("Under construction" if locale == "en" else "В разработке")
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
                Capture(page, output / f"{width}-{locale}-{slug}.png")

                if slug == "data":
                    page.click('.announcement a[href="#preview/algebra"]')
                    expect(page.locator(".announcement h1")).to_contain_text("Algebra" if locale == "en" else "Алгебра")

                page.click("#catalog")

            page.click(".demo-link")
            expect(page.locator(".current")).to_have_attribute("data-step", "flash")
            assert not Export(server.app.db)["orders"]
            page.close()


def test_MathOnlyCourse(tmp_path):
    """Show an independent, non-Python course without a chart or a test invoice."""

    import shutil

    from academy.build import ROOT, Build, Read, Write

    source, dist = tmp_path / "courses", tmp_path / "site"
    shutil.copytree(ROOT / "courses/zero", source / "zero")
    path = source / "zero/course.json"
    Write(path, dict(Read(path), listed=False))
    title = {"en": "Adding fractions", "ru": "Сложение дробей"}
    text = {"en": "Use a common denominator.", "ru": "Приведите дроби к общему знаменателю."}
    quiz = dict(id="sum", question={"en": "One half plus one quarter?", "ru": "Половина плюс четверть?"},
                options=["2/6", "3/4"], correct="3/4", hint=text, why=text)
    step = dict(id="add", kind="lesson", title=title, minutes=2, text=text, quiz=quiz, formula="1/2 + 1/4 = 3/4")
    (source / "numbers").mkdir()
    Write(source / "numbers/course.json", dict(id="numbers", price="0.00", access="free", title=title, label=title,
          intro=text, steps=[step], topic={"en": "Math", "ru": "Математика"}, cover="algebra"))
    Build(source, dist, runtime=False)

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        calls = []
        page.on("request", lambda request: calls.append(request.url))
        page.goto(server.origin)
        expect(page.locator("[data-start]")).to_have_count(1)
        expect(page.locator(".demo-link, #recover:visible")).to_have_count(0)
        expect(page.locator(".article-feed")).not_to_contain_text("Python")
        page.click("[data-start]")
        expect(page.locator("math mfrac")).to_have_count(3)
        expect(page.locator("figure, #run")).to_have_count(0)
        page.check('[value="3/4"]')
        page.click("#check")
        expect(page.locator("#progress")).to_have_text("Course completed · 1/1")
        page.click("#ru")
        expect(page.locator("#progress")).to_have_text("Курс пройден · 1/1")
        assert not any("/api/" in url or "pyodide" in url or "pulse-" in url for url in calls)
        page.goto(server.origin + "/#zero/beacon")
        expect(page.locator("#buy")).to_be_visible()
        expect(page.locator("#edit")).to_have_count(0)
