"""Verify the pilot release contract offline without importing any bundled code."""

import hashlib
import io
import json
import re
from zipfile import ZipFile

from .build import CORE_COVERS, PART, WEB
from .identity import CheckId, CheckManifest, IsOpen, UniqueFields
from .information import PAGES

MODULES = ("__init__", "api", "payments", "cloud", "recovery")
ENTRY_POINT = b"from academy.cloud import Handler as Handler\n"
RUNTIME = ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip")
PRIVATE = re.compile(
    r"(^|/)(?:\.env|\.git|\.terraform|private|secrets?|credentials?|passwords?|tokens?|id_rsa|id_ed25519)(?:/|\.|$)"
    r"|\.(?:age|key|pem|pfx|p12|db|sqlite3?|tfstate|tfvars)(?:$|\.)", re.I
)


def Decode(data: bytes):
    """Read one unambiguous JSON value."""

    return json.loads(data, object_pairs_hook=UniqueFields)


def CheckPaths(files: dict[str, bytes]) -> None:
    """Permit only the release roots and portable metadata, excluding local credentials and state."""

    known = {"schema.json", "data.json", "RECOVERY.md", "objects/server.json",
             "objects/function.zip", "objects/authorizer.zip", "objects/gateway.json"}
    seen = set()

    for path in files:
        if (path.casefold() in seen or "\\" in path or ":" in path or {"", ".", ".."}.intersection(path.split("/"))
                or PRIVATE.search(path) and path not in {"source/infra/.terraform.lock.hcl",
                                                         "source/infra/bootstrap/.terraform.lock.hcl"}
                or path not in known and not path.startswith(("source/", "objects/public/", "objects/paid/"))):
            raise ValueError("Unexpected release member")

        seen.add(path.casefold())


def CheckFunction(files: dict[str, bytes]) -> None:
    """Require the exact deployment bundle and match its payload against the pinned source."""

    expected = {"index.py": ENTRY_POINT, "server.json": files["objects/server.json"],
                "requirements.txt": files["source/infra/requirements.txt"]}

    for module in MODULES:
        name = f"academy/{module}.py"

        if "source/" + name not in files:
            raise ValueError("Missing function source")

        expected[name] = files["source/" + name]

    authorizer = files.get("source/academy/authorizer.py")

    if not authorizer or not files.get("objects/authorizer.zip"):
        raise ValueError("Missing preview authorizer")

    with ZipFile(io.BytesIO(files["objects/authorizer.zip"])) as preview:
        if (preview.namelist() != ["index.py"] or preview.getinfo("index.py").file_size != len(authorizer)
                or preview.read("index.py") != authorizer):
            raise ValueError("Unexpected preview authorizer")

    with ZipFile(io.BytesIO(files["objects/function.zip"])) as bundle:
        if len(bundle.infolist()) != len(expected) or set(bundle.namelist()) != expected.keys():
            raise ValueError("Unexpected function members")

        for item in bundle.infolist():
            content = expected[item.filename]

            if item.file_size != len(content) or bundle.read(item) != content:
                raise ValueError("Mismatched function source")


def CheckPublic(files: dict[str, bytes]) -> None:
    """Check core learner assets and every referenced browser runtime part."""

    required = set(WEB) | {f"{cover}.svg" for cover in CORE_COVERS} | {"catalog.json", "shop.json", "runtime.json"}

    required.update(("upcoming.json", "katex.min.js", "markdown-it.min.js", "latin.woff2", "cyrillic.woff2"))
    required.update(f"{slug}-{lang}.html" for slug in (*PAGES, "consent") for lang in ("en", "ru"))

    if any(not files.get("objects/public/" + name) for name in required):
        raise ValueError("Missing public assets")

    css = files["objects/public/style.css"]

    if b"/math.woff2" in css and not files.get("objects/public/math.woff2"):
        raise ValueError("Missing formula font")

    digest = hashlib.sha256(css).hexdigest()[:16]

    upcoming = Decode(files["objects/public/upcoming.json"])

    if files.get(f"objects/public/style-{digest}.css") != css or not isinstance(upcoming, list):
        raise ValueError("Incomplete catalog dependencies")

    # Older releases predate the optional Lumen artwork.
    catalog = Decode(files["objects/public/catalog.json"])

    if not isinstance(catalog, list):
        raise ValueError("Invalid catalog")

    if (any(isinstance(card, dict) and card.get("cover") == "lumen" for card in catalog + upcoming)
            and not files.get("objects/public/lumen.svg")):
        raise ValueError("Missing course cover")

    shop = Decode(files["objects/public/shop.json"])

    if not isinstance(shop, dict) or not isinstance(shop.get("items"), list):
        raise ValueError("Invalid shop inventory")

    for item in shop["items"]:
        for image in (item["cover"], *(entry["image"] for entry in item.get("gallery", []))):
            if not re.fullmatch(r"[a-z0-9-]+\.webp", image) or not files.get("objects/public/" + image):
                raise ValueError("Missing shop image")

    runtime = Decode(files["objects/public/runtime.json"])

    if not isinstance(runtime, dict) or set(runtime) != set(RUNTIME):
        raise ValueError("Invalid browser runtime")

    for component, parts in runtime.items():
        if not isinstance(parts, list) or not parts:
            raise ValueError("Incomplete browser runtime")

        for index, name in enumerate(parts):
            if name != f"py-{component}-{index * PART}.bin" or not files.get("objects/public/" + name):
                raise ValueError("Missing browser runtime part")

    for path in files:
        if path.startswith("objects/public/") and not path.startswith("objects/public/materials/"):
            name = path.removeprefix("objects/public/")

            if (not re.fullmatch(r"[\w.-]+\.(?:bin|css|html|ico|js|json|png|svg|txt|webp|woff2)", name)
                    or name.endswith((".json", ".js")) and name not in required):
                raise ValueError("Unexpected public object")


def CourseFiles(files: dict[str, bytes], course: dict) -> set[str]:
    """Derive only the expected student files and check their author inputs."""

    slug = CheckId(course["id"])
    source = f"source/courses/{slug}/"
    expected: set[str] = set()
    seen = set()

    if not files.get(source + "course.json") or not course["steps"]:
        raise ValueError("Missing course source")

    for step in course["steps"]:
        key = CheckId(step["id"])
        kind = step["kind"]

        if key in seen or kind not in ("lesson", "lab", "exam"):
            raise ValueError("Unexpected course step")

        seen.add(key)

        if kind == "lesson" and "text" in step:
            if step.get("samples") is not None and not files.get(f"objects/public/pulse-{slug}-{key}.svg"):
                raise ValueError("Missing course object")

            continue

        if kind != "lesson" and not files.get(source + key + ".json"):
            raise ValueError("Missing step source")

        suffixes = [".json"]

        if step.get("has_chart"):
            suffixes.append(".svg")

        if kind == "lab":
            if not files.get(source + key + ".ipynb"):
                raise ValueError("Missing author notebook")

            suffixes.extend(f"-{lang}.{kind}" for kind in ("ipynb", "html") for lang in ("en", "ru"))

        folder = "public/materials" if IsOpen(course, step) else "paid"
        expected.update(f"objects/{folder}/{slug}/{key}{suffix}" for suffix in suffixes)

    return expected


def CheckGateway(files: dict[str, bytes], courses: list[dict], expected: set[str]) -> None:
    """Reconstruct the isolated gateway from allowed operations and verified learner files."""

    gateway = files.get("objects/gateway.json")

    routes = {"/api/result": ["post"], "/success": ["get", "post"], "/fail": ["get", "post"]}

    for course in courses:
        slug = course["id"]
        actions = ["status", "exam"]

        if course["access"] != "free":
            if (slug, course["access"], course["price"]) != ("zero", "demo", "10.00"):
                raise ValueError("Unexpected checkout")

            actions.extend(["order", "recover", "rotate", "load", "save", "mail", "verify", "unlink"])

            for path in expected:
                if path.startswith(f"objects/paid/{slug}/"):
                    routes[f"/api/{slug}/files/{path.split('/')[-1]}"] = ["get"]

        for action in actions:
            routes[f"/api/{slug}/{action}"] = ["post"]

    if not gateway or Decode(gateway) != routes:
        raise ValueError("Missing or unexpected gateway routes")


def CheckCatalog(config: dict, catalog: list[dict]) -> None:
    """Keep legacy catalogs readable and require private digests for every versioned course."""

    CheckManifest(config, baseline=False)

    if config["courses"] != catalog:
        raise ValueError("Mismatched public and private catalogs")


def CheckRelease(files: dict[str, bytes]) -> None:
    """Check the actual server, course objects, deployed modules and recovery resources."""

    CheckPaths(files)

    if not all(files.get(name) for name in ("source/infra/main.tf", "source/infra/bootstrap/main.tf",
                                             "source/docs/operations.md", "objects/server.json",
                                             "objects/function.zip", "source/infra/requirements.txt")):
        raise ValueError("Missing recovery inputs")

    for name in ("preview", "traffic", "gateway-binding", "versions"):
        if not files.get(f"source/infra/{name}.tf"):
            raise ValueError("Missing pilot infrastructure")

    restricted = {name.split("/")[-1].casefold() for name in files if name.startswith("objects/paid/")}

    for name in files:
        if name.startswith("objects/public/") and name.split("/")[-1].casefold() in restricted:
            raise ValueError("Restricted object name in the public build")

    CheckPublic(files)
    config = Decode(files["objects/server.json"])
    CheckCatalog(config, Decode(files["objects/public/catalog.json"]))
    courses = config["courses"]

    expected: set[str] = set()

    for course in courses:
        exams = {step["id"] for step in course["steps"] if step["kind"] == "exam"}
        keys = config["exams"][course["id"]]

        if not isinstance(keys, dict) or set(keys) != exams:
            raise ValueError("Missing or unexpected exam keys")

        expected.update(CourseFiles(files, course))

    actual = {name for name in files if name.startswith(("objects/paid/", "objects/public/materials/"))}

    if actual != expected or any(not files[name] for name in expected):
        raise ValueError("Missing course object or unexpected learner material")

    CheckGateway(files, courses, expected)
    CheckFunction(files)
