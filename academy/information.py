"""Build bilingual, directly addressable information pages without sending user data."""

import html
import json
import re
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "web"
PAGES = ("about", "offer", "refunds", "privacy", "cookies", "disclaimer")
EDITION = "2026-12-14"


def Load(locale):
    """Read the fixed selection of public documents in editorial order."""

    pages = {}
    source = (SOURCE / "info" / f"{locale}.md").read_text(encoding="utf-8")

    for section in re.split(r"^# ", source, flags=re.MULTILINE)[1:]:
        header, body = section.strip().split("\n", 1)
        slug, label, title = header.split(" | ")

        if slug in pages or not body.strip() or not label or not title:
            raise ValueError("Missing or repeated information page")

        pages[slug] = (html.escape(label), html.escape(title), body.strip())

    if "consent" not in pages or tuple(slug for slug in pages if slug != "consent") != PAGES:
        raise ValueError("Both editions need every information page")

    return pages


def Company(locale):
    """Use only the public corporate website and its published contact channel."""

    return "https://fuzzy-technologies.com/" + ("ru/" if locale == "ru" else "")


def Provider(path):
    """Read approved publication details only from an explicit file outside the source tree."""

    if not path:
        return None

    source = path.resolve(strict=True)

    if source.is_relative_to(SOURCE.parent):
        raise ValueError("Keep the provider file outside the repository")

    fields = json.loads(source.read_text(encoding="utf-8"))

    if not isinstance(fields, dict) or set(fields) - {"ru", "en", "tax_id", "phone", "email"}:
        raise ValueError("Unsupported provider fields")

    for key in ("ru", "en"):
        if not isinstance(fields.get(key), str) or not re.fullmatch(r"[a-zA-Zа-яА-ЯёЁ .'-]{3,140}", fields[key]):
            raise ValueError("Missing or invalid provider name")

    if not re.fullmatch(r"[0-9]{12}", fields.get("tax_id", "")):
        raise ValueError("Expected a self-employed provider identifier")

    if "email" in fields and not re.fullmatch(r"[a-zA-Z0-9.+_-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", fields["email"]):
        raise ValueError("Invalid public contact address")

    if "phone" in fields and not re.fullmatch(r"\+[1-9][0-9]{7,14}", fields["phone"]):
        raise ValueError("Invalid public contact phone")

    return fields


def Identity(locale, provider, *, about=False):
    """Distinguish the contracting party from the project and limit published fields."""

    if not provider and not about:
        return ""

    ru = locale == "ru"
    role = ("Исполнитель и оператор персональных данных" if ru else "Service provider and data controller")
    status = ("Самозанятый, плательщик налога на профессиональный доход" if ru else
              "Self-employed under the Russian professional income tax regime")
    label = "ИНН" if ru else "Russian tax ID"
    contacts = []
    details = ""

    if provider:
        details = (f'<span>{role}</span><strong>{html.escape(provider[locale])}</strong>'
                   f'<span>{status}</span><span>{label} {provider["tax_id"]}</span>')

        for key, scheme in (("email", "mailto"), ("phone", "tel")):
            if key in provider:
                value = html.escape(provider[key])
                contacts.append(f'<a href="{scheme}:{value}">{value}</a>')

    channel = "Связаться с командой" if ru else "Contact the team"
    offer = "Публичная оферта" if ru else "Public offer"
    contacts.append(f'<a href="https://t.me/fuzzy_technologies" target="_blank" rel="noopener noreferrer">{channel}</a>')
    if about:
        details = '<span class="project-name">Fuzzy Technologies Academy</span>' + details
        contacts.append(f'<a href="/offer-{locale}.html">{offer}</a>')

    anchor = ' id="contacts"' if about else ""

    return f'<section class="provider" lang="{locale}"{anchor}>{details}<div>{"".join(contacts)}</div></section>'


def ConsentUrl(locale):
    """Keep the former standalone URL and the form pointing to one policy section."""

    return f"/privacy-{locale}.html#email-consent"


def Copy(body, locale, static, identity, heading="h2"):
    """Render headings, paragraphs and reviewed link destinations with escaped text."""

    links = {page: f"/{page}-{locale}.html" for page in PAGES}
    links.update(company=Company(locale), contact=f"/about-{locale}.html#contacts", consent=ConsentUrl(locale),
                 journal="https://history-math.org/" + ("ru/" if locale == "ru" else ""),
                 catalog=f"/?lang={locale}#catalog", shop=f"/?lang={locale}#shop")

    def Link(match):
        """Resolve only enumerated destinations, never arbitrary markup."""

        target = links[match[2]]
        attrs = ' target="_blank" rel="noopener noreferrer"' if target.startswith("https:") else ""

        return f'<a href="{target}"{attrs}>{match[1]}</a>'

    lines = []

    for line in body.splitlines():
        if not line or line.startswith("[server] " if static else "[static] "):
            continue

        if line.startswith("[identity] "):
            if identity:
                lines.append(identity)
                continue

            line = line.removeprefix("[identity] ")

        line = line.removeprefix("[static] ").removeprefix("[server] ")
        tag = heading if line.startswith("## ") else "p"
        text = re.sub(r"\[([^\]]+)\]\(([a-z]+)\)", Link, html.escape(line.removeprefix("## ")))
        lines.append(f"<{tag}>{text}</{tag}>")

    return "\n".join(lines)


def Footer(locale, pages):
    """Keep the footer independent of the provider profile."""

    title = "Документы и контакты" if locale == "ru" else "Information and contacts"
    links = "".join(f'<a href="/{slug}-{locale}.html">{pages[slug][0]}</a>' for slug in PAGES)

    return f'<nav lang="{locale}" aria-label="{title}">{links}</nav>'


def Information(public, static=False, provider_path=None):
    """Provide complete HTML even to a browser without scripts or storage."""

    index = public / "index.html"
    template = (SOURCE / "index.html").read_text(encoding="utf-8")
    pages = {locale: Load(locale) for locale in ("en", "ru")}
    provider = Provider(provider_path)
    identities = {locale: Identity(locale, provider) for locale in pages}
    footer = "".join(Footer(lang, items) for lang, items in pages.items())
    notice_ru = ("Браузер запоминает настройки. Хостинг может использовать cookie." if static else
                 "Для работы сайта нужны технические cookie и хранилище браузера.")
    notice_en = ("Your browser remembers settings. The host may use cookies." if static else
                 "This site uses functional cookies and browser storage.")
    template = template.replace("<!-- information -->", footer)
    template = template.replace("<!-- notice-ru -->", notice_ru).replace("<!-- notice-en -->", notice_en)
    index.write_text(template, encoding="utf-8")
    header = template[template.index("<header"):template.index("</header>") + 9]
    bottom = template[template.index("<footer"):template.index('<dialog id="modal"')]

    for locale, items in pages.items():
        ru = locale == "ru"
        end = bottom.replace(footer, Footer(locale, items))
        section = "Об Академии" if ru else "Academy information"
        back = "Все курсы" if ru else "All courses"
        date = "14 декабря 2026 г." if ru else "14 December 2026"
        home = f"/?lang={locale}#catalog"

        label, heading, terms = items["consent"]
        target = ConsentUrl(locale)
        redirect = f"""<!doctype html>
<html lang="{locale}"><head><meta charset="utf-8">
<meta name="referrer" content="no-referrer">
<meta http-equiv="refresh" content="0;url={target}">
<title>{label}</title></head><body><a href="{target}">{heading}</a></body></html>
"""
        (public / f"consent-{locale}.html").write_text(redirect, encoding="utf-8")

        for slug in PAGES:
            _, title, body = items[slug]
            content = Copy(body, locale, static, identities[locale])

            if slug == "about":
                content += "\n" + Identity(locale, provider, about=True)

            if slug == "privacy":
                content += (f'\n<section id="email-consent" tabindex="-1" aria-labelledby="consent-title">'
                            f'<h2 id="consent-title">{heading}</h2>\n'
                            f'{Copy(terms, locale, static, identities[locale], heading="h3")}\n</section>')

            nav = header.replace('href="#catalog"', f'href="{home}"').replace(Company("en"), Company(locale))

            for other in ("en", "ru"):
                active = ' class="active" aria-current="page"' if other == locale else ""
                anchor = f'<a lang="{other}" href="/{slug}-{other}.html"{active}>{other.upper()}</a>'
                nav = nav.replace(f'<button id="{other}" lang="{other}">{other.upper()}</button>', anchor)

            markup = f"""<!doctype html>
<html lang="{locale}" data-theme="dark" data-document="{slug}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'">
  <title>{title} · Fuzzy Technologies Academy</title>
  <link rel="alternate" hreflang="en" href="/{slug}-en.html">
  <link rel="alternate" hreflang="ru" href="/{slug}-ru.html">
  <link rel="icon" href="/FTech-mark-mini.svg">
  <link rel="stylesheet" href="/brand.css">
  <link rel="stylesheet" href="/style.css">
  <script defer src="/shell.js"></script>
</head>
<body>
  <main>
    {nav}
    <article class="article-content information">
      <div class="between"><a href="{home}">← {back}</a><time datetime="{EDITION}">{date}</time></div>
      <p class="eyebrow">{section}</p>
      <h1>{title}</h1>
      {content}
      <a class="btn" href="{home}">{back}</a>
    </article>
    {end}
</body>
</html>
"""
            (public / f"{slug}-{locale}.html").write_text(markup, encoding="utf-8")
