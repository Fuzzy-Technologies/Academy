"""Render the synthetic Course 0 PDF and its verification page in the course language."""

import base64
import re
from html import escape
from pathlib import Path

from playwright.sync_api import sync_playwright

TEMPLATE = 1
DEMO_TEMPLATE = 2
PRINT_DATE = re.compile(rb"/(CreationDate|ModDate) \(D:([0-9]{14})")
WEB = Path(__file__).resolve().parents[1] / "web"
COMMON = """
*{box-sizing:border-box}
body,h1,h2,p,dl,dd{margin:0}
body{font-family:Arial,sans-serif;line-height:1.35;color:#112b40;background:white}
header,.brand{display:flex;align-items:center;gap:12px}
header{justify-content:space-between;flex-wrap:wrap}
.brand{font:700 16px/1.2 Consolas,monospace}
.brand img{width:44px;background:#08101d;border-radius:8px;padding:4px}
.sample{font:700 14px Consolas,monospace;letter-spacing:1px;
        padding:7px 12px;border:1px solid currentColor;color:#ff7ae4;border-radius:4px}
span[lang=ru]{display:block}
dl{display:grid;grid-template-columns:repeat(4,1fr);gap:20px}
dt{font-size:14px;line-height:1.45;color:#486276}
dd{margin-top:8px;font:700 19px Consolas,monospace}
footer{font-size:14px;line-height:1.5;color:#486276}
"""
PAPER = """
@page{size:A4 landscape;margin:0}
body{width:296mm;height:209mm;padding:9mm;print-color-adjust:exact;-webkit-print-color-adjust:exact}
main{height:100%;display:flex;flex-direction:column;justify-content:space-between}
.hero{background:#08101d;color:white;padding:8mm 10mm;position:relative;isolation:isolate;height:108mm}
.coast{position:absolute;width:52%;right:0;bottom:2mm;z-index:-1}
.course{width:58%;height:78mm;display:flex;flex-direction:column;justify-content:center;gap:4mm}
.holder{font-size:20px;line-height:1.25;color:#d4e6f4;overflow-wrap:anywhere;white-space:pre-wrap}
.course p{font:700 16px/1.45 Consolas,monospace;letter-spacing:1px;color:#55e7ff}
h1{font-size:46px;line-height:1.12;letter-spacing:-.7px;overflow-wrap:anywhere}
dl,section,footer{margin:0 10mm}
dl div+div{padding-left:6mm;border-left:1px solid #c8dce6}
section{padding:4mm 0;border-block:1px solid #8bb5c7}
h2{font-size:15px;margin-bottom:6px;color:#005e83}
a{font:15px Consolas,monospace;color:#005e83;text-underline-offset:3px}
"""
SCREEN = """
:root{color-scheme:light dark;--bg:#eef3f8;--card:white;--ink:#112b40;--soft:#486276;
      --accent:#005e83;--pink:#941768;--border:#c8dce6}
@media(prefers-color-scheme:dark){
  :root{--bg:#07090d;--card:#0b1117;--ink:#edf7fa;--soft:#b9dce8;
        --accent:#55e7ff;--pink:#ff7ae4;--border:#254653}
}
body{background:var(--bg);color:var(--ink);padding:clamp(16px,5vw,64px);overflow-wrap:anywhere}
main{max-width:760px;margin:auto}
.sample{color:var(--pink)}
article{background:var(--card);border:1px solid var(--border);border-radius:14px;
        padding:clamp(18px,4vw,36px);margin:24px 0}
h1,h2{font-size:clamp(23px,4vw,31px);line-height:1.25}
h1{color:var(--accent)}
h2{font-size:22px;margin-top:24px}
h1 span,h2 span{font-size:.82em;margin-top:4px}
dl{grid-template-columns:repeat(4,minmax(0,1fr));border-block:1px solid var(--border);
   padding:20px 0;margin:24px 0}
dl div{display:flex;flex-direction:column;justify-content:space-between}
@media(max-width:760px){dl{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:330px){dl{grid-template-columns:1fr}}
dt,footer{color:var(--soft)}
p{margin-top:18px}
code{display:block;color:var(--accent);font:16px/1.6 Consolas,monospace;margin-top:10px}
"""


def Image(filename: str) -> str:
    """Inline only repository artwork so viewers never fetch cross-origin resources."""

    data = base64.b64encode((WEB / filename).read_bytes()).decode("ascii")
    return f"data:image/svg+xml;base64,{data}"


def Text(lang: str | None, en: str, ru: str) -> str:
    """Keep both translations only for old status links and unknown records."""

    if lang is None:
        return f'{escape(en)}<span lang="ru">{escape(ru)}</span>'

    if lang not in ("en", "ru"):
        raise ValueError("Unsupported course language")

    return escape(ru if lang == "ru" else en)


def Page(styles: str, content: str, lang: str | None) -> str:
    """Keep the page metadata, sample notice and disclaimer in the same language."""

    title = Text(lang or "en", "Course 0 · Sample", "Курс № 0 · Образец")
    notice = Text(lang, "Course 0 demonstration only. This sample confers no qualification.",
                  "Демонстрация курса № 0. Образец не подтверждает квалификацию.")
    return f"""<!doctype html>
<html lang="{lang or 'en'}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive"><meta name="referrer" content="no-referrer">
<title>{title} · Fuzzy Technologies Academy</title>
<style>{COMMON}{styles}</style></head>
<body><main>{content}<footer>{notice}</footer></main></body></html>"""


def Masthead(lang: str | None) -> str:
    """Show the Academy identity and persistent sample tag."""

    label = Text(lang, "SAMPLE", "ОБРАЗЕЦ") if lang else "SAMPLE / ОБРАЗЕЦ"
    return f"""<header>
<div class="brand"><img src="{Image('FTech-mark-mini.svg')}" alt="">Fuzzy Technologies<br>Academy</div>
<div class="sample">{label}</div></header>"""


def Details(record: dict) -> str:
    """Display only the original date and revisions retained at issuance."""

    fields = (
        ("issued", "Issue date", "Дата выдачи"),
        ("content_version", "Content version", "Версия курса"),
        ("assessment_version", "Assessment version", "Версия заданий"),
        ("revision", "Policy version", "Версия правил"),
    )
    cells = [
        f'<div><dt>{Text(record.get("course_lang"), en, ru)}</dt><dd>{escape(str(record[key]))}</dd></div>'
        for key, en, ru in fields
    ]

    return "<dl>" + "".join(cells) + "</dl>"


def RenderStatus(record: dict | None) -> str:
    """Give unknown and withdrawn links the same anonymous, non-verifying response."""

    lang = record.get("course_lang") if record else None

    if record is None:
        body = """<h1>Record unavailable<span lang="ru">Запись недоступна</span></h1>
<p>This link cannot confirm completion.
<span lang="ru">По этой ссылке нельзя подтвердить прохождение курса.</span></p>"""

    else:
        heading = Text(lang, "Active sample record", "Запись действительна")
        title = escape(record["title"]) if lang else Text(None, record["title_en"], record["title_ru"])
        check = Text(lang, "Compare the SHA-256 below with your PDF. Only an exact match confirms this file.",
                     "Сравните SHA-256 своего PDF со значением ниже. Файл подтверждён только при полном совпадении.")
        body = f"""<h1>{heading}</h1><h2>{title}</h2>
{Details(record)}
<p>{check}</p><code>{escape(record['sha256'])}</code>"""

    return Page(SCREEN, Masthead(lang) + "<article>" + body + "</article>", lang)


def Paper(record: dict, url: str) -> str:
    """Print exactly one language from a verified completion record."""

    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/verify/[a-zA-Z0-9_-]{43}", url)

    if not match or int(match[1]) > 65535:
        raise ValueError("Unexpected verification link")

    lang = record.get("course_lang")
    template = record.get("template", TEMPLATE)

    if template == 0:
        return LegacyPaper(record, url)

    if template not in (TEMPLATE, DEMO_TEMPLATE) or lang not in ("en", "ru"):
        raise ValueError("Expected the course language at completion")

    holder = record.get("holder")
    overlay = ""

    if holder is not None:
        if (type(holder) is not str or not holder.strip() or len(holder) > 64
                or not holder.isprintable() or holder != holder.strip()):
            raise ValueError("Expected a single printable holder label")

        overlay = f'<div class="holder">{escape(holder)}</div>'

    heading = Text(lang, "COURSE COMPLETION", "ПРОХОЖДЕНИЕ КУРСА")
    verify = Text(lang, "Verify this sample", "Проверить образец")
    image = "coast.svg"
    styles = PAPER

    if template == DEMO_TEMPLATE:
        heading = Text(lang, "DEMO COURSE CERTIFICATE", "СЕРТИФИКАТ О ПРОХОЖДЕНИИ ДЕМО-КУРСА")
        verify = Text(lang, "Verify this demo certificate", "Проверить демо-сертификат")
        image = "lumen.svg"
        styles += ".coast{width:44%;bottom:8mm;right:9mm}.course{width:49%}"

    return Page(styles, f"""<div class="hero">{Masthead(lang)}
<img class="coast" alt="" src="{Image(image)}">
<div class="course"><p>{heading}</p><h1>{escape(record['title'])}</h1>{overlay}</div></div>
{Details(record)}
<section><h2>{verify}</h2><a href="{url}">{url}</a></section>""", lang)


def LegacyPaper(record: dict, url: str) -> str:
    """Reconstruct only the original two-title layout for existing issued hashes."""

    styles = PAPER + "h1{font-size:40px}h1 span{margin-top:10px;font-size:.81em;color:#d4e6f4}"
    title = Text(None, record["title_en"], record["title_ru"])
    body = f"""<div class="hero">{Masthead(None)}
<img class="coast" alt="" src="{Image('coast.svg')}">
<div class="course"><p>COURSE COMPLETION<span lang="ru">ПРОХОЖДЕНИЕ КУРСА</span></p>
<h1>{title}</h1></div></div>
{Details(record)}
<section><h2>Verify this sample / Проверить образец</h2><a href="{url}">{url}</a></section>"""
    return Page(styles, body, None).replace("<title>Course 0 · Sample ·", "<title>Course 0 · Sample / Образец ·")


def PrintDates(pdf: bytes) -> list[str]:
    """Read the fixed-width UTC creation and modification times from Chromium metadata."""

    entries = PRINT_DATE.findall(pdf[:2048])

    if [key for key, _ in entries] != [b"CreationDate", b"ModDate"]:
        raise ValueError("Unexpected PDF dates")

    return [stamp.decode("ascii") for _, stamp in entries]


def Stamp(pdf: bytes, dates: list[str]) -> bytes:
    """Use the original UTC instants on every print without changing PDF byte offsets."""

    PrintDates(pdf)

    if len(dates) != 2 or not all(re.fullmatch(r"[0-9]{14}", stamp) for stamp in dates):
        raise ValueError("Invalid issuance times")

    data = bytearray(pdf)

    for match, stamp in zip(PRINT_DATE.finditer(pdf[:2048]), dates, strict=True):
        data[match.start(2):match.end(2)] = stamp.encode("ascii")

    return bytes(data)


def RenderPdf(record: dict, url: str) -> bytes:
    """Print the localized sample in an offline, script-free Chromium page."""

    html = Paper(record, url)

    with sync_playwright() as engine:
        browser = engine.chromium.launch(args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])

        try:
            page = browser.new_page(offline=True, java_script_enabled=False, service_workers="block")
            page.set_content(html)
            pdf = page.pdf(print_background=True, prefer_css_page_size=True)
            return Stamp(pdf, record["dates"]) if "dates" in record else pdf

        finally:
            browser.close()
