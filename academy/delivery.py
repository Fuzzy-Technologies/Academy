"""Verify the synthetic Course 0 release at a checkout-disabled test gateway."""

import json
import os
import re
from collections.abc import Iterator
from contextlib import closing, contextmanager
from email.message import Message
from http.client import HTTPConnection, HTTPResponse, HTTPSConnection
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


class PreviewConnection(HTTPSConnection):
    """Attach the preview pass only to a separately pinned TLS gateway."""

    def __init__(self, origin: str, gateway_host: str, preview_pass: str):
        """Validate both independently supplied destinations before opening a socket."""

        if (not re.fullmatch(rf"{LABEL}(?:\.{LABEL})?\.apigw\.yandexcloud\.net", gateway_host)
                or origin != "https://" + gateway_host or not re.fullmatch(r"[a-f0-9]{64}", preview_pass)):
            raise Mismatch("Expected a pinned isolated HTTPS test gateway and preview pass")

        super().__init__(gateway_host, timeout=15)
        self.set_debuglevel(0)
        self._gateway_host = gateway_host
        self._preview_pass = preview_pass

    def Headers(self, method: str, url: str) -> dict[str, str]:
        """Return the preview header only for the pinned delivery check."""

        if self.host != self._gateway_host or self.port != 443 or not (
            (method == "GET" and url.startswith("/") and not url.startswith("//"))
            or (method == "POST" and url == "/api/zero/status")
        ):
            raise Mismatch("Unexpected preview request")

        return {"X-Academy-Preview": self._preview_pass}


def CheckCookies(connection: HTTPConnection, headers: Message) -> None:
    """Permit only the observed gateway cookie on pinned anonymous checks. Never replay it."""

    cookies = headers.get_all("Set-Cookie", [])

    if "Set-Cookie2" in headers:
        raise Mismatch("Unexpected cookie header")

    if not cookies:
        return

    if not isinstance(connection, PreviewConnection) or len(cookies) != 1:
        raise Mismatch("Unexpected cookie header")

    pattern = (
        r"_yasc=[!#-+\--:<-\[\]-~]{1,2048};[ \t]*(?i:domain)=\.?" + re.escape(connection.host)
        + r";[ \t]*(?i:path)=/;[ \t]*(?i:expires)=[A-Za-z]{3}, [0-9]{1,2}[ -][A-Za-z]{3}[ -][0-9]{4}"
        r" [0-9]{2}:[0-9]{2}:[0-9]{2} GMT;[ \t]*(?i:samesite=none);[ \t]*(?i:secure)"
    )

    if not re.fullmatch(pattern, cookies[0]):
        raise Mismatch("Unexpected cookie header")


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

    internal = {"server.json", "function.zip", "authorizer.zip", "gateway.json"}

    if any(p.name in RESTRICTED or p.name in internal for p in files.values()):
        raise Mismatch("Restricted file in public build")

    files["/"] = files["/index.html"]

    return files


@contextmanager
def CheckedResponse(connection: HTTPConnection) -> Iterator[HTTPResponse]:
    """Discard a socket with an unread body without draining untrusted data."""

    with connection.getresponse() as reply:
        try:
            yield reply
        finally:
            if not reply.isclosed():
                connection.close()


def CheckFile(connection: HTTPConnection, route: str, file: Path, *, private: bool = False,
              denied: bool = False, cookie: str = "") -> None:
    """Compare bounded responses directly. Redirects and login pages never prove delivery."""

    headers = connection.Headers("GET", route) if isinstance(connection, PreviewConnection) else {}

    if cookie:
        if isinstance(connection, PreviewConnection):
            raise Mismatch("Preview checks require an anonymous learner")

        headers["Cookie"] = cookie

    connection.request("GET", route, headers=headers)

    with CheckedResponse(connection) as reply:
        if isinstance(connection, PreviewConnection):
            CheckCookies(connection, reply.headers)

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
    """Read the status without a learner session and verify the full anonymous delivery matrix."""

    files = Inventory(dist)
    headers = connection.Headers("POST", "/api/zero/status") if isinstance(connection, PreviewConnection) else {}
    connection.request("POST", "/api/zero/status", body=b"{}",
                       headers={**headers, "Origin": origin, "Content-Type": "application/json"})

    with CheckedResponse(connection) as reply:
        CheckCookies(connection, reply.headers)
        data = reply.read(257)

        if (reply.status != 200 or reply.headers.get_content_type() != "application/json" or len(data) > 256
                or json.loads(data) != {"status": "disabled"}):
            raise Mismatch("Checkout disabled state required")

    for route, file in sorted(files.items()):
        CheckFile(connection, route, file)

    return len(files), Restricted(connection, dist)


def Stage(origin: str, *, gateway_host: str = "", preview_pass: str = "") -> tuple[int, int]:
    """Use only the dedicated gateway hostname with certificate verification and no redirects."""

    with closing(PreviewConnection(origin, gateway_host, preview_pass)) as connection:
        return Verify(connection, origin, DIST)


if __name__ == "__main__":
    try:
        routes, denied_files = Stage(os.getenv("ACADEMY_TEST_ORIGIN", ""),
                                     gateway_host=os.getenv("ACADEMY_TEST_GATEWAY_HOST", ""),
                                     preview_pass=os.getenv("ACADEMY_PREVIEW_PASS", ""))

    except Mismatch as error:
        raise SystemExit(str(error)) from None

    except Exception:
        raise SystemExit("Delivery verification incomplete") from None

    print(f"Checkout disabled. Public routes matched: {routes}. Restricted files denied: {denied_files}.")
