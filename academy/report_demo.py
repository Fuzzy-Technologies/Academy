"""Render one authorized synthetic aggregate as a self-contained, localized page."""

import argparse
from pathlib import Path

from .reporting import Attempt, OrderState, Reports, View

STYLE = """
*{box-sizing:border-box}
:root{color-scheme:light dark;--bg:#f4f8fc;--ink:#112f46;--sub:#415f75;--rule:#bfd5e1;
      --accent:#006779;--brand:#a50067;--surface:#fff}
@media(prefers-color-scheme:dark){
  :root{--bg:#090f16;--ink:#deefff;--sub:#a5bdd1;--rule:#294255;
        --accent:#45eaff;--brand:#ff75d4;--surface:#101e2b}
}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:860px;margin:auto;padding:clamp(18px,5vw,56px) 5vw}
header,section,footer{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header,footer{font:600 13px/1.6 "Fira Code",Consolas,monospace}
header{color:var(--brand);padding-bottom:18px;border-bottom:1px solid var(--rule)}
header span{color:var(--accent);border:1px solid currentColor;padding:2px 9px;border-radius:4px}
h1{font-size:clamp(26px,4vw,40px);line-height:1.15;letter-spacing:-.03em;margin:28px 0 8px}
p,footer{color:var(--sub);margin:0}
section{padding:22px 0;align-items:stretch}
dl{flex:1 1 200px;display:flex;flex-direction:column;margin:0;padding:16px 20px;
   background:var(--surface);border:1px solid var(--rule);border-radius:8px}
dt{font-weight:550;margin-bottom:12px}
dd{margin:auto 0 0;color:var(--accent);font:700 32px/1.3 "Fira Code",Consolas,monospace}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
caption,th{text-align:left}
caption{color:var(--accent);font-size:18px;font-weight:650;margin-bottom:6px}
th,td{font-weight:500;border-bottom:1px solid var(--rule);padding:12px 0}
td{text-align:right;white-space:nowrap;padding-left:10px}
progress{display:block;width:100%;height:8px;accent-color:var(--accent);margin-top:5px}
footer{margin-top:22px}
@media(max-width:440px){body{font-size:15px}tr{display:grid}th{border:0;padding-bottom:0}
td{padding:4px 0 12px;text-align:left}}
"""


def Render(reports: Reports, viewer: int | None, view: View, lang: str, rows, ledger=None) -> str:
    """Project exactly one permitted view before producing HTML from fixed labels and counts."""

    if lang not in ("en", "ru"):
        raise ValueError("Unsupported report language")

    def Local(en: str, ru: str) -> str:
        """Select one language for the entire report."""

        return ru if lang == "ru" else en

    def Ratio(part: int, total: int) -> str:
        """Give explicit denominators and omit percentages for empty groups."""

        if not total:
            return Local("No data", "Нет данных")

        percent = f"{100 * part / total:.1f}"

        if lang == "ru":
            percent = percent.replace(".", ",")

        return (f'{part} / {total} · {percent}%'
                f'<progress aria-hidden="true" value="{part}" max="{total}"></progress>')

    if view is View.DELIVERY:
        summary = reports.Delivery(viewer, rows, ledger)
        title = Local("Payments and access", "Платежи и доступ")
        note = Local("Orders match the independent ledger. Each order is counted once.",
                     "Заказы сверены с независимым журналом. Каждый заказ учтён один раз.")
        cards = [(Local("Access granted", "Доступ выдан"), summary["delivered"]),
                 (Local("Paid, awaiting access", "Оплачено, доступ ещё не выдан"), summary["awaiting_delivery"])]
        caption = Local("Order status", "Статусы заказов")
        states = summary["states"]
        details = [(label, Ratio(states[key], summary["invoices"])) for key, label in (
            ("paid", Local("Paid", "Оплачены")), ("pending", Local("Pending", "Ожидают подтверждения")),
            ("failed", Local("Failed", "Не прошли")), ("revoked", Local("Revoked", "Отозваны")))]

    elif view is View.LEARNING:
        summary = reports.Learning(viewer, rows)
        title = Local("Exercise results", "Результаты задания")
        note = Local("One exercise in one edition. A learner may submit several attempts.",
                     "Одно задание в одной версии курса. У ученика может быть несколько попыток.")
        cards = [(Local("Learners", "Учеников"), summary["learners"]),
                 (Local("Attempts", "Попыток"), summary["attempts"])]
        caption = Local("Success rates", "Доля успешных результатов")
        details = [(Local("Learners who passed", "Сдали хотя бы раз"),
                    Ratio(summary["successful_learners"], summary["learners"])),
                   (Local("Passing attempts", "Успешные попытки"), Ratio(summary["passes"], summary["attempts"]))]

    elif view is View.SERVICE:
        totals = reports.Service(viewer, rows)
        title = Local("Reported problems", "Сообщения о проблемах")
        note = Local("Counts cover accepted reports in one reporting window. Repeats are excluded.",
                     "Учтены принятые сообщения за один период. Повторы исключены.")
        total = sum(totals.values())
        cards = [(Local("Reports", "Сообщений"), total),
                 (Local("Categories with reports", "Категорий с обращениями"), sum(bool(n) for n in totals.values()))]
        caption = Local("Share of reports", "Доля сообщений по теме")
        details = [(label, Ratio(totals[key], total)) for key, label in (
            ("access", Local("Access", "Доступ")), ("lesson", Local("Lesson", "Урок")),
            ("lab", Local("Lab", "Практикум")), ("exam", Local("Exam", "Экзамен")))]

    else:
        raise ValueError("Unknown report")

    heading = "".join(f"<dl><dt>{label}</dt><dd>{value}</dd></dl>" for label, value in cards)
    table = "".join(f'<tr><th scope="row">{label}</th><td>{value}</td></tr>' for label, value in details)

    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title} · Academy</title><style>{STYLE}</style></head>
<body><main><header>Fuzzy Technologies Academy<span>{Local('Synthetic data', 'Тестовые данные')}</span></header>
<h1>{title}</h1><p>{note}</p><section>{heading}</section>
<table><caption>{caption}</caption><tbody>{table}</tbody></table>
<footer>{Local('Offline demo · One sample group', 'Локальная демонстрация · Одна тестовая группа')}</footer>
</main></body></html>"""


def Sample(view: View, lang: str) -> str:
    """Rehearse three distinct synthetic assignments without reading application data."""

    reports = Reports({1: frozenset({View.DELIVERY}), 2: frozenset({View.LEARNING}), 3: frozenset({View.SERVICE})})

    if view is View.DELIVERY:
        rows = [OrderState(101, "paid", True), OrderState(102, "paid", False),
                OrderState(103, "pending", False), OrderState(104, "revoked", False)]
        ledger = [OrderState(104, "revoked", False), OrderState(101, "paid", True),
                  OrderState(103, "pending", False), OrderState(102, "paid", False)]

        return Render(reports, 1, view, lang, rows, ledger)

    if view is View.LEARNING:
        attempts = [Attempt(110, 91, False), Attempt(111, 91, True), Attempt(112, 92, True), Attempt(113, 93, False)]

        return Render(reports, 2, view, lang, attempts)

    return Render(reports, 3, view, lang, ["lab", "access", "lesson", "lab"])


def Main():
    """Write only a fixed synthetic example under the private local directory."""

    parser = argparse.ArgumentParser()
    parser.add_argument("view", choices=[view.value for view in View])
    parser.add_argument("--lang", choices=("en", "ru"), default="en")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parents[1] / ".local" / "report-samples"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{args.view}-{args.lang}.html"
    target.write_text(Sample(View(args.view), args.lang), encoding="utf-8")
    print(target)


if __name__ == "__main__":
    Main()
