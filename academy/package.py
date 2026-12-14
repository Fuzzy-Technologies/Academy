"""Bundle only API code and trusted configuration into the private function zip."""

from zipfile import ZIP_DEFLATED, ZipFile

from .build import DIST, ROOT


def Package():
    """Keep author notebooks, local databases, front-end files and secrets out."""

    with ZipFile(DIST / "function.zip", "w", compression=ZIP_DEFLATED) as bundle:
        for module in ("__init__", "api", "payments", "cloud", "recovery"):
            bundle.write(ROOT / "academy" / f"{module}.py", f"academy/{module}.py")

        bundle.writestr("index.py", "from academy.cloud import Handler as Handler\n")
        bundle.write(DIST / "server.json", "server.json")
        bundle.write(ROOT / "infra/requirements.txt", "requirements.txt")


if __name__ == "__main__":
    Package()
