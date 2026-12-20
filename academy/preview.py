"""Assemble the open catalog or the isolated synthetic test site without deploying."""

import argparse
import shutil
import tempfile
from pathlib import Path

from .build import DIST, ROOT, Build, Read, Write
from .information import Information


def Static(demo=False, dist=DIST, source=ROOT / "courses", provider_path=None):
    """Build fresh from public sources only, excluding every paid product and service."""

    destination = dist / ("demo" if demo else "pages")
    dist.mkdir(exist_ok=True)

    with tempfile.TemporaryDirectory(dir=dist) as temp:
        stage = Path(temp) / "stage"
        Build(source=source, dist=stage)
        site = stage / "public"
        items = Read(site / "catalog.json")

        if any(c["access"] == "paid" for c in items):
            raise ValueError("Paid input in static build")

        if any(c["access"] == "demo" and "open_modules" in c for c in items):
            raise ValueError("Modular demos require the grading service")

        if any(c["access"] == "free" and any(s["kind"] == "exam" for s in c["steps"]) for c in items):
            raise ValueError("Free exams require the grading service")

        courses = [c for c in items if c["access"] == "free"]

        if demo:
            zero, = [c for c in items if c["access"] == "demo"]

            if (zero["id"], zero["price"]) != ("zero", "10.00"):
                raise ValueError("Only the synthetic pilot is allowed")

            shutil.copyfile(ROOT / "web/preview.js", site / "preview.js")
            courses.append(zero)
            practice = site / "practice"
            practice.mkdir()

            for file in ("beacon", "drift"):
                for suffix in (".json", ".svg", "-en.ipynb", "-ru.ipynb"):
                    shutil.copyfile(stage / "paid/zero" / (file + suffix), practice / (file + suffix))

            watch = Read(stage / "paid/zero/watch.json")
            Write(practice / "watch.json", watch)
            keys = Read(stage / "server.json")["exams"]["zero"]["watch"]
            choices = [item["id"] for item in watch["questions"] if item["kind"] == "choice"]
            Write(practice / "check.json", dict(threshold=watch["threshold"], examples=keys, choices=choices))

        else:
            for course in items:
                if course["access"] == "demo":
                    for step in course["steps"]:
                        (site / f"pulse-{course['id']}-{step['id']}.svg").unlink(missing_ok=True)

        if not any(course["cover"] == "lumen" for course in courses):
            (site / "lumen.svg").unlink(missing_ok=True)

        Write(site / "catalog.json", courses)
        shutil.copyfile(ROOT / "web/Fuzzy-Technologies-Academy.png", site / "Fuzzy-Technologies-Academy.png")
        Information(site, static=True, provider_path=provider_path)
        index = site / "index.html"
        html = index.read_text(encoding="utf-8").replace('lang="en" data-theme', 'lang="en" data-static data-theme')
        html = html.replace('form-action https://auth.robokassa.ru', "form-action 'none'")

        if demo:
            html = html.replace('<script defer src="/app.js">', '<script defer src="/preview.js"></script>\n  <script defer src="/app.js">')
        if "data-static" not in html or "auth.robokassa" in html or (demo and "/preview.js" not in html):
            raise ValueError("Incomplete static isolation")

        index.write_text(html, encoding="utf-8")
        (site / ".nojekyll").touch()

        if destination.exists():
            shutil.rmtree(destination)

        site.rename(destination)

    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--provider", type=Path)
    args = parser.parse_args()
    Static(args.demo, provider_path=args.provider)
