"""Share immutable HTTP responses within one test run of repeated Academy builds."""

from functools import cache

import pytest

from academy import shop


@pytest.fixture(scope="session", autouse=True)
def ShopDownloads():
    """Fetch each pinned URL once in tests. Production builds always require the source."""

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(shop, "Download", cache(shop.Download))
        yield
