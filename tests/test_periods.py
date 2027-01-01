"""Synthetic cross-module lectures, protected illustrations and assessment boundaries."""

import hashlib
import json
from copy import deepcopy
from io import BytesIO

import pytest
from PIL import Image, ImageDraw, PngImagePlugin
from playwright.sync_api import expect, sync_playwright
from test_rehearsal import AssertSafe, Running

from academy.build import Read, Write
from academy.identity import IsOpen
from academy.illustrations import FigureError
from academy.maintenance import Export
from academy.rehearsal import Rehearse
from academy.sample import Example, Pair

LENGTHS = (3, 3, 2, 2, 2, 2, 1, 2, 2, 1, 1, 1, 1, 1, 1, 2, 2)
ENDINGS = (3, 10, 15, 17)
DRAWINGS = (6, 10, 12, 16, 17, 18, 23)


def Draw(folder, registry, number, step, page):
    """Make an encoded raster with a private metadata field that must disappear."""

    key = f"row-{number}"
    file = folder / "figures" / f"{key}.png"
    image = Image.new("RGB", (800, 200), "white")
    pen = ImageDraw.Draw(image)

    for i in range(5):
        pen.rectangle((30 + 150 * i, 40, 150 + 150 * i, 160), fill=(20, 120, number))

    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Reviewer", "SYNTHETIC-PRIVATE-NOTE")
    image.save(file, pnginfo=metadata)
    page["figures"] = [key]
    position = {6: "before", 10: "after"}.get(number, "inline")

    if position == "inline":
        for lang in ("en", "ru"):
            page["text"][lang] += f"\n\n[[figure:{key}]]\n\n" + ("Sum" if lang == "en" else "Сумма")

    registry[key] = dict(course="counting", step=step, page=page["id"], approval="preview", position=position,
                         alt=Pair("Five squares", "Пять квадратов"), caption=Pair(f"Row {number}", f"Ряд {number}"),
                         sha256=hashlib.sha256(file.read_bytes()).hexdigest())


def Assessment(folder, key, review, count=1, threshold=1):
    """Use only the existing numeric grader."""

    questions = [dict(id=f"{key}-item-{i}", kind="number", review=review, answer="5",
                      text=Pair("Two plus three?", "Сколько будет два плюс три?")) for i in range(count)]
    Write(folder / f"{key}.json", dict(threshold=threshold, questions=questions))


def Crossings(root):
    """Split one period over two modules and share one module across two periods."""

    Example(root / "courses")
    folder = root / "courses/counting"
    (folder / "figures").mkdir()
    course = Read(folder / "course.json")
    titles = {f"part-{i}": Pair(f"Part {i}", f"Часть {i}") for i in range(1, 5)}
    course.update(modules=["start", "middle", "last"], open_modules=["start"], periods=list(titles),
                  period_titles=titles, steps=[])
    steps = course["steps"]
    registry = {}
    number = 0

    for index, length in enumerate(LENGTHS, 1):
        key = f"lecture-{index}"
        period = next(f"part-{i}" for i, end in enumerate(ENDINGS, 1) if index <= end)
        module = "start" if index <= 7 else "middle" if index <= 10 else "last"
        pages = []

        for _ in range(length):
            number += 1
            text = " ".join(["$2+3=5$"] * (6 if number <= 5 else 5))

            if number in (9, 21):
                text += "\n\n| A | B |\n|---|---|\n| 2 | 3 |"

            if number == 1:
                text += '\n\n![remote](https://example.invalid/x.png)\n\n<img src="https://example.invalid/b.png">'

            title = Pair(f"Example {number}", f"Пример {number}")
            page = dict(id=f"page-{number}", text=Pair(text, text), title=title)

            if number in DRAWINGS:
                Draw(folder, registry, number, key, page)

            pages.append(page)

        steps.append(dict(kind="lesson", id=key, module=module, period=period, minutes=2, pages=pages,
                          title=Pair(f"Lecture {index}", f"Лекция {index}")))
        Assessment(folder, key, key)

        if index in ENDINGS:
            test = f"test-{index}"
            steps.append(dict(kind="exam", id=test, module=module, period=period, minutes=1, scope="period",
                              title=Pair("Review", "Повторение")))
            Assessment(folder, test, key)

    steps.append(dict(kind="exam", id="final", module="last", period="part-4", minutes=5, scope="final",
                      title=Pair("Final", "Экзамен")))
    Assessment(folder, "final", "lecture-1", 65, 60)
    Write(folder / "course.json", course)
    Write(folder / "figures.json", registry)

    return folder


def test_MalformedBindings(tmp_path):
    """Reject wrong group references, attachment substitution and unsupported assets."""

    folder = Crossings(tmp_path)
    manifest = folder / "course.json"
    registry = folder / "figures.json"
    original = Read(manifest)
    records = Read(registry)

    for case in ("period", "test", "module", "missing", "repeat", "path", "marker", "unused", "exam"):
        data = deepcopy(original)
        steps = data["steps"]
        page = steps[1]["pages"][-1]

        if case == "period":
            steps[0]["period"] = "unknown"

        elif case == "test":
            steps[3]["period"] = "part-2"

        elif case == "module":
            steps[3]["module"] = "middle"

        elif case == "missing":
            del steps[1]["period"]

        elif case == "repeat":
            page["figures"] *= 2

        elif case == "path":
            page["figures"] = ["../row-6"]

        elif case == "marker":
            page["text"]["en"] += "\n\n[[figure:row-6]]"

        elif case == "unused":
            del page["figures"]

        else:
            steps[-1]["scope"] = "period"

        Write(manifest, data)

        with pytest.raises(ValueError), Rehearse(tmp_path):
            pytest.fail()

    Write(manifest, original)

    for field, invalid in (("approval", "pending"), ("sha256", "0" * 64), ("course", "other"),
                           ("step", "lecture-4"), ("page", "page-5"), ("position", "elsewhere")):
        entries = deepcopy(records)
        entries["row-6"][field] = invalid
        Write(registry, entries)

        with pytest.raises(FigureError), Rehearse(tmp_path):
            pytest.fail()

    image = folder / "figures/row-6.png"
    image.write_bytes(b"<svg/>")
    records["row-6"]["sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
    Write(registry, records)

    with pytest.raises(FigureError, match="invalid PNG"), Rehearse(tmp_path):
        pytest.fail()


def test_MissingPng(tmp_path, capsys):
    """Report a missing asset locally and keep a readable alternative in both languages."""

    folder = Crossings(tmp_path)
    (folder / "figures/row-6.png").unlink()

    with Running(tmp_path) as server, sync_playwright() as pw:
        assert "Missing preview PNG for row-6" in capsys.readouterr().err
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(server.start_url)
        page.click("#en")
        page.click("[data-start]")
        page.click("#begin")
        page.click("#page-next")
        page.click("#page-next")
        Advance(page)
        page.click("#page-next")
        page.click("#page-next")
        expect(page.locator(".lecture-page figure")).to_contain_text("Image unavailable. Five squares")
        expect(page.locator(".lecture-page img")).to_have_count(0)
        page.click("#ru")
        expect(page.locator(".lecture-page figure")).to_contain_text("Изображение недоступно. Пять квадратов")
        browser.close()


def Advance(page):
    """Complete one browser assessment before following the actual next link."""

    page.fill("#exam input", "5")
    page.click("#submit")
    page.click("#lesson-nav .article-navigation__link--next[href]")


def CheckDrawing(page, number, language):
    """Verify language, position, dimensions, response controls and zoom on the actual page."""

    figure = page.locator(".lecture-page figure")
    image = figure.locator("img")
    alt = "Five squares" if language == "en" else "Пять квадратов"
    caption = f"Row {number}" if language == "en" else f"Ряд {number}"
    expect(image).to_have_attribute("alt", alt)
    expect(figure.locator("figcaption")).to_have_text(caption)
    expect(image).to_have_js_property("naturalWidth", 800)
    assert image.evaluate("node => node.clientWidth > 200 && node.clientHeight > 50")
    assert figure.evaluate("node => node.previousElementSibling.matches('.prose')") == (number != 6)
    assert figure.evaluate("node => node.nextElementSibling.matches('.prose')") == (number != 10)
    path = image.get_attribute("src")
    assert path.endswith(f"/page-{number}/row-{number}.png")
    response = page.request.get(image.evaluate("node => node.src"))
    assert response.status == 200 and response.headers["content-type"] == "image/png"
    assert "no-store" in response.headers["cache-control"]
    assert b"SYNTHETIC-PRIVATE-NOTE" not in response.body()

    with Image.open(BytesIO(response.body())) as raster:
        assert raster.getpixel((40, 50)) == (20, 120, number, 255)

    if number == 16:
        image.click()
        expect(page.locator("#zoom-caption")).to_have_text(caption)
        page.keyboard.press("Escape")
        expect(page.locator("#zoom")).not_to_be_visible()

    return path


def Denied(page, server, path):
    """Check direct requests without printing the per-run address."""

    assert page.request.get(server.origin + path).status == 403


@pytest.mark.windows_acceptance
def test_SamePortRestart(tmp_path):
    """Keep the browser open while replacing the server on the exact same origin."""

    Crossings(tmp_path)
    suffix = "/counting/lecture-2/page-6/row-6.png"

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()

        with Running(tmp_path) as first:
            assert page.goto(first.start_url).status == 200
            old = "/figures/" + first.cookie_name + suffix
            assert page.request.get(first.origin + old).status == 200
            port = first.server_port

        assert not first.app.db.path.parent.exists()

        with Running(tmp_path, port=port) as second:
            assert first.origin == second.origin
            Denied(page, second, old)
            assert page.goto(second.start_url).status == 200
            Denied(page, second, old)
            current = "/figures/" + second.cookie_name + suffix
            assert page.request.get(second.origin + current).status == 200

        assert not second.app.db.path.parent.exists()
        browser.close()


@pytest.mark.windows_acceptance
@pytest.mark.parametrize("width", [360, 1366])
@pytest.mark.parametrize("language", ["ru", "en"])
def test_PeriodJourney(tmp_path, width, language):
    """Navigate the independent period and access boundaries with one accepted order."""

    Crossings(tmp_path)

    with Running(tmp_path) as server, sync_playwright() as pw:
        work = server.app.db.path.parent
        catalog = Read(server.files["/catalog.json"])
        course, = catalog
        AssertSafe(course)
        assert "row-" not in json.dumps(course)
        assert len(course["steps"]) == 22
        assert [IsOpen(course, step) for step in course["steps"]] == [True] * 8 + [False] * 14
        assert not any("figures" in path for path in server.files)

        for file in list(server.files.values()) + list((work / "site/paid").rglob("*.json")):
            if file.suffix == ".json":
                data = Read(file)
                AssertSafe(data)
                assert not any(word in json.dumps(data) for word in ("SYNTHETIC-PRIVATE-NOTE", '"approval"', '"sha256"'))

        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 850})
        page.set_default_timeout(7000)
        external = []
        errors = []
        page.on("pageerror", lambda error: errors.append(True))
        page.on("request", lambda req: external.append(True) if not req.url.startswith(server.origin + "/") else None)
        prefix = f"/figures/{server.cookie_name}/counting/"
        free = prefix + "lecture-2/page-6/row-6.png"
        locked = prefix + "lecture-8/page-16/row-16.png"
        Denied(page, server, free)
        page.goto(server.start_url)
        page.click("#" + language)

        if width == 360:
            page.click("#theme")

        page.click("[data-start]")
        expect(page.locator(".course-outline h3")).to_have_count(5)
        page.click("#begin")
        page.evaluate("location.hash='#counting/lecture-4'")
        expect(page.locator(".current")).to_have_attribute("data-step", "lecture-1")
        number = formulas = tables = checks = periods = 0
        paths = []

        for index, length in enumerate(LENGTHS, 1):
            if index == 8:
                expect(page.locator("#buy")).to_be_visible()
                expect(page.locator("#progress")).to_contain_text("8/22")
                assert not Export(server.app.db)["orders"]
                Denied(page, server, "/api/counting/files/lecture-8.json")
                Denied(page, server, locked)
                result = page.request.post(server.origin + "/api/counting/exam", headers={"Origin": server.origin},
                                           data={"step": "lecture-8", "answers": {"lecture-8-item-0": "5"}})
                assert result.status == 403
                page.click("#buy")
                page.click("#reject")
                expect(page.locator("#buy")).to_be_visible()
                Denied(page, server, locked)
                page.click("#buy")
                page.click("#pay")
                page.click("#saved")

            expect(page.locator(".current")).to_have_attribute("data-step", f"lecture-{index}")

            for offset in range(length):
                number += 1
                block = page.locator(".lecture-page")
                expect(block.locator("h2")).to_have_text(
                    f"Example {number}" if language == "en" else f"Пример {number}"
                )
                assert block.locator(".math-error").count() == 0
                formulas += block.locator("math").count()
                tables += block.locator("table").count()
                assert block.locator("img").count() == int(number in DRAWINGS)

                if number in DRAWINGS:
                    paths.append(CheckDrawing(page, number, language))

                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

                if offset + 1 < length:
                    expect(page.locator("#exam")).to_have_count(0)
                    page.click("#page-next")

            Advance(page)
            checks += 1

            if index in ENDINGS:
                expect(page.locator(".current")).to_have_attribute("data-step", f"test-{index}")
                Advance(page)
                periods += 1

        assert (number, checks, periods, formulas, tables) == (29, 17, 4, 150, 2)
        assert len(set(paths)) == 7 and paths[0] == free and paths[3] == locked
        assert sorted(item["status"] for item in Export(server.app.db)["orders"]) == ["failed", "paid"]
        expect(page.locator("#exam input")).to_have_count(65)
        page.locator("#exam input").evaluate_all("nodes=>nodes.forEach((node,i)=>node.value=i<59?'5':'0')")
        page.click("#submit")
        expect(page.locator("#score")).to_contain_text("59 / 65")
        expect(page.locator("#progress")).to_contain_text("21/22")
        page.locator("#exam input").nth(59).fill("5")
        page.click("#submit")
        expect(page.locator(".success")).to_contain_text("60 / 65")
        expect(page.locator("#progress")).to_contain_text("22/22")
        assert not errors and not external

        for wrong in ("lecture-9/page-16/row-16", "lecture-8/page-17/row-16", "lecture-8/page-16/row-17"):
            Denied(page, server, prefix + wrong + ".png")

        Denied(page, server, locked.replace("/counting/", "/different/"))
        Denied(page, server, locked.replace(".png", ".svg"))
        assert page.request.get(server.origin + locked).status == 200

        def Expire(tx):
            """End the local grant sessions without changing the order."""

            for key, record in tx.Page("s:", "s;", 10):
                tx.Put(key, dict(record, expires=0))

        server.app.db.Run(Expire)
        Denied(page, server, locked)
        browser.close()

    assert not work.exists()

    with Running(tmp_path) as restarted, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.goto(restarted.start_url)
        Denied(page, restarted, free)
        Denied(page, restarted, locked)
        browser.close()
