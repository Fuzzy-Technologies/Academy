"""Verify the synthetic Course 0 release at a checkout-disabled test gateway."""

import json
import os
import re
from contextlib import closing
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from urllib.parse import quote

from .api import TYPES
from .build import DIST

LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
RESTRICTED = {"watch.json"} | {
    lab + suffix for lab in ("beacon", "drift")
    for suffix in (".json", ".svg", "-en.html", "-ru.html", "-en.ipynb", "-ru.ipynb")
}


class Mismatch(Exception):
    """Report a failed check without printing a request, response or local file name."""


def Inventory(dist: Path) -> dict[str, Path]:
    """Use the accepted server build, never a self-contained static practice export."""

    public = dist / "public"
    files = {"/" + quote(p.relative_to(public).as_posix()): p for p in public.rglob("*") if p.is_file()}
    required = {"/index.html", "/app.js", "/catalog.json", "/shop.json", "/runtime.json"}

    if not required <= files.keys() or "/preview.js" in files or any(p.startswith("/practice/") for p in files):
        raise Mismatch("Incomplete or static demo build")

    catalog = json.loads(files["/catalog.json"].read_bytes())
    pilot = [course for course in catalog if course["id"] == "zero"]

    if (catalog != json.loads((dist / "server.json").read_bytes())["courses"]
            or len(pilot) != 1 or pilot[0]["access"] != "demo" or pilot[0]["price"] != "10.00"):
        raise Mismatch("Unexpected Course 0 release")

    private = dist / "paid" / "zero"

    if {p.name for p in private.iterdir() if p.is_file()} != RESTRICTED:
        raise Mismatch("Incomplete or changed Course 0 inventory")

    if any(p.name in RESTRICTED or p.name in {"server.json", "function.zip", "gateway.json"} for p in files.values()):
        raise Mismatch("Restricted file in public build")

    files["/"] = files["/index.html"]

    return files


def CheckFile(connection: HTTPConnection, route: str, file: Path, *, private: bool = False,
              denied: bool = False, cookie: str = "") -> None:
    """Compare bounded responses directly. Redirects and login pages never prove delivery."""

    connection.request("GET", route, headers={"Cookie": cookie} if cookie else {})

    with connection.getresponse() as reply:
        directives = {part.strip().lower() for part in reply.headers.get("Cache-Control", "").split(",")}

        if private and "no-store" not in directives:
            raise Mismatch("Cacheable restricted response")

        if denied:
            if reply.status != 403 or reply.headers.get_content_type() != "application/json" or reply.read(3) != b"{}":
                raise Mismatch("Expected a restricted response")

            return

        if reply.status != 200 or reply.headers.get_content_type() != TYPES[file.suffix[1:]]:
            raise Mismatch("Unexpected file status or type")

        content = file.read_bytes()

        if not content or reply.read(len(content) + 1) != content:
            raise Mismatch("Different file content")


def Restricted(connection: HTTPConnection, dist: Path, *, cookie: str = "", granted: bool = False) -> int:
    """Exercise all localized notebooks, lesson data, previews, charts and the final exam."""

    for name in sorted(RESTRICTED):
        CheckFile(connection, "/api/zero/files/" + name, dist / "paid" / "zero" / name,
                  private=True, denied=not granted, cookie=cookie)

    return len(RESTRICTED)


def Verify(connection: HTTPConnection, origin: str, dist: Path) -> tuple[int, int]:
    """Read the status without credentials and verify the full public and anonymous delivery matrix."""

    files = Inventory(dist)
    connection.request("POST", "/api/zero/status", body=b"{}",
                       headers={"Origin": origin, "Content-Type": "application/json"})

    with connection.getresponse() as reply:
        data = reply.read(257)

        if (reply.status != 200 or reply.headers.get_content_type() != "application/json" or len(data) > 256
                or reply.getheader("Set-Cookie") is not None or json.loads(data) != {"status": "disabled"}):
            raise Mismatch("Checkout disabled state required")

    for route, file in sorted(files.items()):
        CheckFile(connection, route, file)

    return len(files), Restricted(connection, dist)


def Stage(origin: str) -> tuple[int, int]:
    """Use only the dedicated gateway hostname with certificate verification and no redirects."""

    if not re.fullmatch(rf"https://{LABEL}(?:\.{LABEL})?\.apigw\.yandexcloud\.net", origin):
        raise Mismatch("Expected an isolated HTTPS test gateway")

    with closing(HTTPSConnection(origin.removeprefix("https://"), timeout=15)) as connection:
        return Verify(connection, origin, DIST)


if __name__ == "__main__":
    try:
        routes, denied_files = Stage(os.environ.get("ACADEMY_TEST_ORIGIN", ""))

    except Mismatch as error:
        raise SystemExit(str(error)) from None

    except Exception:
        raise SystemExit("Delivery verification incomplete") from None

    print(f"Checkout disabled. Public routes matched: {routes}. Restricted files denied: {denied_files}.")
