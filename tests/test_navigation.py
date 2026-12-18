"""Check lesson prerequisites and key-only recovery in clean profiles."""

import base64
import json
import re
import shutil

import pytest
from playwright.sync_api import expect
from test_browser import NextLessons, Running
from test_contract import Client

from academy.build import DIST, ROOT, Build, Read, Write
from academy.identity import CheckManifest
from academy.maintenance import Export


def test_DefaultSequence(tmp_path):
    """Apply the default to old sources, validate publications and resolve old bookmarks."""

    source = tmp_path / "courses"
    folder = shutil.copytree(ROOT / "courses" / "zero", source / "zero")
    path = folder / "course.json"
    course = Read(path)
    course.pop("navigation", None)
    course["aliases"] = ["beacons"]
    course["steps"][-1]["aliases"] = ["final"]
    Write(path, course)
    dist = tmp_path / "dist"
    Build(source, dist, runtime=False)
    published = Read(dist / "server.json")
    assert published["courses"][0]["navigation"] == "sequential"
    assert Read(dist / "public/catalog.json")[0]["navigation"] == "sequential"
    published["courses"][0].pop("navigation")
    CheckManifest(published, baseline=True)
    published["courses"][0]["navigation"] = "allow"

    with pytest.raises(ValueError, match="navigation"):
        CheckManifest(published, baseline=True)

    Write(path, dict(course, navigation=False))

    with pytest.raises(ValueError, match="navigation"):
        Build(source, tmp_path / "invalid", runtime=False)

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/?lang=en#beacons/final")
        expect(page.locator(".current")).to_have_attribute("data-step", "flash")
        assert page.url.endswith("#zero/flash")
        expect(page.locator("#buy, #exam")).to_have_count(0)


def test_FreeNavigation(tmp_path, free_navigation):
    """Allow a direct jump under the explicit setting and retain the purchase boundary."""

    with Running(tmp_path, free_navigation) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/?lang=en#zero/silence")
        expect(page.locator(".current")).to_have_attribute("data-step", "silence")
        expect(page.locator(".syllabus [href]")).to_have_count(6)
        expect(page.locator("#lesson-nav .article-navigation__link--next")).to_have_attribute("href", "#zero/fractions")
        page.goto(server.origin + "/?lang=en#zero/watch")
        expect(page.locator("#buy")).to_be_visible()
        expect(page.locator("#exam")).to_have_count(0)
        assert not Export(server.app.db)["orders"]


@pytest.mark.parametrize("access", ["demo", "paid"])
def test_LocalOnlyRecovery(tmp_path, paid_navigation, access):
    """Reject obsolete operations without disclosing or modifying historical data."""

    path = tmp_path / "synthetic.db"
    dist = paid_navigation if access == "paid" else DIST
    client = Client(path, dist)
    key = client.Buy()
    invoice = Export(client.api.db)["orders"][0]["id"]
    packet = base64.b64encode(bytes([1]) + bytes(60)).decode()
    legacy = dict(revision=1, packet=packet)
    db = client.api.db
    db.Run(lambda tx: tx.Put("progress:" + invoice, legacy))
    request = dict(purpose="bind", email="student@example.test", consent="2026-12-14")
    fresh = Client(path, dist)

    for device in (client, fresh):
        assert device.Send("mail", **request).status == 403
        assert device.Send("verify", **request, code="123456").status == 403
        assert device.Send("unlink").status == 403
        assert device.Send("save", revision=1, packet=packet).status == 403
        assert device.Send("load").status == 403
        assert device.Send("recover", **request).status == 403

    assert db.Run(lambda tx: tx.Get("progress:" + invoice)) == legacy
    assert request["email"].encode() not in path.read_bytes()
    assert fresh.Send("recover", key=key).status == 200
    assert json.loads(fresh.Send("status").body) == {"status": "paid", "simulator": True}
    rotated = json.loads(fresh.Send("rotate").body)
    assert set(rotated) == {"status", "key"} and rotated["status"] == "paid"
    assert Client(path, dist).Send("recover", key=key).status == 403
    assert Client(path, dist).Send("recover", key=rotated["key"]).status == 200


@pytest.mark.windows_acceptance
def test_SequentialTransfer(tmp_path):
    """Restore progress and access separately, keeping all lesson entry points in sync."""

    with Running(tmp_path) as (server, browser):
        assert not (tmp_path / "preview.key").exists()
        first = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        urls = []
        first.on("request", lambda request: urls.append(request.url))
        home = server.origin + "/?lang=ru#zero"
        first.goto(home)
        expect(first.locator(".course-outline [href]")).to_have_count(1)
        expect(first.locator(".course-outline [aria-disabled=true]:not([href])")).to_have_count(5)
        first.goto(home + "/watch")
        expect(first.locator(".current")).to_have_attribute("data-step", "flash")
        expect(first.locator(".article-content > .notice")).to_contain_text("первому непройденному")
        assert first.url.endswith("#zero/flash")
        first.reload()
        expect(first.locator(".syllabus [aria-disabled=true]:not([href])")).to_have_count(5)
        expect(first.locator(".syllabus + h1")).to_be_visible()
        assert first.evaluate("""document.querySelector('.syllabus').getBoundingClientRect().bottom
            <= document.querySelector('.article-content h1').getBoundingClientRect().top""")
        first.check('[value="1"]')
        first.click("#check")
        expect(first.locator(".syllabus [href]")).to_have_count(1)
        first.check('[value="2"]')
        first.click("#check")
        expect(first.locator(".syllabus [href]")).to_have_count(2)
        first.evaluate("location.hash = '#zero/drift'")
        expect(first.locator(".current")).to_have_attribute("data-step", "silence")
        assert first.url.endswith("#zero/silence")
        expect(first.locator("#buy, #exam, #edit")).to_have_count(0)
        assert not any("/files/" in url or "/order" in url for url in urls)
        first.locator('.syllabus [data-step="flash"]').press("Enter")
        expect(first.locator(".current")).to_have_attribute("data-step", "flash")
        NextLessons(first)
        first.click("#buy")
        first.click("#pay")
        key = first.inner_text("#key")
        expect(first.locator("#modal")).to_contain_text("восстановить доступ к курсу не получится")
        expect(first.locator("#bindNow")).to_have_count(0)
        first.click("#saved")
        expect(first.locator("#edit")).to_be_visible()
        first.goto(home + "/watch")
        expect(first.locator(".current")).to_have_attribute("data-step", "beacon")
        expect(first.locator("#exam, #bindEmail, #unlink")).to_have_count(0)
        draft = "# synthetic draft"
        first.fill("#edit", draft)
        first.click("#transfer")
        expect(first.locator("#modal")).to_contain_text("весь прогресс и черновики будут потеряны")
        expect(first.locator("#push, #pull")).to_have_count(0)
        password = "synthetic file password"
        first.fill("#passphrase", password)

        with first.expect_download() as downloaded:
            first.click("#export")

        assert downloaded.value.suggested_filename == "zero.academy"
        saved = downloaded.value.path()
        assert draft.encode() not in saved.read_bytes()
        second = browser.new_page()
        second.goto(server.origin + "/?lang=en#zero/flash")
        second.click("#transfer")
        second.fill("#passphrase", "wrong password")
        second.set_input_files("#archive", saved)
        expect(second.locator("#transfer-note")).to_contain_text("Check the file")
        expect(second.locator("#progress")).to_contain_text("0/6")
        second.fill("#passphrase", password)
        second.set_input_files("#archive", saved)
        expect(second.locator("#progress")).to_contain_text("3/6")
        second.click('.syllabus [data-step="beacon"]')
        expect(second.locator("#buy")).to_be_visible()
        expect(second.locator("#edit")).to_have_count(0)
        second.click("#have")
        expect(second.locator("#byEmail")).to_have_count(0)
        second.fill("#token", key)
        second.click("#restore button")
        expect(second.locator("#edit")).to_have_value(draft)
        second.once("dialog", lambda dialog: dialog.accept())
        second.click("#restart")
        expect(second.locator("#progress")).to_contain_text("0/6")
        second.goto(server.origin + "/?lang=en#zero/watch")
        expect(second.locator(".current")).to_have_attribute("data-step", "flash")
        expect(second.locator("#access-tools")).to_be_visible()
        assert len(Export(server.app.db)["orders"]) == 1
        assert not (tmp_path / "latest-code.txt").exists()


@pytest.mark.windows_acceptance
def test_ResumePartialLab(tmp_path):
    """Keep a passed lab with earlier gaps, then open the second lab without repeating the first."""

    with Running(tmp_path) as (server, browser):
        context = browser.new_context(reduced_motion="reduce")
        page = context.new_page()
        home = server.origin + "/?lang=ru#zero/"
        page.goto(home + "flash")
        expect(page.locator("#check")).to_be_visible()
        saved = dict(version=1, course="zero", done=["beacon"], drafts=[])
        assert page.evaluate("data=>restoreSnapshot(course,data)", saved)
        page.goto(home + "beacon")
        page.click("#buy")
        page.click("#pay")
        page.click("#saved")
        solution = page.input_value("#edit").replace("return sum(values)", "return sum(values) / len(values)")
        page.fill("#edit", solution)
        page.click("#run")
        expect(page.locator("#output .ok")).to_contain_text("Обе проверки", timeout=30000)
        expect(page.locator("#progress")).to_contain_text("1/6")
        expect(page.locator("#output")).not_to_contain_text("Переходите к следующему шагу")
        forward = page.locator("#lesson-nav .article-navigation__link--next")
        expect(forward).to_have_attribute("href", "#zero/flash")
        expect(forward).to_contain_text("Пропущенный шаг")
        expect(page.locator("#lesson-nav [href='#zero/flash']")).to_have_count(1)
        expect(page.locator(".syllabus [data-step=drift]")).to_have_attribute("aria-disabled", "true")
        sibling = context.new_page()
        sibling.goto(home + "drift")
        expect(sibling.locator(".current")).to_have_attribute("data-step", "flash")
        sibling.close()
        page.click("#en")
        expect(forward).to_contain_text("Missed step")
        expect(page.locator("#edit")).to_have_value(solution)
        page.click("#ru")
        other = context.new_page()
        other.goto(home + "beacon")
        expect(other.locator("#edit")).to_have_value(solution)
        forward.press("Enter")
        expect(page.locator(".current")).to_have_attribute("data-step", "flash")

        for step, answer, following in (("flash", "2", "silence"), ("silence", "0", "fractions"),
                                        ("fractions", "0.5", "drift")):
            expect(page.locator(".current")).to_have_attribute("data-step", step)
            page.check(f'[value="{answer}"]')
            page.click("#check")
            expect(forward).to_have_attribute("href", "#zero/" + following)
            expect(other.locator(".article-navigation__link--next")).to_have_attribute("href", "#zero/" + following)
            forward.press("Enter")

        expect(page.locator(".current")).to_have_attribute("data-step", "drift")
        expect(page.locator("#progress")).to_contain_text("4/6")
        expect(page.locator("#edit")).to_have_value(re.compile(r"// len"))
        expect(other.locator(".syllabus [data-step=drift]")).to_have_attribute("href", "#zero/drift")
        expect(other.locator("#progress")).to_contain_text("4/6")
        expect(other.locator("#edit")).to_have_value(solution)
        expect(other.locator("#lesson-nav")).not_to_contain_text("Пропущенный шаг")
        assert len(Export(server.app.db)["orders"]) == 1
