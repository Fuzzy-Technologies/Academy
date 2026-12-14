"""Preserve bookmarks, progress and grants across synthetic course editions."""

import json
import shutil
from copy import deepcopy

import pytest
from playwright.sync_api import expect
from test_browser import Running
from test_contract import FILE, Client

from academy.build import DIST, ROOT, Build, Read, Write
from academy.identity import CheckRoutes, Normalize
from academy.maintenance import Export


def Source(tmp_path):
    """Use only the existing synthetic course with a temporary author folder."""

    source = tmp_path / "courses"
    shutil.copytree(ROOT / "courses/zero", source / "zero")

    return source, source / "zero/course.json", tmp_path / "site"


def test_StableCatalog():
    """Keep the original pilot contract visible in clean builds and isolate valid module IDs."""

    course = next(c for c in Read(DIST / "public/catalog.json") if c["id"] == "zero")
    assert {"flash", "silence", "fractions", "beacon", "drift", "watch"} <= {s["id"] for s in course["steps"]}
    assert "assessment_digests" not in course
    sample = dict(steps=[dict(id="read", kind="lesson"), dict(id="write", kind="lab")])
    Normalize(sample)
    assert sample["modules"] == ["main"] and all(step["module"] == "main" for step in sample["steps"])
    assert sample["content_version"] == sample["assessment_version"] == 1
    sample["modules"].append("labs")

    for step in sample["steps"]:
        if step["kind"] == "lab":
            step["module"] = "labs"

    Normalize(sample)
    assert sample["steps"][1]["module"] == "labs"


def test_AmbiguousNames():
    """Reject alias loops, reserved paths, ID overlap and old storage key collisions."""

    course = Read(ROOT / "courses/zero/course.json")

    for bad in ({"modules": ["main", "main"]}, {"modules": ["other"]}, {"content_version": True},
                {"assessment_version": 0}, {"assessment_version": 2**53}, {"modules": [None]}):
        with pytest.raises(ValueError):
            Normalize(dict(deepcopy(course), **bad))

    for invalid in ("shop", ["catalog"], ["bad/name"], ["zero"], ["old", "old"], ["next"]):
        with pytest.raises(ValueError):
            CheckRoutes([dict(course, aliases=invalid), dict(course, id="next")])

    for invalid in (["flash"], ["watch"], ["bad name"], ["alias", "alias"]):
        sample = deepcopy(course)
        sample["steps"][0]["aliases"] = invalid

        with pytest.raises(ValueError):
            Normalize(sample)

    with pytest.raises(ValueError, match="progress"):
        CheckRoutes([dict(id="north-east", steps=[dict(id="end")]),
                     dict(id="north", steps=[dict(id="east-end")])])


def test_IdentityUpgrade(tmp_path):
    """Upgrade an unversioned publication and keep the original buyer isolated by canonical ID."""

    source, path, dist = Source(tmp_path)
    Build(source, dist, runtime=False)
    legacy = Read(dist / "server.json")
    legacy.pop("assessment_digests")
    course, = legacy["courses"]

    for field in ("content_version", "assessment_version", "aliases", "modules"):
        course.pop(field)

    for step in course["steps"]:
        step.pop("module")
        step.pop("aliases")

    Write(dist / "server.json", legacy)
    db = tmp_path / "orders.db"
    buyer = Client(db, dist)
    key = buyer.Buy()
    records = Export(buyer.api.db)
    shutil.copytree(source / "zero", source / "advanced")
    Write(source / "advanced/course.json", dict(Read(path), id="advanced", access="paid"))
    changed = dict(Read(path), content_version=2, aliases=["beacons"], title={"ru": "Маяк", "en": "Beacon"})
    changed["steps"][0]["aliases"] = ["start"]
    Write(path, changed)
    Build(source, dist, runtime=False)
    api = Client(db, dist)
    api.headers.update(buyer.headers)
    assert api.Send(FILE).status == 200
    assert api.Send(FILE, "advanced").status == 403
    assert api.Send("recover", "advanced", key=key).status == 403
    assert api.Send("recover", "beacons", key=key).status == 404
    assert api.Send("recover", key=key).status == 200
    assert Export(api.api.db) == records

    previous = (dist / "server.json").read_bytes()
    exam = source / "zero/watch.json"
    original = Read(exam)
    Write(exam, dict(original, threshold=3))

    with pytest.raises(ValueError, match="assessment_version"):
        Build(source, dist, runtime=False)

    assert (dist / "server.json").read_bytes() == previous
    changed["assessment_version"] = 2
    Write(path, changed)
    Build(source, dist, runtime=False)
    published = Read(dist / "public/catalog.json")
    current = next(c for c in published if c["id"] == "zero")
    assert current["steps"][-1]["pass_mark"]["required"] == 3
    assert (current["content_version"], current["assessment_version"]) == (2, 2)

    for updates in (dict(aliases=[]), dict(content_version=1), dict(steps=changed["steps"][:-1]),
                    dict(id="replacement"), dict(access="paid"), dict(assessment_version=1)):
        Write(path, dict(changed, **updates))

        with pytest.raises(ValueError):
            Build(source, tmp_path / "candidate", runtime=False, previous=dist / "server.json")

        assert not (tmp_path / "candidate").exists()

    Write(path, changed)
    original["questions"][0]["id"] = changed["steps"][0]["quiz"]["id"]
    Write(exam, original)

    with pytest.raises(ValueError, match="Invalid question"):
        Build(source, dist, runtime=False)

    assert Read(dist / "public/catalog.json") == published


def test_EditionBookmarks(tmp_path):
    """Round-trip old marks and edits on renamed pages, independent of entitlements."""

    source, path, dist = Source(tmp_path)
    course = dict(Read(path), content_version=2, aliases=["beacons"], title={"ru": "Маяк", "en": "Beacon"})
    course["steps"][0]["aliases"] = ["start"]
    Write(path, course)
    Build(source, dist, runtime=False)
    legacy = dict(version=1, course="zero", done=[s["id"] for s in course["steps"]], drafts=[["beacon", "# draft"]])

    with Running(tmp_path, dist) as (server, browser):
        for lang, width in (("ru", 375), ("en", 1280)):
            page = browser.new_page(viewport=dict(width=width, height=800), is_mobile=width < 700)
            page.goto(server.origin + f"/?lang={lang}#beacons/start")
            expect(page.locator(".current")).to_have_attribute("data-step", "flash")
            assert page.url.endswith("#zero/flash")
            expect(page.locator(".eyebrow")).to_contain_text(course["title"][lang])
            assert page.evaluate("data => restoreSnapshot(course, data)", legacy)
            page.click("#theme")
            page.goto(server.origin + "/#zero/beacon")
            expect(page.locator("#buy")).to_be_visible()
            expect(page.locator("#progress")).to_contain_text("6/6")
            assert page.evaluate("localStorage.getItem('draft-zero-beacon')") == "# draft"
            assert page.request.get(server.origin + "/api/zero/files/beacon-en.ipynb").status == 403
            saved = page.evaluate("snapshot(course)")
            assert saved == dict(legacy, first_completion=dict(content_version=1, assessment_version=1))
            page.evaluate("localStorage.clear()")
            page.reload()
            expect(page.locator("#buy")).to_be_visible()
            assert page.evaluate("data => restoreSnapshot(course, data)", saved)
            assert page.evaluate("snapshot(course)") == saved
            page.goto(server.origin + "/#beacons")
            expect(page.locator("#begin")).to_be_visible()
            assert page.url.endswith("#zero")
            record = page.evaluate("localStorage.getItem('first-completion-zero')")
            assert json.loads(record) == saved["first_completion"]
            page.click("#begin")
            expect(page.locator("#check")).to_be_visible()
            page.evaluate("localStorage.removeItem('done-zero-flash')")
            page.check('[value="5"]')
            page.click("#check")
            assert page.evaluate("snapshot(course)") == saved
            page.evaluate("localStorage.removeItem('first-completion-zero');localStorage.removeItem('done-zero-flash')")
            page.click("#check")
            assert page.evaluate("snapshot(course).first_completion") == dict(content_version=2, assessment_version=1)
            page.close()
