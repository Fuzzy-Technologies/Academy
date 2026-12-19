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
from academy.release_check import CheckCatalog

pytestmark = pytest.mark.windows_acceptance
ORIGINAL = dict(content_version=1, assessment_version=1)
SECOND = dict(content_version=2, assessment_version=2)


def Source(tmp_path):
    """Use only the existing synthetic course with a temporary author folder."""

    source = tmp_path / "courses"
    shutil.copytree(ROOT / "courses/zero", source / "zero")

    path = source / "zero/course.json"
    Write(path, dict(Read(path), **ORIGINAL))

    return source, path, tmp_path / "site"


def Unversioned(config):
    """Recreate the last complete pre-edition manifest without mixing its two formats."""

    legacy = deepcopy(config)
    legacy.pop("assessment_digests")

    for course in legacy["courses"]:
        for field in ("content_version", "assessment_version", "aliases", "modules", "legacy_required"):
            course.pop(field)

        for step in course["steps"]:
            step.pop("module")
            step.pop("aliases")

    return legacy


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


def test_ReleaseCatalog():
    """Accept the actual build and the former schema without allowing a partial upgrade."""

    config = Read(DIST / "server.json")
    catalog = Read(DIST / "public/catalog.json")
    CheckCatalog(config, catalog)
    legacy = Unversioned(config)
    CheckCatalog(legacy, legacy["courses"])
    digests = config.pop("assessment_digests")

    for fields in ({}, dict(assessment_digests=None), dict(assessment_digests={}),
                   dict(assessment_digests=dict(digests, extra="a" * 64)),
                   dict(assessment_digests=dict(digests, zero="x" * 64)),
                   dict(assessment_digests=dict(digests, zero=0)),
                   dict(assessment_digests=digests, unexpected=True)):
        with pytest.raises(ValueError):
            CheckCatalog(dict(config, **fields), catalog)

    config["assessment_digests"] = digests
    config["courses"][0]["assessment_digests"] = digests

    with pytest.raises(ValueError):
        CheckCatalog(config, config["courses"])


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
    legacy = Unversioned(Read(dist / "server.json"))
    course, = legacy["courses"]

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
    assert current["legacy_required"] == sorted(step["id"] for step in course["steps"])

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


@pytest.mark.parametrize("edition", [ORIGINAL, SECOND], ids=["same", "raised"])
def test_PaidPreviewIdentity(tmp_path, edition):
    """A reorder must never publish an existing private lesson, even after an edition bump."""

    source, path, dist = Source(tmp_path)
    course = dict(Read(path), access="paid")
    Write(path, course)
    Build(source, dist, runtime=False)
    baseline = dist / "server.json"
    original = {file.relative_to(dist): file.read_bytes() for file in dist.rglob("*") if file.is_file()}
    assert (dist / "paid/zero/silence.json").is_file()
    assert not (dist / "public/pulse-zero-silence.svg").exists()
    steps = course["steps"]
    steps[0], steps[1] = steps[1], steps[0]
    Write(path, dict(course, **edition))

    with pytest.raises(ValueError, match="lesson visibility"):
        Build(source, dist, runtime=False)

    with pytest.raises(ValueError, match="lesson visibility"):
        Build(source, tmp_path / "clean", runtime=False, previous=baseline)

    assert not (tmp_path / "clean").exists()
    assert {file.relative_to(dist): file.read_bytes() for file in dist.rglob("*") if file.is_file()} == original
    steps[0], steps[1] = steps[1], steps[0]
    steps[1], steps[2] = steps[2], steps[1]
    Write(path, dict(course, **edition))
    Build(source, dist, runtime=False)
    assert [s["id"] for s in Read(dist / "public/catalog.json")[0]["steps"] if "text" in s] == ["flash"]


def test_RejectDamagedBaselines(tmp_path):
    """Both history sources must be valid before comparison, even if a second copy is intact."""

    source, path, dist = Source(tmp_path)
    Build(source, dist, runtime=False)
    current = dist / "server.json"
    previous = tmp_path / "previous.json"
    catalog = (dist / "public/catalog.json").read_bytes()
    config = Read(current)
    Write(path, dict(Read(path), **SECOND))

    def Reject(bad):
        """Check automatic, explicit and combined baseline paths without replacing the site."""

        for invalid, valid in ((previous, current), (current, previous)):
            Write(valid, config)
            invalid.write_text(bad, encoding="utf-8")

            with pytest.raises(ValueError):
                Build(source, dist, runtime=False, previous=previous)

            assert (dist / "public/catalog.json").read_bytes() == catalog
            assert invalid.read_text(encoding="utf-8") == bad and Read(valid) == config

    without = deepcopy(config)
    without.pop("assessment_digests")
    Reject(json.dumps(without))
    Reject('{"courses": [], ' + json.dumps(config)[1:])
    Reject(json.dumps(dict(config, courses=[])))
    Reject(json.dumps(dict(config, exams={})))
    Reject(json.dumps(dict(config, assessment_digests={"zero": ""})))
    Reject(json.dumps(dict(config, assessment_digests={"other": "a" * 64})))
    Reject(json.dumps(dict(config, unexpected=True)))

    for changes in (dict(content_version=True), dict(assessment_version=1.5), dict(content_version=0),
                    dict(assessment_version=2**53), dict(aliases=["shop"]), dict(aliases=["zero"]),
                    dict(modules=["main", "main"]), dict(modules=["missing"]), dict(legacy_required=[]),
                    dict(legacy_required=["watch", "watch"]), dict(legacy_required=["unknown"])):
        bad = deepcopy(config)
        bad["courses"][0].update(changes)
        Reject(json.dumps(bad))

    for changes in (dict(aliases=["watch"]), dict(module="unknown")):
        bad = deepcopy(config)
        bad["courses"][0]["steps"][0].update(changes)
        Reject(json.dumps(bad))

    for legacy in (False, True):
        for field in (("id", "completion") if legacy else ("assessment_version", "modules", "legacy_required")):
            bad = Unversioned(config) if legacy else deepcopy(config)
            bad["courses"][0].pop(field)
            Reject(json.dumps(bad))

    mixed = Unversioned(config)
    mixed["courses"][0]["steps"][0]["aliases"] = []
    Reject(json.dumps(mixed))

    Write(previous, without)

    with pytest.raises(ValueError, match="assessment digests"):
        Build(source, tmp_path / "clean", runtime=False, previous=previous)

    assert not (tmp_path / "clean").exists()
    Write(current, without)

    with pytest.raises(ValueError, match="assessment digests"):
        Build(source, dist, runtime=False)

    current.unlink()

    with pytest.raises(ValueError, match="Missing current server manifest"):
        Build(source, dist, runtime=False)

    assert (dist / "public/catalog.json").read_bytes() == catalog
    Write(current, config)
    Write(previous, Unversioned(config))
    Build(source, dist, runtime=False, previous=previous)
    assert Read(current)["courses"][0]["content_version"] == 2


def test_OriginalRequirements(tmp_path):
    """Reject invalid or conflicting history before replacing the current catalog."""

    source, path, dist = Source(tmp_path)
    Build(source, dist, runtime=False)
    Write(path, dict(Read(path), **SECOND))
    Build(source, dist, runtime=False)
    published = Read(dist / "public/catalog.json")
    previous = Read(dist / "server.json")

    for required in (["unknown"], ["watch", "watch"], ["watch"]):
        previous["courses"][0]["legacy_required"] = required
        Write(tmp_path / "previous.json", previous)

        with pytest.raises(ValueError, match="original completion requirements"):
            Build(source, dist, runtime=False, previous=tmp_path / "previous.json")

        assert Read(dist / "public/catalog.json") == published


def test_EditionBookmarks(tmp_path):
    """Round-trip old marks and edits on renamed pages, independent of entitlements."""

    source, path, dist = Source(tmp_path)
    Build(source, dist, runtime=False)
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
            expect(page.locator(".current")).to_have_attribute("data-step", "flash")
            expect(page.locator("#buy")).to_have_count(0)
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
            page.check('[value="2"]')
            page.click("#check")
            assert page.evaluate("snapshot(course)") == saved
            page.evaluate("localStorage.removeItem('first-completion-zero');localStorage.removeItem('done-zero-flash')")
            page.click("#check")
            assert page.evaluate("snapshot(course).first_completion") == dict(content_version=2, assessment_version=1)
            page.close()


@pytest.mark.parametrize("transfer", [False, True], ids=["local", "snapshot"])
@pytest.mark.parametrize("change", ["same", "extra", "exam", "unknown", "third", "original-exam"])
def test_LegacyCompletion(tmp_path, change, transfer):
    """Keep the original requirements separate from eligibility in a later edition."""

    source, path, dist = Source(tmp_path)
    initial = dict(Read(path), id="legacy")
    Write(path, initial)

    if change == "original-exam":
        initial["completion"] = "exam"
        Write(path, initial)

    if change != "unknown":
        Build(source, dist, runtime=False)

    marks = ["watch"] if change in ("exam", "original-exam") else [s["id"] for s in initial["steps"]]
    legacy = dict(version=1, course="legacy", done=marks, drafts=[])
    updated = dict(initial, **SECOND, completion="exam" if change == "exam" else "all")

    if change in ("extra", "third"):
        lesson = deepcopy(initial["steps"][0])
        lesson["id"] = "extra"
        lesson["quiz"]["id"] = "extra-quiz"
        updated["steps"].append(lesson)

    Write(path, updated)
    Build(source, dist, runtime=False)

    if change == "third":
        Write(path, dict(updated, content_version=3, assessment_version=3))
        Build(source, tmp_path / "clean", runtime=False, previous=dist / "server.json")
        dist = tmp_path / "clean"

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        step = "extra" if change in ("extra", "third") else "flash"
        page.goto(server.origin + "/#legacy/" + step)
        expect(page.locator("#check")).to_be_visible()

        if transfer:
            assert page.evaluate("data => restoreSnapshot(course, data)", legacy)

        else:
            page.evaluate("ids => ids.forEach(id => localStorage.setItem('done-legacy-'+id, '1'))", marks)

        page.reload()
        page.goto(server.origin + "/#legacy/" + step)
        expect(page.locator(".current")).to_have_attribute("data-step", step)
        expect(page.locator("#check")).to_be_visible()
        assert page.evaluate("complete(course)") == (change in ("same", "exam", "unknown"))
        expected = None if change in ("exam", "unknown") else ORIGINAL
        assert page.evaluate("snapshot(course).first_completion") == expected

        if step == "extra":
            page.check('[value="2"]')
            page.click("#check")
            expect(page.locator("#progress")).to_contain_text("7/7")
            assert page.evaluate("snapshot(course).first_completion") == ORIGINAL

        if expected:
            later = dict(legacy, first_completion=SECOND)
            assert page.evaluate("data => restoreSnapshot(course, data)", later)
            assert page.evaluate("snapshot(course).first_completion") == ORIGINAL


def test_SeparateHistories(tmp_path):
    """Do not infer a past completion from combined marks or an explicit unknown edition."""

    source, path, dist = Source(tmp_path)
    Write(path, dict(Read(path), id="legacy"))
    Build(source, dist, runtime=False)
    course = dict(Read(path), **SECOND)
    Write(path, course)
    Build(source, dist, runtime=False)
    legacy = dict(version=1, course="legacy", done=[s["id"] for s in course["steps"]], drafts=[])

    with Running(tmp_path, dist) as (server, browser):
        page = browser.new_page()
        page.goto(server.origin + "/#legacy/flash")
        expect(page.locator("#check")).to_be_visible()
        page.evaluate("localStorage.setItem('done-legacy-flash', '1')")
        restore = "data => restoreSnapshot(course, data)"
        assert page.evaluate(restore, dict(legacy, done=legacy["done"][1:]))
        assert page.evaluate("complete(course)")
        assert page.evaluate("snapshot(course).first_completion") is None
        page.evaluate("localStorage.clear()")
        assert page.evaluate(restore, dict(legacy, first_completion=None))
        assert page.evaluate("snapshot(course).first_completion") is None
        assert page.evaluate(restore, dict(legacy, first_completion=SECOND))
        assert page.evaluate("snapshot(course).first_completion") == SECOND
        assert page.evaluate(restore, legacy)
        assert page.evaluate("snapshot(course).first_completion") == ORIGINAL
