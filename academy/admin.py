"""Generate a read-only offline pilot dashboard outside all web and deployment paths."""

import argparse
import html
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

from .build import DIST, ROOT, Read
from .store import LOCAL, LocalTx


def Summary(tx, config):
    """Select only anonymous counts. Exclude order records, learner files and identities."""

    totals = Counter((order["course"], order["status"]) for order in tx.Orders())
    rows = []

    for course in config["courses"]:
        slug = course["id"]
        exams = []

        for step in course["steps"]:
            if step["kind"] != "exam":

                continue

            key = f"stats:{slug}:{step['id']}"
            stats = tx.Get(key) or dict(attempts=0, passes=0, misses={})
            exams.append(dict(title=step["title"], **stats))

        rows.append(dict(title=course["title"], exams=exams,
                         orders={s: totals[slug, s] for s in ("paid", "pending", "failed", "revoked")}))

    return rows


def Dashboard(rows, lang="en"):
    """Build a self-contained bilingual HTML summary, without networking or scripts."""

    def Local(en, ru):
        """Use a single language throughout each snapshot."""

        return ru if lang == "ru" else en

    def Title(item):
        """Escape localized titles before use in HTML."""

        return html.escape(item["title"][lang])

    cards = []
    labels = Local(("Confirmed", "Pending", "Failed", "Revoked"), ("Подтверждены", "В ожидании", "Ошибки", "Отозваны"))

    for row in rows:
        counts = "".join(f"<div>{label}<b>{count}</b></div>"
                         for label, count in zip(labels, row["orders"].values(), strict=True))
        sections = []

        for exam in row["exams"]:
            total, passes = exam["attempts"], exam["passes"]
            rate = f"{100 * passes / total:.1f}%" if total else "—"
            missed = sorted(exam["misses"].items(), key=lambda pair: -pair[1])
            lines = "".join(f"<li>{html.escape(name)} · {count}</li>" for name, count in missed)
            label = Local("Errors by question", "Ошибки по вопросам")
            listing = f"<details open><summary>{label}</summary><ul>{lines}</ul></details>" if lines else ""
            sections.append(f"<h3>{Title(exam)}</h3><p>{Local('Passed', 'Успешные попытки')} · "
                            f"{passes} / {total} · {rate}</p><progress value='{passes}' max='{total or 1}'></progress>"
                            f"{listing}")

        cards.append(f"<article><h2>{Title(row)}</h2><h3>{Local('Test orders', 'Тестовые заказы')}</h3>"
                     f"<section>{counts}</section>{''.join(sections)}</article>")

    heading = Local("Learning analytics", "Статистика обучения")
    note = Local("API attempts, including retries. These are not unique learners.",
                 "Учитываются попытки через API, включая пересдачи. Один ученик может сдать экзамен несколько раз.")

    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{heading} · Academy</title>
<style>body{{margin:3rem auto;max-width:880px;padding:0 1.2rem;background:#070a12;color:#d4eef5;font:16px/1.6 monospace}}
h1,summary{{color:#ff79db}}h2{{color:#55e7ff}}article{{border-top:1px solid #2a6175;margin-top:2rem}}
section{{display:flex;gap:1rem;flex-wrap:wrap}}section div{{background:#101a29;padding:.85rem 1rem}}
b{{display:block;font-size:1.75rem;color:#64ffbc}}progress{{width:100%;accent-color:#5dff8d}}
summary{{cursor:pointer;margin-top:1rem}}</style><body>Fuzzy Technologies Academy
<h1>{heading}</h1><p>{note}</p>{''.join(cards)}</body></html>"""


def Main():
    """Write the local administrator view under the ignored private directory."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=LOCAL)
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    args = parser.parse_args()

    if not args.db.is_file():
        raise ValueError("Missing pilot database")

    config = Read(DIST / "server.json")

    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = Summary(LocalTx(db), config)

    target = ROOT / ".local" / f"dashboard-{args.lang}.html"
    target.parent.mkdir(exist_ok=True, mode=0o700)

    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete_on_close=False) as report:
        report.write(Dashboard(rows, args.lang))
        report.close()
        Path(report.name).replace(target)

    print(target)


if __name__ == "__main__":
    Main()
