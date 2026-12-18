"""Real offline Chromium walkthrough, including Python/WebAssembly."""

import hashlib
import json
import re
import threading
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import expect, sync_playwright

from academy.build import DIST, ROOT, Read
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
    """Continue through both new lessons by following the lesson navigation."""

    press = page.tap if touch else page.click

    for expected, answer in (("silence", "0"), ("fractions", "0.5")):
        press("#lesson-nav .article-navigation__link--next[href]")
        expect(page.locator(".current")).to_have_attribute("data-step", expected)
        expect(page.locator('math[display="block"]')).to_be_visible()
        if expected == "fractions":
            expect(page.locator(".prose math")).to_have_count(2)
            expect(page.locator(".math-error")).to_have_count(0)
        press(f'[value="{answer}"]')
        press("#check")

    press("#lesson-nav .article-navigation__link--next[href]")


def SolveExam(page, fraction):
    """Match the regular flash train and report both means in the selected notation."""

    page.check('[name="sensor"][value="zero"]')
    page.fill('[name="ten"]', "2")
    page.fill('[name="window"]', fraction)
    page.check('[name="vessel"][value="x"]')


def CheckSpacing(page, selector, count):
    """Measure actual action edges, including controls on consecutive wrapped rows."""

    controls = page.locator(selector)
    expect(controls).to_have_count(count)
    page.evaluate("document.fonts.ready")
    boxes = controls.evaluate_all("nodes => nodes.map(node => node.getBoundingClientRect().toJSON())")
    gap = 12 if page.viewport_size["width"] <= 680 else 16

    for index, box in enumerate(boxes):
        assert box["height"] > 0 and box["width"] > 0

        for previous in boxes[:index]:
            horizontal = max(previous["left"] - box["right"], box["left"] - previous["right"])
            vertical = max(previous["top"] - box["bottom"], box["top"] - previous["bottom"])
            assert max(horizontal, vertical) >= gap - 0.5, (selector, boxes)

    return boxes


def test_PartialExamSpacing(tmp_path, free_navigation):
    """Pass the exam with both labs outstanding and check the catalog action on its own row."""

    with Running(tmp_path, free_navigation) as (server, browser):
        for lang in ("ru", "en"):
            page = browser.new_page(reduced_motion="reduce")
            page.goto(server.origin + f"/?lang={lang}#zero")
            page.locator(".outline-step").evaluate_all("""steps => steps.slice(0, 3).forEach(step =>
                localStorage.setItem('done-zero-'+step.dataset.step, '1'))""")
            page.click('.course-outline [data-step="watch"]')
            page.click("#buy")
            page.click("#pay")
            page.click("#saved")
            SolveExam(page, "0.5")

            page.click("#submit")
            expect(page.locator(".success h1")).to_have_text("Экзамен сдан" if lang == "ru" else "Exam passed")
            expect(page.locator(".success")).to_contain_text("4 / 4")
            expect(page.locator("#progress")).to_contain_text("4/6")
            expect(page.locator(".success .row a")).to_have_count(2)

            for theme in ("dark", "light"):
                expect(page.locator("html")).to_have_attribute("data-theme", theme)

                for width in (320, 375, 680, 681, 1093, 1366):
                    page.set_viewport_size({"width": width, "height": 900})
                    first, second, back = CheckSpacing(page, ".success a", 3)
                    assert back["top"] - max(first["bottom"], second["bottom"]) >= 11.5

                    if width == 320:
                        assert second["top"] > first["bottom"]

                    if width == 1366:
                        assert first["right"] < second["left"]

                    assert page.evaluate("document.body.scrollWidth <= innerWidth")

                page.locator(".success .row a").last.focus()
                page.keyboard.press("Tab")
                expect(page.locator('.success a[href="#catalog"]')).to_be_focused()
                assert page.locator(".success a:focus-visible").evaluate("a => getComputedStyle(a).outlineStyle != 'none'")

                if theme == "dark":
                    page.click("#theme")

            page.close()


def test_MobileRetryAndRead(tmp_path, free_navigation):
    """A phone-sized touch browser can answer, retry and download without Python."""

    with Running(tmp_path, free_navigation) as (server, browser):
        page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
        page.goto(server.origin + "/?lang=ru")
        page.tap("[data-start]")
        page.tap("#begin")
        page.tap('[value="4"]')
        page.tap("#check")
        expect(page.locator("#feedback")).to_contain_text("4")
        page.tap('[value="2"]')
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
        SolveExam(page, "0,5")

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
        page.goto(server.origin + "/?lang=en")
        assert page.request.get(server.origin + "/api/zero/files/beacon-en.ipynb").status == 403
        assert page.request.get(server.origin + "/server.json").status == 404
        assert page.request.get(server.origin + "/paid/zero/beacon-en.html").status == 404
        page.click("[data-start]")
        page.click("#begin")
        page.click('[value="1"]')
        page.click("#check")
        expect(page.locator("#feedback")).to_contain_text("Share")
        page.click('[value="2"]')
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
        expect(page.locator("#output")).to_contain_text("A 2 B 2", timeout=30000)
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
        expect(page.locator("#output pre")).to_contain_text("A 0.5 B 0.5")

        with page.expect_download() as download:
            page.click("#download")

        book = json.loads(download.value.path().read_bytes())
        assert book["cells"][2]["source"] == solution
        assert key not in page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
        assert all(key not in url and url.startswith(server.origin) for url in requests if url.startswith("http"))
        assert page.evaluate("document.cookie") == ""
        assert page.locator("iframe").count() == 0
        page.locator("#lesson-nav .article-navigation__link--next").press("Enter")
        expect(page.locator(".current")).to_have_attribute("data-step", "drift")
        expect(page.locator("#lesson-nav [aria-disabled=true]")).to_have_count(1)
        expect(page.locator("#edit")).to_have_value(re.compile(r"// len"))
        page.click("#run")
        expect(page.locator("#output pre")).to_contain_text("A 0 B 0", timeout=30000)
        expect(page.locator("#output")).to_contain_text("округляет")
        page.fill("#edit", page.input_value("#edit").replace("//", "/"))
        page.click("#run")
        expect(page.locator("#output .ok")).to_contain_text("Обе проверки", timeout=30000)
        expect(page.locator("#output pre")).to_contain_text("A 0.5 B 0.5")
        page.locator("#lesson-nav .article-navigation__link--next").press("Enter")
        page.check('[value="missing"]')
        page.fill('[name="ten"]', "26")
        page.fill('[name="window"]', "6")
        page.check('[value="y"]')
        page.click("#en")
        expect(page.locator('[name="ten"]')).to_have_value("26")
        expect(page.locator('[value="missing"]')).to_be_checked()
        page.click("#ru")
        expect(page.locator("#submit")).to_have_text("Сдать экзамен")
        page.click("#submit")
        expect(page.locator("#score")).to_contain_text("0 / 4")
        expect(page.locator("#score a")).to_have_count(4)
        SolveExam(page, "0,5")
        page.click("#submit")
        expect(page.locator(".success")).to_contain_text("Курс пройден")
        expect(page.locator("#progress")).to_contain_text("6/6")

        with page.expect_download() as downloaded:
            page.locator("#print-certificate").press("Enter")

        pdf = downloaded.value.path().read_bytes()
        assert downloaded.value.suggested_filename == "academy-demo.pdf" and pdf.startswith(b"%PDF-")
        path = page.locator("#certificate a").get_attribute("href")
        assert (server.origin + path).encode() in pdf
        status = page.request.get(server.origin + path)
        assert status.status == 200 and 'lang="ru"' in status.text()
        assert hashlib.sha256(pdf).hexdigest() in status.text()
        assert key not in status.text() and key.encode() not in pdf
        page.reload()
        page.click("#en")
        page.click(".eyebrow a")
        expect(page.locator(".course-conditions")).to_contain_text("Certificate")

        with page.expect_download() as reprint:
            page.click("#print-certificate")

        assert reprint.value.path().read_bytes() == pdf
        other = browser.new_page()
        other.goto(server.origin + "/?lang=en#zero/watch")
        expect(other.locator(".current")).to_have_attribute("data-step", "flash")
        expect(other.locator("#buy, #exam")).to_have_count(0)
        other.click("#recover")
        CheckSpacing(other, "#token, #restore button", 2)
        other.fill("#token", key)
        other.click("#restore button")
        expect(other.locator("#access-tools")).to_be_visible()
        expect(other.locator("#progress")).to_contain_text("0/6")
        other.check('[value="2"]')
        other.click("#check")
        NextLessons(other)
        expect(other.locator("#edit")).to_be_visible()
        url = server.origin + "/api/zero/certificate"
        headers = {"Origin": server.origin}
        assert other.request.post(url, headers=headers, data={"lang": "en", "work": {}}).body() == pdf
        other.click('[data-step="beacon"]')
        expect(other.locator("#edit")).to_have_value(initial)
        other.click("#ru")
        expect(other.locator("#edit")).to_have_value(initial)
        db = server.app.db
        invoice = Export(db)["orders"][0]["id"]
        db.Run(lambda tx: Revoke(tx, invoice))
        other.reload()
        expect(other.locator("#body")).to_contain_text("Доступ отозван")
        expect(other.locator("#print-certificate")).to_have_count(0)
        assert page.request.post(url, headers=headers, data={"lang": "ru", "work": {}}).status == 403
        assert page.request.get(server.origin + "/api/zero/files/beacon-en.ipynb").status == 403


def Capture(page, target):
    """Check font, media, horizontal fit and absence of private dialogs before capture."""

    page.evaluate("document.fonts.ready")
    page.evaluate("Promise.all(Array.from(document.querySelectorAll('main img'), i=>{i.loading='eager';return i.decode()}))")
    assert page.evaluate("""document.fonts.check('15px "Fira Code"')""")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    assert page.locator("dialog[open], #key").count() == 0
    page.screenshot(path=target, full_page=True, animations="disabled")


def CheckShop(page, locale):
    """Match every visible format, caption and seller to the locally built file in order."""

    shop = Read(DIST / "public/shop.json")
    expect(page.locator(".product")).to_have_count(len(shop["items"]))
    expect(page.locator(".section-title h1")).to_have_text("Магазин" if locale == "ru" else "Shop")
    expect(page.locator(".section-title a")).to_have_attribute("href", shop["shop_url"])
    expect(page.locator(".section-title a")).to_have_text(shop["ui"][locale]["shop_label"])

    for card, item in zip(page.locator(".product").all(), shop["items"], strict=True):
        for selector, key in (("h2", "title"), (".eyebrow", "kind"), (".subtitle", "subtitle"),
                              (".author", "author"), (".author + p", "description")):
            expect(card.locator(selector)).to_have_text(item[key][locale])

        photos = [item["cover_original"], *[p["original"] for p in item.get("gallery", [])]]
        assert card.locator(".book-art img").evaluate_all("imgs => imgs.map(i=>i.dataset.original)") == photos
        assert card.locator("figcaption").all_text_contents() == [
            photo["caption"][locale] for photo in item.get("gallery", [])
        ]

        for group, offer in zip(card.locator(".edition").all(), item["offers"], strict=True):
            expect(group.locator("h3")).to_have_text(offer["title"][locale])
            links = group.locator("a").evaluate_all("a => a.map(x=>[x.textContent,x.getAttribute('href')])")
            assert links == [[link["label"][locale], link["url"]] for link in offer["links"]]
            assert group.locator("p").all_text_contents() == ([offer["note"][locale]] if "note" in offer else [])


def test_ShopGallery(tmp_path):
    """Stay on the local shop through zoom, quick dismissal, language switching and return."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(reduced_motion="reduce")
        requests, errors = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto(server.origin + "/?lang=ru#shop")
        CheckShop(page, "ru")
        page.evaluate("""() => {
            const panel = document.querySelector('#zoom');
            document.querySelector('.book-art img').click();
            panel.close();
            panel.querySelector('img').removeAttribute('src');
        }""")
        expect(page.locator("#original")).not_to_have_attribute("href", re.compile(".+"))

        CheckShop(page, "ru")

        for image in page.locator(".book-art img").all():
            source = image.get_attribute("data-original")
            image.click()
            expect(page.locator("#original")).to_have_attribute("href", source)
            expect(page.locator("#zoom img")).to_have_attribute("src", image.evaluate("node => node.src"))
            page.keyboard.press("Escape")
            expect(page.locator("#original")).not_to_have_attribute("href", re.compile(".+"))

        page.click("#en")
        CheckShop(page, "en")
        page.click(".store > a.btn")
        expect(page.locator(".shop-link")).to_have_text("Shop")
        assert not errors
        assert server.origin + "/shop.json" in requests
        assert all(url.startswith(server.origin + "/") for url in requests if url.startswith("http"))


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
                page.goto(server.origin + f"/?lang={locale}")
                page.wait_for_selector(".article-feed-item")
                assert page.evaluate("document.documentElement.lang") == locale
                assert page.locator(".text-glitch-target, .is-corrupting").count() == 0

                def BothThemes(name):
                    """Each capture starts in the default corporate theme."""

                    for theme in ("dark", "light"):
                        assert page.get_attribute("html", "data-theme") == theme
                        Capture(page, output / f"{device}-{locale}-{theme}-{name}.png")
                        page.click("#theme")

                page.click(".shop-link")
                CheckShop(page, locale)
                BothThemes("08-shop")
                page.click("#catalog")
                page.wait_for_selector(".article-feed-item")
                BothThemes("01-catalog")
                page.click("[data-start]")
                expect(page.locator(".course-outline .outline-step")).to_have_count(6)
                BothThemes("09-overview")
                page.click("#begin")
                page.wait_for_selector("math")
                page.click(".article-lightbox-trigger")
                expect(page.locator("#zoom")).to_be_visible()
                assert page.locator(".is-corrupting").count() == 0
                page.keyboard.press("Escape")
                page.check('[value="2"]')
                page.click("#check")
                expect(page.locator("#lesson-nav .article-navigation__link--next[href]")).to_be_visible()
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
                    expect(page.locator("#output pre")).to_contain_text("A 2 B 2", timeout=30000)

                BothThemes("03-lab")

                for step, view, ready in (("silence", "04-silence", "math"),
                                          ("fractions", "05-fractions", "math"),
                                          ("drift", "06-drift", "#download"),
                                          ("watch", "07-exam", "#exam")):
                    if step in ("drift", "watch"):
                        # Show the course as a returning learner on both desktop and read-only phones.
                        prior = "beacon" if step == "drift" else "drift"
                        saved = dict(version=1, course="zero", done=[prior], drafts=[])
                        assert page.evaluate("data => restoreSnapshot(course, data)", saved)
                        page.reload()
                        expect(page.locator(".current")).to_have_attribute(
                            "data-step", "fractions" if step == "drift" else "drift")

                    page.click(f'[data-step="{step}"]')
                    expect(page.locator(".current")).to_have_attribute("data-step", step)
                    page.wait_for_selector(ready)
                    BothThemes(view)

                assert not errors, errors
                page.close()

    assert len(list(output.glob("*-0[1-9]-*.png"))) == 72
    (output / "index.html").write_text(Path("tests/gallery.html").read_text(encoding="utf-8"), encoding="utf-8")


def test_EffectBoundaries(tmp_path):
    """Observe actual pulses and cleanup on route and motion preference changes."""

    output = Path("build/screens")
    output.mkdir(exist_ok=True)

    with Running(tmp_path) as (server, browser):
        context = browser.new_context(viewport={"width": 1200, "height": 960}, reduced_motion="no-preference",
                                      record_video_dir=output, record_video_size={"width": 1200, "height": 960})
        page = context.new_page()
        page.goto(server.origin + "/?lang=ru")
        page.wait_for_selector(".team-banner-wrap .is-corrupting", state="attached", timeout=8000)
        page.wait_for_timeout(320)
        page.screenshot(path=output / "banner-pulse.png", full_page=True)
        page.wait_for_selector(".article-preview-link .is-corrupting", state="attached", timeout=8000)
        page.wait_for_timeout(310)
        page.screenshot(path=output / "cover-pulse.png", full_page=True)
        page.click("[data-start]")
        page.click("#begin")
        page.wait_for_selector("math")
        assert page.locator(".text-glitch-target, .is-corrupting").count() == 0
        page.click(".article-lightbox-trigger")
        page.wait_for_selector("#zoom .is-corrupting", state="attached")
        assert page.locator("main .is-corrupting").count() == 0
        expect(page.locator(".is-corrupting")).to_have_count(0, timeout=1800)
        page.keyboard.press("Escape")
        page.check('[value="1"]')
        page.click("#check")
        page.wait_for_timeout(1000)
        page.check('[value="2"]')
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


def test_EmailAcrossDevices(tmp_path, paid_navigation):
    """Use a local synthetic mailbox, with no email or code in browser storage."""

    with Running(tmp_path, paid_navigation) as (server, browser):
        page = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
        page.goto(server.origin + "/?lang=ru")
        expect(page.locator(".demo")).to_have_count(0)
        page.click("[data-start]")
        page.click("#begin")
        page.click('[data-step="beacon"]')
        page.click("#buy")
        page.click("#pay")
        page.click("#bindNow")
        expect(page.locator("#modal")).to_contain_text("только для восстановления")
        with page.expect_popup() as popup:
            page.click('#emailForm a[href="/privacy-ru.html#email-consent"]')
        policy = popup.value
        expect(policy.locator("#email-consent h2")).to_be_in_viewport()
        policy.click('.language-switch a[lang="en"]')
        expect(policy).to_have_url(server.origin + "/privacy-en.html#email-consent")
        expect(policy.locator("#email-consent h2")).to_be_in_viewport()
        policy.close()
        assert page.evaluate("document.querySelector('dialog').scrollWidth <= innerWidth")
        address = "learner@example.test"
        page.fill("#email", address)
        expect(page.locator("#email-consent")).not_to_be_checked()
        page.click("#sendCode")
        expect(page.locator("#code")).to_be_hidden()
        page.check("#email-consent")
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
        other.goto(server.origin + "/?lang=en#zero/drift")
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
    Write(path, dict(Read(path), id="open", navigation="free", price="0.00", access="free"))
    Build(source, dist, runtime=False)

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        calls = []
        page.on("request", lambda r: calls.append(r.url))
        page.goto(server.origin + "/?lang=en")
        expect(page.locator(".article-feed-item:not(.upcoming) .article-preview-meta")).to_contain_text("Free")
        expect(page.locator("#recover")).to_be_hidden()
        page.click("[data-start]")
        page.click('[data-step="beacon"]')
        expect(page.locator("#edit")).to_be_visible()
        assert server.origin + "/materials/open/beacon-en.ipynb" in calls
        page.click('[data-step="watch"]')
        SolveExam(page, "0.5")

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
    Write(path, dict(Read(path), id="open", navigation="free", price="0.00", access="free", completion="exam"))
    Build(source, dist, runtime=False)

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/?lang=en#open/watch")
        SolveExam(page, "0.5")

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
            page.goto(server.origin + f"/?lang={locale}")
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
            expect(page.locator("#begin")).to_have_attribute("href", "#zero/flash")
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            page.click("#begin")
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
    conditions = dict(goal=text, document="none", audience=dict(en="Beginners", ru="Начинающие"),
                      prerequisites=dict(en="Addition", ru="Сложение"))
    Write(source / "numbers/course.json", dict(id="numbers", price="0.00", access="free", title=title, label=title,
          intro=text, steps=[step], topic={"en": "Math", "ru": "Математика"}, cover="algebra", conditions=conditions))
    Build(source, dist, runtime=False)

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        calls = []
        page.on("request", lambda request: calls.append(request.url))
        page.goto(server.origin + "/?lang=en")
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
        page.goto(server.origin + "/?lang=ru#zero/beacon")
        expect(page.locator(".current")).to_have_attribute("data-step", "flash")
        expect(page.locator("#buy, #edit")).to_have_count(0)
        page.check('[value="2"]')
        page.click("#check")
        NextLessons(page)
        expect(page.locator("#buy")).to_be_visible()
        expect(page.locator("#edit")).to_have_count(0)


def StaticRoot(tmp_path, source=ROOT / "courses", dist=DIST):
    """Serve the isolated demo as a loopback site without live checkout routes."""

    import shutil

    from academy.preview import Static

    site = Static(demo=True, dist=tmp_path, source=source)
    root = tmp_path / "static"
    root.mkdir()
    shutil.copyfile(dist / "server.json", root / "server.json")
    site.rename(root / "public")

    return root


def CheckStaticCatalog(page, origin, locale="ru", failure=False):
    """Report only fixed startup resource names, status codes and bounded error categories."""

    names = ("shell.js", "effects.js", "markdown-it.min.js", "katex.min.js", "lessons.js", "shop.js",
             "progress.js", "preview.js", "app.js", "catalog.json", "upcoming.json")
    resources = {origin + "/" + name: name for name in names}
    events = {name: [] for name in names}
    errors = []

    def Response(reply):
        """Record status codes only for the allowlisted static assets."""

        if reply.url in resources:
            events[resources[reply.url]].append(reply.status)

    def Failed(request):
        """Keep Chromium network failure categories without request details."""

        if request.url in resources:
            reason = request.failure or ""
            events[resources[request.url]].append(reason if re.fullmatch("net::ERR_[A-Z_]+", reason) else "failed")

    def Error(error):
        """Discard the page exception message and stack."""

        errors.append(error.name if error.name in ("Error", "TypeError", "ReferenceError", "SyntaxError") else "other")

    page.on("response", Response)
    page.on("requestfailed", Failed)
    page.on("pageerror", Error)
    phase = "navigation"

    try:
        page.goto(origin + f"/?lang={locale}")
        phase = "first render"

        if failure:
            expect(page.locator("#view .notice")).to_contain_text(
                "Каталог не загрузился" if locale == "ru" else "Could not load the catalog"
            )
            expect(page.locator("#reload")).to_be_visible()
            expect(page.locator(".shop-link")).to_have_count(0)

        else:
            expect(page.locator(".shop-link")).to_have_text("Магазин" if locale == "ru" else "Shop")

        assert not errors

    except (AssertionError, BrowserError):
        raise AssertionError(f"Static catalog {phase} failed. Resources {events}, page errors {errors}") from None

    finally:
        page.remove_listener("response", Response)
        page.remove_listener("requestfailed", Failed)
        page.remove_listener("pageerror", Error)

    return events


def test_StaticCatalogStartup(tmp_path):
    """Only the failed public list may retry once. Invalid JSON and 404 are terminal."""

    with Running(tmp_path, StaticRoot(tmp_path)) as (server, browser):
        for resource, locale in (("catalog.json", "ru"), ("upcoming.json", "en")):
            for fault, attempts, failure in (("reset", 2, False), (503, 2, False), ("offline", 2, True),
                                             (503, 2, True), (404, 1, True), ("malformed", 1, True)):
                page = browser.new_page(viewport={"width": 1280, "height": 900}, locale="ru-RU", reduced_motion="reduce")
                calls = []

                def Interrupt(route):
                    """Inject only the selected failure into this public GET."""

                    calls.append(route.request.method)

                    if len(calls) > 1 and not failure:
                        route.continue_()

                    elif fault in ("reset", "offline"):
                        route.abort("connectionreset")

                    elif fault == "malformed":
                        route.fulfill(content_type="application/json", body="[")

                    else:
                        route.fulfill(status=fault, body="")

                page.route(server.origin + "/" + resource, Interrupt)
                events = CheckStaticCatalog(page, server.origin, locale, failure)
                assert calls == ["GET"] * attempts, (resource, fault, events)

                if not failure:
                    assert all(outcomes == [200] for name, outcomes in events.items() if name != resource), events

                page.close()


def test_StaticCatalogStartupNavigation(tmp_path):
    """Share in-flight reads across language changes and never replay a status POST."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(reduced_motion="reduce")
        requests = []

        def ChangeLanguage(route):
            """Switch locale before the first catalog response arrives."""

            requests.append(route.request.method)

            if len(requests) == 1:
                page.evaluate("document.getElementById('en').click()")
                route.abort("connectionreset")

            else:
                route.continue_()

        page.route(server.origin + "/catalog.json", ChangeLanguage)
        page.goto(server.origin + "/?lang=ru")
        expect(page.locator(".shop-link")).to_have_text("Shop")
        assert requests == ["GET", "GET"]
        statuses = []

        def RejectStatus(route):
            """Count every attempt to obtain the synthetic learner status."""

            statuses.append(route.request.method)
            route.fulfill(status=503, body="")

        page.route(server.origin + "/api/zero/status", RejectStatus)
        page.click(".demo-link")
        page.click("#begin")
        expect(page.locator("#reload")).to_be_visible()
        assert statuses == ["POST"]


def test_StaticShopAndTransfer(tmp_path, free_source, free_navigation):
    """Use only the isolated static artifact across independent browser profiles."""

    root = StaticRoot(tmp_path, free_source, free_navigation)
    password = "test example only"
    draft = "print('private draft')"

    with Running(tmp_path, root) as (server, browser):
        first = browser.new_page(viewport={"width": 1280, "height": 900}, locale="ru-RU", reduced_motion="reduce")
        requests = []
        first.on("request", lambda request: requests.append(request.url))
        CheckStaticCatalog(first, server.origin)
        expect(first.locator("#restart, #privacy")).to_have_count(0)
        expect(first.locator("#recover")).to_be_hidden()
        first.click(".shop-link")
        CheckShop(first, "ru")
        expect(first.locator("#restart, #buy, #transfer")).to_have_count(0)
        Capture(first, tmp_path / "shop-ru.png")
        first.click(".product:first-of-type .book-art > button")
        featured = Read(DIST / "public/shop.json")["items"][0]
        expect(first.locator("#zoom img")).to_have_attribute("alt", featured["title"]["ru"])
        original = first.locator("#original")
        expect(original).to_have_text("Открыть оригинал ↗")
        expect(original).to_have_attribute("rel", "noopener noreferrer")
        pattern = r"https://storage\.yandexcloud\.kz/history-math-media-kz/originals/[a-f0-9]{64}/"

        for image in first.locator(".book-art img").all():
            stem = image.get_attribute("src").removeprefix("/journal-").removesuffix(".webp")
            assert re.fullmatch(pattern + re.escape(stem) + r"\.(jpg|png)", image.get_attribute("data-original"))

        expect(original).to_have_attribute("href", featured["cover_original"])
        first.keyboard.press("Escape")
        expect(original).not_to_have_attribute("href", re.compile(".+"))
        first.click("#catalog")
        first.click(".demo-link")
        first.click("#begin")
        first.check('[value="2"]')
        first.click("#check")
        first.click('[data-step="beacon"]')
        first.click("#buy")
        first.click("#pay")
        first.fill("#edit", draft)
        first.click("#transfer")
        expect(first.locator("#push, #pull")).to_have_count(0)
        first.fill("#passphrase", password)

        with first.expect_download() as download:
            first.click("#export")

        saved = tmp_path / "zero.academy"
        download.value.save_as(saved)
        assert draft.encode() not in saved.read_bytes()
        first.click("#close")
        first.click("#catalog")
        expect(first.locator(".shop-link")).to_be_visible()
        expect(first.locator("#restart, #transfer")).to_have_count(0)
        first.click('.article-read-more[href="#preview/history"]')
        expect(first.locator(".announcement")).to_be_visible()
        expect(first.locator("#restart, #transfer")).to_have_count(0)
        first.goto(server.origin + "/?lang=ru#zero/watch")
        SolveExam(first, "0,5")

        first.click("#submit")
        expect(first.locator(".success h1")).to_have_text("Экзамен сдан")
        expect(first.locator("#progress")).to_contain_text("2/6")
        assert all("/api/" not in url and url.startswith(server.origin) for url in requests)
        second = browser.new_page(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True)
        second.goto(server.origin + "/?lang=en#shop")
        second.tap("#theme")
        expect(second.locator(".section-title h1")).to_have_text("Shop")
        Capture(second, tmp_path / "shop-en-mobile.png")
        variants = second.locator(".variants img")
        thumbnail = variants.first if variants.count() else second.locator(".book-art img").first
        source = thumbnail.get_attribute("data-original")
        thumbnail.tap()
        expect(second.locator("#original")).to_have_text("Open original ↗")
        expect(second.locator("#original")).to_have_attribute("href", source)
        CheckSpacing(second, "#zoom img, #original, #zoom button", 3)
        second.tap(".article-lightbox__close")
        second.tap("#catalog")
        second.tap(".demo-link")
        second.tap("#begin")
        second.tap("#transfer")
        second.fill("#passphrase", "wrong password")
        second.set_input_files("#archive", saved)
        expect(second.locator("#transfer-note")).to_contain_text("Check the file")
        expect(second.locator("#progress")).to_contain_text("0/6")
        second.fill("#passphrase", password)
        second.set_input_files("#archive", saved)
        expect(second.locator("#progress")).to_contain_text("1/6")
        second.tap('[data-step="beacon"]')
        expect(second.locator("#buy")).to_be_visible()
        second.tap("#buy")
        second.tap("#pay")
        expect(second.locator("#edit")).to_have_value(draft)
        second.once("dialog", lambda dialog: dialog.accept())
        second.tap("#restart")
        expect(second.locator(".current")).to_have_attribute("data-step", "flash")
        expect(second.locator("#progress")).to_contain_text("0/6")
        second.tap('[data-step="beacon"]')
        expect(second.locator("#buy")).to_be_visible()
        assert second.evaluate("localStorage.getItem('draft-zero-beacon')") is None
        assert second.evaluate("localStorage.getItem('language')") == "en"
        assert not Export(server.app.db)["orders"]


def test_EncryptedTransferAfterRecovery(tmp_path, paid_navigation):
    """Require the original grant and prevent an older browser from overwriting newer edits."""

    with Running(tmp_path, paid_navigation) as (server, browser):
        first = browser.new_page()
        second = browser.new_page()
        password = "only a test phrase"
        first.goto(server.origin + "/?lang=en#zero/beacon")
        first.click("#buy")
        first.click("#pay")
        key = first.inner_text("#key")
        first.click("#saved")
        first.fill("#edit", "print('device one')")
        first.click("#transfer")
        first.fill("#passphrase", password)
        first.click("#modal summary")
        first.click("#push")
        expect(first.locator("#transfer-note")).to_contain_text("copy saved")
        second.goto(server.origin + "/?lang=en#zero/beacon")
        second.click("#have")
        second.fill("#token", key)
        second.click("#restore button")
        second.wait_for_selector("#edit")
        second.click("#transfer")
        second.fill("#passphrase", password)
        second.click("#modal summary")
        second.click("#pull")
        expect(second.locator("#edit")).to_have_value("print('device one')")
        second.fill("#edit", "print('device two')")
        second.click("#transfer")
        second.fill("#passphrase", password)
        second.click("#modal summary")
        second.click("#push")
        expect(second.locator("#transfer-note")).to_contain_text("copy saved")
        first.click("#push")
        expect(first.locator("#transfer-note")).to_contain_text("newer copy")
        assert b"device one" not in (tmp_path / "test.db").read_bytes()
        assert password.encode() not in (tmp_path / "test.db").read_bytes()


def test_IndependentLabAndMath(tmp_path):
    """Run a three-cell notebook with a different function, three checks, no pulse chart and a matrix."""

    import shutil

    from academy.build import ROOT, Build, Read, Write

    source, dist = tmp_path / "courses", tmp_path / "site"
    folder = source / "vectors"
    shutil.copytree(ROOT / "courses/zero", folder)
    course = dict(Read(folder / "course.json"), id="vectors", navigation="free", access="free", price="0.00")
    course["steps"] = [course["steps"][0], course["steps"][3]]
    Write(folder / "course.json", course)
    book = Read(folder / "beacon.ipynb")
    book["cells"][0]["source"] = [r"**Matrix** $\begin{pmatrix}1&2\\3&4\end{pmatrix}$ and `$raw$`.",
                                   "\n\n<img src='https://invalid.example/bad'>"]
    book["cells"][2]["source"] = ["a = [2,3]"]
    book["cells"][3]["source"] = ["def Squared(v):\n    return sum(i*i for i in v)\nprint(Squared(sample))"]
    book["cells"].insert(3, dict(book["cells"][2], id="data-vector", source=["sample = a + [4]"]))
    Write(folder / "beacon.ipynb", book)
    checks = [dict(samples=v, expected=sum(i*i for i in v)) for v in ([2, 3, 4], [-1], [1, 0, 0])]
    Write(folder / "beacon.json", dict(function="Squared", examples=checks, hint={"en": "Square", "ru": "Квадрат"}))
    Build(source, dist)
    assert not (dist / "public/materials/vectors/beacon.svg").exists()

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/?lang=en#vectors/beacon")
        expect(page.locator(".prose math mtable")).to_be_visible()
        expect(page.locator(".prose code")).to_have_text("$raw$")
        expect(page.locator("#body img")).to_have_count(0)
        page.click("#run")
        expect(page.locator("#output .ok")).to_contain_text("All checks passed", timeout=30000)
        expect(page.locator("#output pre")).to_contain_text("29")


def test_FirstVisitAndPrivacy(tmp_path):
    """Select the edition locally, honour a first-party signal and keep manual preferences."""

    with Running(tmp_path) as (server, browser):
        for zone, language, expected in (
            ("Europe/Moscow", "en-US", "ru"),
            ("Asia/Kamchatka", "en-GB", "ru"),
            ("Europe/Paris", "ru-RU", "ru"),
            ("Europe/London", "en-GB", "en"),
        ):
            page = browser.new_page(timezone_id=zone, locale=language)
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            page.goto(server.origin)
            expect(page.locator(".article-feed-item")).to_have_count(5)
            expect(page.locator("html")).to_have_attribute("lang", expected)
            heading = "Каталог курсов" if expected == "ru" else "Courses"
            expect(page.locator(".section-title h1")).to_have_text(heading)
            assert page.locator(".article-feed-item h2 a").evaluate_all(
                "items => items.map(item=>item.hash)"
            ) == ["#preview/trading", "#preview/algebra", "#preview/data", "#preview/history", "#zero"]
            expect(page.locator("footer nav:visible a")).to_have_count(6)
            expect(page.locator('footer a[href*="consent"]')).to_have_count(0)
            expect(page.locator(".storage-strip")).to_be_visible()
            assert not page.context.cookies()
            assert page.evaluate("localStorage.length + sessionStorage.length") == 0
            assert all(url.startswith(server.origin + "/") for url in requests)
            page.click(".storage-strip button:visible")
            page.click("#en")
            page.reload()
            expect(page.locator(".section-title h1")).to_have_text("Courses")
            expect(page.locator(".shop-link")).to_have_text("Shop")
            expect(page.locator(".storage-strip")).to_be_hidden()
            page.goto(server.origin + "/?lang=ru#shop")
            expect(page.locator(".section-title h1")).to_have_text("Магазин")
            assert page.url == server.origin + "/#shop"
            page.close()

        page = browser.new_page(locale="en-US", timezone_id="America/New_York")

        def Country(route):
            """Model an optional country header from the same first-party edge."""

            response = route.fetch()
            route.fulfill(response=response, headers={**response.headers, "Server-Timing": 'country;desc="RU"'})

        page.route(server.origin + "/", Country)
        page.goto(server.origin)
        expect(page.locator(".shop-link")).to_have_text("Магазин")
        page.click("#en")
        page.reload()
        expect(page.locator(".shop-link")).to_have_text("Shop")
        blocked = browser.new_page(locale="ru-RU")
        blocked.add_init_script("""for (const name of ['localStorage','sessionStorage']) {
            Object.defineProperty(window,name,{get(){throw new DOMException('Blocked','SecurityError')}});
        }""")
        blocked.goto(server.origin)
        expect(blocked.locator(".shop-link")).to_have_text("Магазин")
        blocked.click("#en")
        blocked.click(".demo-link")
        blocked.click("#begin")
        expect(blocked.locator("#check")).to_be_visible()


def test_MobileStorageNotice(tmp_path):
    """Keep first-visit content and focused actions clear of the notice, including after dismissal."""

    routes = (("shop", ".book-copy h2", ".edition a"), ("catalog", ".section-title h1", "[data-start]"),
              ("zero/flash", "#body", "#check"))

    with Running(tmp_path) as (server, browser):
        for lang in ("ru", "en"):
            for theme in ("dark", "light"):
                for route, content, action in routes:
                    page = browser.new_page(viewport={"width": 375, "height": 900}, is_mobile=True,
                                            has_touch=True, reduced_motion="reduce")

                    if theme == "light":
                        page.add_init_script("localStorage.setItem('theme', 'light')")

                    page.goto(server.origin + f"/?lang={lang}#{route}")
                    target = page.locator(action).first
                    expect(target).to_be_visible()
                    expect(page.locator("html")).to_have_attribute("data-theme", theme)
                    page.evaluate("document.fonts.ready")
                    strip = page.locator(".storage-strip")
                    details = strip.locator("a:visible")
                    dismiss = strip.locator("button:visible")
                    expect(strip).to_be_in_viewport(ratio=1)
                    expect(details).to_be_in_viewport(ratio=1)
                    expect(dismiss).to_be_in_viewport(ratio=1)
                    assert strip.bounding_box()["y"] + strip.bounding_box()["height"] <= (
                        page.locator(content).first.bounding_box()["y"]
                    )
                    assert page.evaluate("document.body.scrollWidth <= innerWidth")
                    details.focus()
                    page.keyboard.press("Tab")
                    expect(dismiss).to_be_focused()

                    for visible in (True, False):
                        target.focus()
                        expect(target).to_be_focused()
                        expect(target).to_be_in_viewport(ratio=1)
                        assert target.evaluate("""el => {
                            const rect = el.getBoundingClientRect();
                            return [rect.top + 1, rect.bottom - 1].every(y =>
                                el.contains(document.elementFromPoint(rect.x + rect.width / 2, y)));
                        }""")

                        if visible:
                            dismiss.focus()
                            expect(dismiss).to_be_in_viewport(ratio=1)
                            page.keyboard.press("Enter")
                            expect(strip).to_be_hidden()

                    page.reload()
                    expect(target).to_be_visible()
                    expect(strip).to_be_hidden()
                    page.close()


def test_InformationPages(tmp_path):
    """Exercise all footer destinations in both themes and with and without scripts."""

    from academy.information import PAGES

    output = Path("build/screens")
    output.mkdir(exist_ok=True)

    with Running(tmp_path) as (server, browser):
        for lang, width in (("ru", 375), ("en", 1366)):
            page = browser.new_page(viewport=dict(width=width, height=820), locale=lang,
                                    is_mobile=width < 700, reduced_motion="reduce")
            page.goto(server.origin + f"/?lang={lang}")
            expect(page.locator(".shop-link")).to_be_visible()
            Capture(page, output / f"notice-{lang}.png")
            page.click(".storage-strip button:visible")

            for slug in PAGES:
                path = f"/{slug}-{lang}.html"
                page.click(f'footer nav:visible a[href="{path}"]')
                expect(page.locator(".information h1")).to_be_visible()
                expect(page.locator("html")).to_have_attribute("lang", lang)
                expect(page.locator(".storage-strip")).to_be_hidden()
                assert page.url == server.origin + path
                expect(page.locator("footer nav:visible a")).to_have_count(len(PAGES))
                expect(page.locator("footer > :not(nav)")).to_have_count(0)
                expect(page.locator("#buy,#restart,#transfer,#recover")).to_have_count(0)
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
                page.click("#theme")
                assert page.evaluate("document.body.scrollWidth <= innerWidth")

                if slug in ("offer", "privacy"):
                    Capture(page, output / f"info-{slug}-{lang}.png")

                if slug == "refunds":
                    page.click(f'.information a[href="/about-{lang}.html#contacts"]')
                    expect(page.locator("#contacts")).to_be_in_viewport()
                    expect(page.locator(f'#contacts a[href="/offer-{lang}.html"]')).to_be_visible()

            other = "en" if lang == "ru" else "ru"
            page.click(f'.language-switch a[lang="{other}"]')
            expect(page.locator("html")).to_have_attribute("lang", other)
            assert page.url.endswith(f"/disclaimer-{other}.html")
            page.click(".information .btn")
            expect(page.locator(".shop-link")).to_be_visible()
            expect(page.locator("html")).to_have_attribute("lang", other)
            page.click(".demo-link")
            page.click("#begin")
            page.check('[value="2"]')
            page.click("#check")
            NextLessons(page)
            expect(page.locator(f'#body a[href="/offer-{other}.html"]')).to_be_visible()
            expect(page.locator(f'#body a[href="/refunds-{other}.html"]')).to_be_visible()
            page.close()

        plain = browser.new_page(java_script_enabled=False)
        plain.goto(server.origin + "/offer-ru.html")
        expect(plain.locator(".information")).to_contain_text("Исполнитель лично")
        plain.click('.language-switch a[lang="en"]')
        expect(plain.locator(".information")).to_contain_text("The instructor")
        expect(plain.locator(".storage-strip")).to_be_hidden()

        for locale in ("en", "ru"):
            plain.goto(server.origin + f"/consent-{locale}.html")
            CheckConsentHeading(plain, server.origin, locale)


def CheckConsentHeading(page, origin, locale):
    """Measure native fragment landing after font settlement without moving the viewport."""

    page.wait_for_url(f"{origin}/privacy-{locale}.html#email-consent", wait_until="load", timeout=5000)
    page.evaluate("document.fonts.ready")
    bounds = page.locator("#email-consent h2").bounding_box()
    assert bounds and 0 <= bounds["y"] < bounds["y"] + bounds["height"] <= page.viewport_size["height"], (
        page.url, page.viewport_size, bounds
    )


def test_WarmConsentFragment(tmp_path):
    """Reuse the unmodified browser cache across language changes without page scripts."""

    with Running(tmp_path) as (server, browser):
        for width, height in ((1280, 720), (375, 812)):
            for first, second in (("en", "ru"), ("ru", "en")):
                page = browser.new_page(viewport=dict(width=width, height=height),
                                        java_script_enabled=False, is_mobile=width < 700)
                page.goto(server.origin + "/offer-ru.html")
                page.click('.language-switch a[lang="en"]')

                for locale in (first, second):
                    for path in (f"/consent-{locale}.html", f"/privacy-{locale}.html#email-consent"):
                        page.goto(server.origin + path)
                        CheckConsentHeading(page, server.origin, locale)
                        displays = page.evaluate("""() => {
                            const heading = document.querySelector('#email-consent h2');
                            const family = getComputedStyle(heading).fontFamily.split(',')[0];
                            return [...document.fonts].filter(font => font.family === family.replace(/["']/g, ''))
                                .map(font => font.display);
                        }""")
                        assert displays == ["optional", "optional"]

                page.close()


def test_MixedConsentFragmentMetrics(tmp_path):
    """The document position of consent must survive independent script subset metrics."""

    def Position(browser, origin, locale, width, height, narrow):
        """Use local faces to make mixed font widths deterministic without network timing."""

        page = browser.new_page(viewport=dict(width=width, height=height), java_script_enabled=False,
                                is_mobile=width < 700)

        def MixedFonts(route):
            """Model one narrower fallback alongside a warm subset in the privacy font."""

            css = (DIST / "public" / route.request.url.rsplit("/", 1)[-1]).read_text(encoding="utf-8")

            for subset in ("latin", "cyrillic"):
                source = f"src:url('/{subset}.woff2') format('woff2')"
                size = 91 if subset == narrow else 100
                assert source in css
                css = css.replace(source, f"size-adjust:{size}%;src:local('Consolas'),local('DejaVu Sans Mono'),"
                                  "local('Liberation Mono'),local('Courier New')")

            route.fulfill(content_type="text/css", body=css)

        page.route("**/style-*.css", MixedFonts)
        page.goto(f"{origin}/privacy-{locale}.html#email-consent")
        CheckConsentHeading(page, origin, locale)
        loaded = page.evaluate("""() => [...document.fonts].filter(font =>
            font.family === 'Privacy Fira' && font.status === 'loaded').length""")
        assert loaded >= (2 if locale == "ru" else 1)
        position = page.locator("#email-consent").evaluate("node => node.getBoundingClientRect().top + scrollY")
        page.close()
        return position

    with Running(tmp_path) as (server, browser):
        for width, height in ((1280, 720), (375, 812)):
            for locale in ("ru", "en"):
                positions = [Position(browser, server.origin, locale, width, height, narrow)
                             for narrow in (None, "latin", "cyrillic")]
                assert max(positions) - min(positions) <= 1, (width, locale, positions)


def test_ConsentFragment(tmp_path):
    """Keep the entire heading visible on first navigation through either public URL without JS."""

    def NarrowFallback(route):
        """Model a narrower system monospace on Linux without downloading another font."""

        css = (DIST / "public" / route.request.url.rsplit("/", 1)[-1]).read_text(encoding="utf-8")
        css = css.replace("'Privacy Fira', ui-monospace", "'Privacy Fira', TestMono, ui-monospace")
        css += """\n@font-face {font-family:TestMono;size-adjust:91%;
                  src:local("DejaVu Sans Mono"),local("Liberation Mono"),local("Courier New")}"""
        route.fulfill(content_type="text/css", body=css)

    def Visit(browser, origin, locale, path, width, height, narrow=False):
        """Delay the script-specific subset while leaving the other responses untouched."""

        page = browser.new_page(viewport=dict(width=width, height=height), java_script_enabled=False,
                                is_mobile=width < 700)
        delayed = "cyrillic.woff2" if locale == "ru" else "latin.woff2"
        fonts = []

        def Stagger(route):
            """Model network timing only. Never delay the geometry assertion."""

            font = route.request.url.rsplit("/", 1)[-1]
            fonts.append(font)

            if font == delayed:
                page.wait_for_timeout(180)

            route.continue_()

        if narrow:
            page.route("**/style-*.css", NarrowFallback)

        page.route("**/*.woff2", Stagger)
        page.goto(origin + path)
        CheckConsentHeading(page, origin, locale)
        assert delayed in fonts and "latin.woff2" in fonts
        page.close()

    with Running(tmp_path) as (server, browser):
        for locale in ("ru", "en"):
            for path in (f"/consent-{locale}.html", f"/privacy-{locale}.html#email-consent"):
                Visit(browser, server.origin, locale, path, 1280, 720)
                Visit(browser, server.origin, locale, path, 375, 812)

                if locale == "ru":
                    Visit(browser, server.origin, locale, path, 1280, 720, narrow=True)


def test_CourseOverview(tmp_path):
    """Keep the introduction public, preserve deep links and resume unfinished work."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(locale="ru-RU")
        requests = []
        page.on("request", lambda request: requests.append(request.url))
        page.goto(server.origin + "/?lang=ru#zero")
        expect(page.locator(".course-lead h1")).to_have_text("Дело о двух маяках")
        expect(page.locator(".course-lead")).to_contain_text("15 мин")
        expect(page.locator("#begin")).to_have_text("Начать курс")
        expect(page.locator(".course-outline h3")).to_have_text(["Уроки", "Практикумы Python", "Экзамен"])
        expect(page.locator(".pass-mark")).to_contain_text("4 / 4")
        expect(page.locator("#buy,#quiz,#edit,#restart,#exam,#recover:visible")).to_have_count(0)
        assert not any("/api/" in url or "/practice/" in url or "pyodide" in url for url in requests)
        assert not Export(server.app.db)["orders"]
        page.click("#en")
        page.reload()
        expect(page.locator("#begin")).to_have_text("Start course")
        expect(page.locator(".course-lead")).to_contain_text("0/6")
        page.click("#begin")
        page.check('[value="2"]')
        page.click("#check")
        page.click(".article-content .eyebrow a")
        expect(page.locator(".course-lead")).to_contain_text("1/6")
        expect(page.locator("#begin")).to_have_attribute("href", "#zero/silence")
        page.click("#catalog")
        expect(page.locator("[data-start]")).to_have_attribute("href", "#zero/silence")
        page.click('.article-preview-link[href="#zero"]')
        expect(page.locator(".course-outline [data-step=beacon]")).to_have_attribute("aria-disabled", "true")
        page.click(".course-outline [data-step=flash]")
        NextLessons(page)
        expect(page.locator("#buy")).to_be_visible()
        expect(page.locator("#edit")).to_have_count(0)
        assert not Export(server.app.db)["orders"]


def test_CompletedCourseLayout(tmp_path):
    """Keep the repeat action clear of the cover and every step on a separate row."""

    with Running(tmp_path) as (server, browser):
        page = browser.new_page(locale="ru-RU", reduced_motion="reduce")
        # Simulate the cached stylesheet from before the course overview existed.
        page.route("**/style.css", lambda route: route.fulfill(content_type="text/css", body=".cover{display:block}"))
        page.goto(server.origin + "/?lang=ru#zero")
        steps = page.locator(".outline-step")
        expect(steps).to_have_count(6)
        steps.evaluate_all("""rows => rows.forEach(row => localStorage.setItem('done-zero-'+row.dataset.step, '1'))""")
        page.evaluate("localStorage.setItem('exam-version-zero','2')")
        page.reload()
        expect(page.locator("#begin")).to_have_text("Повторить курс")
        expect(page.locator(".course-lead .small")).to_contain_text("6/6")

        for width in (320, 388, 680, 681, 1024):
            page.set_viewport_size({"width": width, "height": 900})
            page.evaluate("document.fonts.ready")
            row = page.locator(".course-lead .row").bounding_box()
            image = page.locator(".course-lead img").bounding_box()
            assert row and image
            if width <= 680:
                assert image["y"] >= row["y"] + row["height"] + 16

            else:
                assert image["x"] >= row["x"] + row["width"] + 16

            assert steps.evaluate_all("""rows => rows.every((row, i) => {
                const rect = element => element.getBoundingClientRect();
                const title = row.querySelector('strong');
                return rect(title.nextElementSibling).top >= rect(title).bottom &&
                    (!i || rect(row).top >= rect(rows[i-1]).bottom);
            })""")
            assert page.evaluate("document.body.scrollWidth <= innerWidth")

        page.click("#begin")
        expect(page.locator(".current")).to_have_attribute("data-step", "flash")


def test_SelfServiceKeyReplacement(tmp_path, free_navigation):
    """Recover without a support request, a second purchase or an email address."""

    with Running(tmp_path, free_navigation) as (server, browser):
        first = browser.new_page(locale="en-US")
        second = browser.new_page(locale="ru-RU")
        first.goto(server.origin + "/?lang=en#zero/beacon")
        icon = first.request.get(server.origin + "/favicon.ico")
        assert icon.status == 200 and icon.headers["content-type"].startswith("image/x-icon")
        expect(first.locator(".demo")).to_contain_text("Please don’t buy this demo course.")
        first.click("#buy")
        first.click("#pay")
        old = first.inner_text("#key")
        first.click("#saved")
        first.click("#recover")
        expect(first.locator("#rotate")).to_be_focused()
        expect(first.locator("#bindEmail, #unlink")).to_have_count(0)
        first.click("#rotate")
        new = first.inner_text("#key")
        assert new != old
        first.click("#saved")
        second.goto(server.origin + "/?lang=ru#zero/beacon")
        second.click("#have")
        expect(second.locator("#modal")).to_contain_text("Файл прогресса не заменяет ключ")
        expect(second.locator("#email, #byEmail")).to_have_count(0)
        second.set_viewport_size({"width": 375, "height": 812})
        CheckSpacing(second, "#token, #restore button", 2)
        second.fill("#token", old)
        second.click("#restore button")
        expect(second.locator("#issue")).to_contain_text("Проверьте ключ")
        expect(second.locator("#edit")).to_have_count(0)
        second.set_viewport_size({"width": 1024, "height": 900})
        second.fill("#token", new)
        second.click("#restore button")
        expect(second.locator("#edit")).to_be_visible()
        expect(second.locator("#progress")).to_contain_text("0/6")
        order, = Export(server.app.db)["orders"]
        assert "email_tag" not in order and order["status"] == "paid"
        query = "SELECT COUNT(*) FROM records WHERE k LIKE 'r:%'"
        assert server.app.db.Run(lambda tx: tx.db.execute(query).fetchone()[0]) == 1

        for page in (first, second):
            saved = page.evaluate("JSON.stringify([localStorage,sessionStorage])")
            assert old not in saved and new not in saved
