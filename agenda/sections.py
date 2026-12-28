"""The agenda's tabs that deserve an address of their own: site/acerca/ and site/directorio/ (owner, 2026-12-28: "¿tiene sentido
q directorio, red y acerca de sean anchors en vez de páginas en sí mismas?"). For a search engine '#acerca' is the home page.

The tabs stay as they are, instant and with the reader's filters; '#acerca' and '#directorio' keep working. The about text is written
once, in the template (`I18N.es.aboutHtml`), and taken from there; the contact address is put together by the page, as there, never text.
"""
from __future__ import annotations

import re

from . import config
from .config import PROVINCES

KIND = [("venue", "salas"), ("festival", "festivales"), ("promoter", "promotoras"), ("collective", "colectivos y centros sociales")]
MAIL = """<script>(function(){var m=%s.map(function(c){return String.fromCharCode(c^42)}).reverse().join("");
document.querySelectorAll(".mailto").forEach(function(s){var a=document.createElement("a");a.href="mai"+"lto:"+m;a.textContent=m;s.replaceWith(a)})})()</script>"""


def about_html(template: str) -> str:
    """The Spanish about text of the template, with what its script would fill in."""
    text = re.search(r"aboutHtml: `(.*?)`,\n +tix:", template, re.S)[1]
    values = {"bot": config.FOLLOW_BOT, "gc": config.GOATCOUNTER}
    text = re.sub(r"\$\{D\.(\w+)\}", lambda m: values[m[1]], text)
    on = lambda m: m[2] if values[m[1]] else ""
    text = re.sub(r'\$\{D\.(\w+) \? "([^"]*)" : ""\}', on, text)
    text = re.sub(r'\$\{D\.(\w+) \? `([^`]*)` : ""\}', on, text)
    if "${" in text or "`" in text:
        raise ValueError("el texto de «Acerca de» lleva algo que sections.py no sabe leer")
    return text.replace("\\\\", "\\")


def _about(H) -> str:
    template = (config.ROOT / "agenda" / "templates" / "index.html").read_text()
    text = about_html(template)
    text = re.sub(r"<h2>.*?</h2>", "", text, count=1).replace("<h3>", "<h2>").replace("</h3>", "</h2>")
    text = text.replace('href="#directorio"', 'href="/directorio/"').replace("la pestaña <b>Red</b>", 'la pestaña <a href="/#red">Red</a>')
    # who answers for the followers' data must be here (it's the bot's privacy policy), but not in a search result's snippet
    text = text.replace("<p>El responsable de esos datos", '<p data-nosnippet>El responsable de esos datos')
    codes = re.search(r"const MAILX = (\[[\d, ]+\])", template)[1]
    desc = ("Qué es Agenda underground: una agenda de conciertos independientes en toda España, personal y sin ánimo de lucro. "
            "De dónde salen los datos y cómo escribirnos.")
    path = "acerca/"
    body = (f'<h1 class="big">Acerca de Agenda underground</h1><div class="desc about">{text}</div>{MAIL % codes}')
    ld = {"@context": "https://schema.org", "@type": "AboutPage", "name": "Acerca de Agenda underground", "inLanguage": "es"}
    return H._page("Acerca de y contacto · Agenda underground", desc, path, ld, body, "› Acerca de", [("Acerca de", path)])


def _directory(H) -> str:
    from .hubs import _list
    from .pages import e, slug
    by: dict[str, dict] = {}
    total = {k: 0 for k, _ in KIND}
    for o in H.orgs.values():
        if o["kind"] in total and (o["fit"] or 0) >= 2 and (o["country"] or "ES") == "ES":
            total[o["kind"]] += 1
            if o["province"] in PROVINCES:
                n = by.setdefault(o["province"], {k: 0 for k in total})
                n[o["kind"]] += 1
    num = lambda n: f"{n:,}".replace(",", ".")
    what = _list([f"{num(total[k])} {name}" for k, name in KIND if total[k]])
    items = "".join(f'<li><a href="/?prov={e(slug(p))}#directorio">{e(p)}</a> <span class="m">{sum(by[p].values())}</span></li>'
                    for p in sorted(by, key=slug))
    path = "directorio/"
    body = (f'<h1 class="big">Directorio de salas, promotoras y festivales</h1>'
            f'<p class="lead">¿Tienes un grupo y buscas dónde tocar? ¿Organizas conciertos y te falta sala? Aquí hay {e(what)} de la escena '
            'independiente en toda España, con su Instagram, su web y lo que programan.</p>'
            '<nav class="go"><a class="btn main" href="/#directorio">Buscar en el directorio</a><a class="btn" href="/">Ver la agenda</a></nav>'
            f'{H.guides.index()}<h2>Todo el directorio por provincia</h2><p class="lead">Con promotoras, colectivos y centros sociales.</p>'
            f'<ul class="provs">{items}</ul><p class="lead">¿Falta alguien o hay algo mal? <a href="/acerca/">Escríbenos</a>.</p>')
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Directorio de salas, promotoras y festivales", "inLanguage": "es"}
    return H._page("Directorio de salas de conciertos, promotoras y festivales",
                   "Salas de conciertos, promotoras, colectivos, centros sociales y festivales independientes de toda España, por provincia: "
                   "dónde tocar y a quién escribir.", path, ld, body, "› Directorio", [("Directorio", path)])


def _tabs(html: str, path: str) -> str:
    """The agenda's own tabs in the header, instead of the breadcrumb (owner, same day: "perdemos parte del header")."""
    links = "".join(f'<a href="{href}"{cls}{" aria-current=\"page\"" if href == "/" + path else ""}>{name}</a>' for href, name, cls in (
        ("/", "Agenda", ""), ("/directorio/", "Directorio", ""), ("/#red", "Red", ""), ("/acerca/", "Acerca de", ' class="lang"')))
    return re.sub(r'<span class="crumb">.*?</span></header>', lambda m: f'<nav class="tabs">{links}</nav></header>', html, count=1)


def write(H, site) -> list[str]:
    """Both pages; their paths, for the sitemap."""
    H.indexed |= {"acerca/": True, "directorio/": True}
    pages = {"acerca/": _about(H), "directorio/": _directory(H)}
    for path, html in pages.items():
        (site / path).mkdir(parents=True, exist_ok=True)
        (site / path / "index.html").write_text(_tabs(html, path))
    return list(pages)
