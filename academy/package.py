"""Package the separate private functions and enumerate the test gateway's API operations."""

import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .build import DIST, ROOT, CheckId, Read, Write


def StageRoutes(courses: list[dict], paid: Path) -> dict[str, list[str]]:
    """Expose only the built learner files, supported actions and provider endpoints."""

    routes = {"/api/result": ["post"], "/success": ["get", "post"], "/fail": ["get", "post"]}

    for course in courses:
        slug = CheckId(course["id"])
        actions = ["status", "exam"]

        if course["access"] != "free":
            if (slug, course["access"], course["price"]) != ("zero", "demo", "10.00"):
                raise ValueError("Only Course 0 supports test checkout")

            actions.extend(["order", "recover", "rotate", "load", "save", "mail", "verify", "unlink"])

            for file in sorted((paid / slug).iterdir()):
                if not file.is_file() or not re.fullmatch(r"[a-z0-9-]+\.(?:json|svg|html|ipynb)", file.name):
                    raise ValueError("Unexpected restricted artifact")

                routes[f"/api/{slug}/files/{file.name}"] = ["get"]

        for action in actions:
            routes[f"/api/{slug}/{action}"] = ["post"]

    return routes


def Package():
    """Keep author notebooks, local databases, front-end files and secrets out."""

    routes = StageRoutes(Read(DIST / "server.json")["courses"], DIST / "paid")
    Write(DIST / "gateway.json", routes)

    with ZipFile(DIST / "authorizer.zip", "w", compression=ZIP_DEFLATED) as bundle:
        bundle.write(ROOT / "academy" / "authorizer.py", "index.py")

    with ZipFile(DIST / "function.zip", "w", compression=ZIP_DEFLATED) as bundle:
        for module in ("__init__", "api", "payments", "cloud", "recovery"):
            bundle.write(ROOT / "academy" / f"{module}.py", f"academy/{module}.py")

        bundle.writestr("index.py", "from academy.cloud import Handler as Handler\n")
        bundle.write(DIST / "server.json", "server.json")
        bundle.write(ROOT / "infra/requirements.txt", "requirements.txt")


if __name__ == "__main__":
    Package()
