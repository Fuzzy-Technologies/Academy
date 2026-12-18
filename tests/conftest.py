"""Share immutable HTTP responses within one test run of repeated Academy builds."""

import shutil
from functools import cache

import pytest

from academy import shop
from academy.build import ROOT, Build, Read, Write


@pytest.fixture(scope="session", autouse=True)
def ShopDownloads():
    """Fetch each pinned URL once in tests. Production builds always require the source."""

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(shop, "Download", cache(shop.Download))
        yield


def NavigationSource(tmp_path_factory, access):
    """Provide a separate course for isolated journeys that intentionally skip prerequisites."""

    source = tmp_path_factory.mktemp(access) / "courses"
    folder = shutil.copytree(ROOT / "courses" / "zero", source / "zero")
    path = folder / "course.json"
    Write(path, dict(Read(path), navigation="free", access=access))

    return source


@pytest.fixture(scope="session", name="free_source")
def FreeSource(tmp_path_factory):
    """Allow explicit jumps without granting access to protected steps."""

    return NavigationSource(tmp_path_factory, "demo")


@pytest.fixture(scope="session", name="free_navigation")
def FreeNavigation(free_source):
    """Build the deliberately non-linear demo separately from the sequential course."""

    dist = free_source.parent / "dist"
    Build(free_source, dist)

    return dist


@pytest.fixture(scope="session", name="paid_navigation")
def PaidNavigation(tmp_path_factory):
    """Exercise optional email and server copies on a synthetic non-demo course."""

    source = NavigationSource(tmp_path_factory, "paid")
    dist = source.parent / "dist"
    Build(source, dist)

    return dist
