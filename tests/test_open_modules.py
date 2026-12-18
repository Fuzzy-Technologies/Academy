"""Verify complete module previews on synthetic versions of the lighthouse."""

import json
import shutil

import pytest
from playwright.sync_api import expect
from test_browser import Running
from test_contract import Client

from academy.build import ROOT, Build, Read, Write
from academy.identity import CheckManifest, Normalize
from academy.maintenance import Export
from academy.release_check import CourseFiles


def Modules(tmp_path, access="paid"):
    """Keep the original pilot untouched while adding a short first-module test."""

    source, dist = tmp_path / "source", tmp_path / "dist"
    folder = source / "zero"
    shutil.copytree(ROOT / "courses/zero", folder)
    path = folder / "course.json"
    course = Read(path)
    modules = ["initial", "advanced"]
    opened = modules if access == "free" else ["initial"]
    course.update(access=access, navigation="free", modules=modules, open_modules=opened)

    if access == "free":
        course["price"] = "0.00"

    flash, silence, fractions, beacon, drift, watch = course["steps"]
    quiz = dict(watch, id="checkpoint", title=dict(en="Module test", ru="Тест модуля"))
    # Keep the checkpoint independent of the order of the later lessons.
    question = dict(id="first", kind="choice", review="flash", answer="count",
                    text=dict(en="Divide the total by what?", ru="На что делить сумму?"),
                    options=dict(count=dict(en="Window count", ru="Число окон"),
                                 peak=dict(en="Peak value", ru="Максимум")))
    Write(folder / "checkpoint.json", dict(threshold=1, questions=[question]))
    course["steps"] = [flash, silence, beacon, quiz, fractions, drift, watch]

    for step in course["steps"]:
        step["module"] = "initial" if step in (flash, silence, beacon, quiz) else "advanced"

    Write(path, course)
    Build(source, dist, runtime=False)
    return source, path, dist


@pytest.mark.parametrize("access", ["free", "demo", "paid"])
def test_ModuleDelivery(tmp_path, access):
    """Place charts, questions and student files on exactly one side of the boundary."""

    _, path, dist = Modules(tmp_path, access)
    config = Read(dist / "server.json")
    CheckManifest(config, baseline=True)
    course, = config["courses"]
    public = dist / "public"
    files = public / "materials/zero"
    private = dist / "paid/zero"
    free = access == "free"
    assert (public / "pulse-zero-silence.svg").exists()
    assert (public / "pulse-zero-fractions.svg").exists() == free
    assert ("text" in course["steps"][4]) == free
    assert (files / "watch.json").exists() == free
    assert (private / "watch.json").exists() != free
    assert (files / "beacon.svg").exists()
    assert not (private / "beacon.json").exists()

    for lang in ("en", "ru"):
        for suffix in ("ipynb", "html"):
            assert (files / f"beacon-{lang}.{suffix}").exists()
            assert (files / f"drift-{lang}.{suffix}").exists() == free

    for file in files.iterdir():
        assert all(marker not in file.read_bytes() for marker in (b"PRIVATE_", b'"answer":', b"AUTHOR_"))

    inventory = {f"source/courses/zero/{file.name}": b"sample" for file in path.parent.iterdir()}
    inventory.update({f"objects/public/{file.name}": b"sample" for file in public.glob("pulse-*.svg")})
    actual = {f"objects/{p.relative_to(dist).as_posix()}" for d in (private, files) for p in d.glob("*")}
    assert CourseFiles(inventory, course) == actual
    client = Client(tmp_path / "test.db", dist)
    assert json.loads(client.Send("exam", step="checkpoint", answers={"first": "count"}).body)["passed"]

    if free:
        assert client.Send("order").status == 403

    assert not Export(client.api.db)["orders"]
    client.api.merchant = None
    reply = client.Send("exam", step="checkpoint", answers={"first": "count"})
    assert json.loads(reply.body)["passed"]
    assert client.Send("order").status == 403

    if not free:
        assert client.Send("exam", step="watch", answers={}).status == 403
        config["open_exams"]["zero"]["watch"] = Read(private / "watch.json")

        with pytest.raises(ValueError, match="exam keys"):
            CheckManifest(config, baseline=True)

        client = Client(tmp_path / "test.db", dist)
        assert client.Send("files/drift-en.ipynb").status == 403
        assert client.Send("files/fractions.json").status == 403
        assert client.Send("exam", step="watch", answers={}).status == 403
        assert not Export(client.api.db)["orders"]
        client.Buy()
        assert client.Send("files/drift-en.ipynb").status == 200
        assert client.Send("files/beacon-en.ipynb").status == 403


def test_ModuleReorder(tmp_path):
    """Preserve file visibility on reorder and reject inconsistent declarations or upgrades."""

    source, path, dist = Modules(tmp_path)
    course = Read(path)
    steps = course["steps"]
    steps[1], steps[4] = steps[4], steps[1]
    course["modules"].reverse()
    Write(path, course)
    Build(source, dist, runtime=False)
    assert (dist / "paid/zero/fractions.json").exists()
    assert not (dist / "public/pulse-zero-fractions.svg").exists()

    for invalid in (None, "initial", [], ["absent"], ["initial", "initial"], ["advanced"], course["modules"]):
        with pytest.raises(ValueError, match="open module"):
            Normalize(dict(course, open_modules=invalid))

    steps[5]["module"] = "initial"
    Write(path, course)

    with pytest.raises(ValueError, match="incompatible published step"):
        Build(source, dist, runtime=False)

    assert not (dist / "public/materials/zero/drift-en.ipynb").exists()


def test_ModuleBrowsers(tmp_path):
    """Complete a module check from fresh desktop and phone contexts without ordering."""

    _, _, dist = Modules(tmp_path)

    with Running(tmp_path, dist) as (server, browser):
        for lang, width in (("ru", 375), ("en", 1366)):
            page = browser.new_page(viewport={"width": width, "height": 812}, reduced_motion="reduce")

            if lang == "en":
                page.add_init_script("localStorage.setItem('theme', 'light')")

            home = server.origin + f"/?lang={lang}#zero/"
            page.goto(home + "silence")
            expect(page.locator("#check")).to_be_visible()
            page.goto(home + "beacon")
            expect(page.locator("#download")).to_be_visible()
            page.goto(home + "checkpoint")
            page.check('[name="first"][value="peak"]')
            page.click("#submit")
            expect(page.locator("#score")).to_contain_text("0 / 1")
            page.check('[name="first"][value="count"]')
            page.click("#submit")
            expect(page.locator(".success")).to_contain_text("1 / 1")
            page.goto(home + "drift")
            expect(page.locator("#buy")).to_be_visible()
            assert page.request.get(server.origin + "/materials/zero/drift-en.ipynb").status == 404
            assert page.request.get(server.origin + "/api/zero/files/drift-en.ipynb").status == 403
            page.context.close()

        assert not Export(server.app.db)["orders"]
