"""Use only synthetic in-memory inputs for the portable pilot contract."""

import hashlib
import io
from zipfile import ZipFile

from academy.backup import Encode
from academy.build import COVERS, WEB
from academy.information import PAGES


def SyntheticZip(files):
    """Represent the existing backup format without exporting a checkout or user data."""

    stream = io.BytesIO()

    with ZipFile(stream, "w") as members:
        for name, value in files.items():
            members.writestr(name, value)

    return stream.getvalue()


def SyntheticRelease():
    """Provide one tiny learning object and a non-executable function placeholder."""

    courses = [dict(id="zero", access="demo", price="10.00", steps=[dict(id="beacon", kind="lab", has_chart=True)])]
    config = Encode(dict(courses=courses, exams={"zero": {}}, open_exams={}))
    scripts = {f"academy/{name}.py": b"# synthetic" for name in ("__init__", "api", "cloud", "payments", "recovery")}
    bundle = dict(scripts, **{"index.py": b"from academy.cloud import Handler as Handler\n",
                              "server.json": config, "requirements.txt": b"# empty"})
    objects = {
        "objects/function.zip": SyntheticZip(bundle),
        "objects/authorizer.zip": SyntheticZip({"index.py": b"# local preview"}),
        "source/academy/authorizer.py": b"# local preview",
        "objects/server.json": config,
        "objects/public/catalog.json": Encode(courses),
        "objects/public/upcoming.json": b"[]",
        "objects/public/shop.json": Encode({"items": [dict(cover="sample.webp")]}),
        "source/infra/requirements.txt": bundle["requirements.txt"],
        "source/infra/main.tf": b"# offline gateway.json",
        "source/infra/bootstrap/main.tf": b"# offline",
        "source/docs/operations.md": b"# Offline fixture",
        "source/courses/zero/course.json": Encode(courses[0]),
        "source/courses/zero/beacon.ipynb": b'{"cells":[]}',
        "source/courses/zero/beacon.json": b"{}",
    }

    for name in ("preview", "traffic", "gateway-binding", "versions"):
        objects[f"source/infra/{name}.tf"] = b"# synthetic"

    for name in scripts:
        objects["source/" + name] = scripts[name]

    for name in (*WEB, *(f"{cover}.svg" for cover in COVERS)):
        objects["objects/public/" + name] = b"synthetic"

    for name in ("katex.min.js", "markdown-it.min.js", "sample.webp", "latin.woff2", "cyrillic.woff2"):
        objects["objects/public/" + name] = b"synthetic"

    for slug in (*PAGES, "consent"):
        for locale in ("en", "ru"):
            objects[f"objects/public/{slug}-{locale}.html"] = b"synthetic"

    digest = hashlib.sha256(b"synthetic").hexdigest()[:16]
    objects[f"objects/public/style-{digest}.css"] = b"synthetic"
    runtime = {}

    for component in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"):
        part = f"py-{component}-0.bin"
        objects["objects/public/" + part] = b"synthetic"
        runtime[component] = [part]

    objects["objects/public/runtime.json"] = Encode(runtime)
    routes = {"/api/result": ["post"], "/success": ["get", "post"], "/fail": ["get", "post"]}

    for action in ("status", "exam", "order", "recover", "rotate", "load", "save", "mail", "verify", "unlink"):
        routes[f"/api/zero/{action}"] = ["post"]

    for suffix in (".json", ".svg", "-en.html", "-ru.html", "-en.ipynb", "-ru.ipynb"):
        objects["objects/paid/zero/beacon" + suffix] = b"synthetic " + suffix.encode()
        routes["/api/zero/files/beacon" + suffix] = ["get"]

    objects["objects/gateway.json"] = Encode(routes)

    return objects
