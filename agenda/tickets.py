"""Where to buy tickets for a show (owner, 2026-12-14: "para que el usuario se ahorre un clic").

A ticket link is kept in the source it came from (`sources[i]["tickets"]`: the URL, or "" when that
source was looked at and had none), so a joined show keeps every source's link and the site picks the
best one (`best`): the venue's or promoter's own page first, then Instagram, union25, conciertos.club.

Found with code, never by Claude: on an event page, a link to a ticket shop (or a "comprar entradas"
button) that names the show; in an Instagram caption, a ticket shop's URL; on conciertos.club, its
"Comprar entradas" button (owner allowed its links, same day).

**No referral links** (owner, same day): conciertos.club's Fever buttons go through an affiliate
redirector (fever.pxf.io/…?u=feverup.com/m/…): the target is taken and the redirector dropped; tracking
and referral parameters (utm_*, ref, aff…) are removed; a link still on an affiliate network is dropped.
"""
from __future__ import annotations

import html as H
import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import metrics

# ticket shops (not resale: viagogo, stubhub, ticketswap)
SHOPS = re.compile(
    r"(^|\.)(entradium\.com|ticketmaster\.(es|com)|eventbrite\.(es|com)|wegow\.com|dice\.fm|feverup\.com|"
    r"giglon\.com|seetickets\.com|enterticket\.es|tutickets\.es|bclever\.tv|mientrada\.net|notikumi\.com|"
    r"ataquilla\.com|universe\.com|ticketandroll\.com|compralaentrada\.com|redentradas\.com|koobin\.com|"
    r"proticketing\.com|janto\.es|codetickets\.com|eventim\.(es|de)|livenation\.es|entradas\.com|"
    r"taquilla\.com|fourvenues\.com|passline\.com|xceed\.me|shotgun\.live|ticketib\.com|tickentradas\.com|"
    r"elcorteingles\.es|entradasatualcance\.com|yesticket\.org|qtickets\.es|ticketea\.com|"
    r"entradas\.conciertos\.club|kultur\.(eus|es)|ticketsmonster\.es|tiketa\.es|wtickets\.es|"
    r"ticketsplatform\.com|entrance\.es|ultimaentrada\.com|entradasinaem\.es|bacantix\.com|ticketing\.liveticket\.es|geeticket\.com|tickettailor\.com|"
    r"weeztix\.com|eventix\.io|mutick\.com|woutick\.(com|es)|contraticket\.es|rockingticket\.com|vivaticket\.com|ticketfever\.es|gotobeat\.com|enterticket\.com|"
    r"epticket\.com|qr4events\.com)$", re.I)
RESALE = re.compile(r"viagogo|stubhub|ticketswap|seatwave|tixel", re.I)
# affiliate networks: their redirect carries the target in a parameter; anything else on them is dropped
AFFILIATE = re.compile(r"(^|\.)(pxf\.io|sjv\.io|evyy\.net|prf\.hn|awin1\.com|tradedoubler\.com|linksynergy\.com|"
                       r"anrdoezrs\.net|dpbolvw\.net|jdoqocy\.com|kqzyfj\.com|tkqlhce\.com|skimresources\.com|"
                       r"go\.redirectingat\.com|impactradius\.com|ojrq\.net|mkr3\.net|tp\.media)$", re.I)
# Awin's short links, as union25 gives them (owner, 2027-01-02: "quita los afiliados"): the target is only in where they lead
SHORT = re.compile(r"^https?://(www\.)?tidd\.ly/", re.I)
# Impact's tracking links, whatever their domain (ticketmaster-es.tm7508.net, fever.pxf.io): /c/<id>/<id>/<id>?u=…
IMPACT = re.compile(r"^/c/\d+/\d+/\d+")
TARGET = ("u", "url", "murl", "ued", "destination", "dest", "redirect", "r")
TRACK = re.compile(r"^(utm_.*|ref|refid|referral|referrer|ref_id|aff.*|partner.*|irclickid|irgwc|clickid|"
                   r"click_id|sharedid|subid.*|sub_id.*|pid|cid|fbclid|gclid|dclid|msclkid|mc_[a-z]+|_ga|_gl|"
                   r"igshid|si|promoter|promo|tracking.*|source|campaign|medium)$", re.I)
BUTTON = re.compile(r"^\W*(comprar|compra|reserva|reservar)?\s*(tu |las |la )?(entradas?|tickets?|ticket|"
                    r"comprar|buy tickets?|taquilla)\b", re.I)
# A page that sells its own show (a shop's product page: Quintessence Metal Club's Webador shop, a WooCommerce
# product): the page itself is where to buy (owner, 2026-12-14).
CART = re.compile(r"single_add_to_cart_button|name=[\"']add-to-cart[\"']|>\s*(Añadir|Agregar) al carrito\s*<|"
                  r"<meta[^>]+og:type[^>]+content=[\"']product[\"']", re.I)
URL = re.compile(r"https?://[^\s<>\"')\]]+")
# A site's back office, sign-in, account or cart pages: Planta Baja's menu has "Taquilla" → /wp-admin/, its
# staff's box office (owner, 2026-12-14).
PRIVATE = re.compile(r"/(wp-admin|wp-login\.php|admin|administrator|login|signin|sign-in|iniciar-sesion|"
                     r"mi-cuenta|my-account|account|cuenta|carrito|cart|checkout|finalizar-compra)(/|$|\?)", re.I)


def clean(url: str | None) -> str | None:
    """The shop's own URL without referral or tracking parameters, or None."""
    for _ in range(3):  # a redirector inside a redirector
        if not url or not url.startswith(("http://", "https://")):
            return None
        p = urllib.parse.urlsplit(H.unescape(url.strip()))
        if not AFFILIATE.search(p.hostname or "") and not IMPACT.match(p.path):
            break
        q = dict(urllib.parse.parse_qsl(p.query))
        url = next((q[k] for k in TARGET if q.get(k, "").startswith("http")), None)
        if not url and "destination:" in p.path:  # prf.hn/click/camref:…/destination:https%3A…
            url = urllib.parse.unquote(p.path.split("destination:", 1)[1])
    else:
        return None
    p = urllib.parse.urlsplit(url)
    if not p.hostname or AFFILIATE.search(p.hostname) or IMPACT.match(p.path) or RESALE.search(p.hostname) \
            or PRIVATE.search(p.path):
        return None
    query = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                                    if not TRACK.match(k)])
    return urllib.parse.urlunsplit(("https" if p.scheme == "https" or SHOPS.search(p.hostname) else p.scheme,
                                    p.netloc, p.path, query, ""))


def _is_shop(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    return bool(SHOPS.search(p.hostname or "")) and len(p.path.strip("/")) > 2  # not the shop's home page


def _words(ev: dict) -> set[str]:
    from .db import _plain
    arts = ev.get("artists") or []
    arts = json.loads(arts) if isinstance(arts, str) else arts
    text = _plain(" ".join([ev.get("title") or "", *arts]))
    return {w for w in re.findall(r"[a-z0-9]{4,}", text)} - {"concierto", "fest", "festival", "tour", "gira",
                                                            "presenta", "sala", "live", "band", "banda"}


def _names_show(url: str, ev: dict) -> bool:
    from .db import _plain
    slug = re.sub(r"[^a-z0-9]+", "", _plain(urllib.parse.unquote(urllib.parse.urlsplit(url).path)))
    return any(w in slug for w in _words(ev))


def from_page(page: str, page_url: str, ev: dict, strict: bool = False) -> str | None:
    """A page per show: its link to a ticket shop, or its "comprar entradas" button. With several candidates
    (other shows in a sidebar), the one whose address names the show; with one, that one (not if `strict`:
    a page we don't know shows one show)."""
    shops, buttons = [], []
    for m in re.finditer(r"<a\b[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", page, re.S | re.I):
        href = urllib.parse.urljoin(page_url, H.unescape(m[1]).strip())
        text = H.unescape(re.sub(r"<[^>]+>|\s+", " ", m[2])).strip()
        url = clean(href)
        if not url or url.rstrip("/") == page_url.rstrip("/"):
            continue
        if _is_shop(url):
            shops.append(url)
        elif BUTTON.match(text) and len(text) < 40 and not re.search(
                r"instagram|facebook|twitter|x\.com|youtube|spotify|mailto|whatsapp|wa\.me|google\.", url):
            buttons.append(url)
    for cands in (list(dict.fromkeys(shops)), list(dict.fromkeys(buttons))):
        named = [u for u in cands if _names_show(u, ev)]
        deep = [u for u in cands if len(urllib.parse.urlsplit(u).path.strip("/").split("/")) > 1]
        if len(cands) > 1 and len(deep) == 1:  # the menu's "Comprar entradas" → /tienda/ beside the show's own
            cands = deep                          # product page (Lennon's Club, owner, 2026-12-15)
        if named or (len(cands) == 1 and not strict):
            return (named or cands)[0]
    if not strict and CART.search(page):
        return clean(page_url)
    return None


# "ENTRADAS: MANGUAL.ES", "Tickets & info: www.drumsofwar.com": the address after the word, with no https:// (owner, 2027-01-01)
SAID = re.compile(r"\b(?:entradas?|entrades|tickets|boletos|venta anticipada|anticipadas?)\b[^\w\n@#]{0,12}"
                  r"(?:(?:disponibles|available|en|at|info|y|ya|a la venta|on sale|now)\b[^\w\n@#]{0,4}){0,4}\n?[^\w\n@#]{0,6}"
                  r"((?:https?://)?(?:[a-z0-9-]+\.)+(?:com|es|net|org|cat|eus|gal|shop|info|club|bar|io)\b(?:/[^\s<>\"')]*)?)", re.I)
NOT_TICKETS = re.compile(r"(^|\.)(instagram|facebook|fb|youtube|spotify|tiktok|twitter|x|whatsapp|gmail|hotmail|linktr|bandcamp|google)\.", re.I)


def from_words(text: str | None) -> str | None:
    """The organiser's own address a caption gives for tickets. Not the front page of a shop that sells everybody's shows."""
    for m in SAID.finditer(text or ""):
        u = m[1].rstrip(".,;:!")
        if u.endswith("-") or m.end() < len(text) and text[m.end()] in "@…":  # cut short, or a mail address
            continue
        u = clean(u if u.lower().startswith("http") else "https://" + u)
        if not u:
            continue
        p = urllib.parse.urlsplit(u)
        if NOT_TICKETS.search(p.hostname) or SHOPS.search(p.hostname) and not _is_shop(u):
            continue
        return urllib.parse.urlunsplit((p.scheme, p.netloc.lower(), p.path, p.query, ""))
    return None


def _front(url: str) -> bool:
    """A site's front page: better than nothing, after any page of the show."""
    p = urllib.parse.urlsplit(url)
    return not p.path.strip("/") and not p.query


def from_text(text: str | None, ev: dict) -> str | None:
    """An Instagram caption's ticket shop URL ("link en bio" isn't one), else the address it gives for tickets."""
    urls = [u for u in (clean(x.rstrip(".,;:!")) for x in URL.findall(text or "")) if u and _is_shop(u)]
    urls = list(dict.fromkeys(urls))
    named = [u for u in urls if _names_show(u, ev)]
    return named[0] if named else urls[0] if len(urls) == 1 else from_words(text)


# union25's own pages sell nothing: its button on free shows goes to /concierto-gratuito
UNION25 = re.compile(r"https?://(www\.)?union25\.org(/|$)", re.I)
RANK = {"web": 0, "aviso": 1, "ig": 2, "radar": 3, "cc": 4}


# A shop's page for a venue, a city or a search, not for one show
GENERAL = re.compile(r"/(venues?|salas?|city|stores|bundles)/|[?&]busqueda=", re.I)


def is_free(price: str | None) -> bool:
    """Free for everyone: not "entrada libre hasta las 00:30", "gratis socios", "14 € (… libre …)"."""
    p = (price or "").lower()
    if re.fullmatch(r"\s*0+([.,]0+)?\s*(€|eur(os?)?)?\s*", p):
        return True
    return bool(re.search(r"\b(gratis|gratuit[oa]s?|gratuït[ae]?s?|libre|lliure|free)\b", p)) and not re.search(
        r"[1-9]\d*([.,]\d+)?\s*(€|eur)|hasta (las? )?\d|\bde \d+([:.h]\d*)? ?h? a \d|antes de|soci[oa]s", p)


def is_pass(url: str | None) -> bool:
    """A free pass for the first half hour, not the ticket (PUBLÏC CLUB, 2026-12-24: Eventbrite's '…-pase-gratuito-…';
    later one pays at the door): the button must not say 'comprar entradas'."""
    return bool(re.search(r"pase-(qr-)?gratui?t|free-pass|lista-gratis", url or "", re.I))


def best(sources, price: str | None = None) -> str | None:
    """The link to show: the venue's or promoter's own page first, union25 after them, conciertos.club last.
    A free show has nothing to buy (owner, 2026-12-15): only a ticket shop's page for it, where one books."""
    sources = json.loads(sources) if isinstance(sources, str) else sources
    got = [(RANK.get(s.get("type"), 3) + (0.5 if s.get("account") == "Union 25" else 0)
            + (5 if _front(s["tickets"]) else 0), i, s["tickets"])
           for i, s in enumerate(sources or []) if s.get("tickets")
           and not UNION25.match(s["tickets"]) and not SHORT.match(s["tickets"])
           and (not is_free(price) or (_is_shop(s["tickets"]) and not GENERAL.search(s["tickets"])))]
    return min(got)[2] if got else None


def _answers(url: str) -> str | None:
    """An address read in a caption, as it opens: some have no https, others only with www., or were misspelt."""
    from .config import USER_AGENT_CC
    p = urllib.parse.urlsplit(url)
    for u in dict.fromkeys((url, url if p.netloc.startswith("www.") else url.replace("://", "://www.", 1), "http" + url[5:])):
        try:
            urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": USER_AGENT_CC}), timeout=10).close()
            return u
        except urllib.error.HTTPError as e:  # it is there, though it turns us away
            return None if e.code in (404, 410) else u
        except (OSError, ValueError):
            continue
    return None


def _leads_to(short: str) -> str | None:
    """Where an affiliate's short link says it goes, without following it: nobody's visit is counted. None: no answer."""
    p = urllib.parse.urlsplit(short)
    try:
        c = http.client.HTTPSConnection(p.hostname, timeout=10)
        c.request("HEAD", p.path)
        r = c.getresponse()
        c.close()
    except (OSError, http.client.HTTPException):
        return None
    return None if r.status >= 500 or r.status == 429 else r.getheader("location") or ""


def unshorten(con, log=print) -> int:
    """Affiliates' short links become the shop's own address. One that doesn't answer stays, never shown (`best`), for another day."""
    rows = con.execute("SELECT key, sources FROM events WHERE date>=date('now') AND sources LIKE '%tidd.ly/%'").fetchall()
    short = {s["tickets"] for r in rows for s in json.loads(r["sources"]) if SHORT.match(s.get("tickets") or "")}
    with ThreadPoolExecutor(4) as pool:
        leads = dict(zip(short, pool.map(_leads_to, short)))
    n = 0
    for r in rows:
        srcs, changed = json.loads(r["sources"]), False
        for s in srcs:
            if (to := leads.get(s.get("tickets"))) is not None:
                s["tickets"] = clean(to) or ""
                n += bool(s["tickets"])
                changed = True
        if changed:
            con.execute("UPDATE events SET sources=? WHERE key=?", (json.dumps(srcs, ensure_ascii=False), r["key"]))
    con.commit()
    log(f"  enlaces de afiliado: {n} cambiados por el de la tienda, de {len(short)} direcciones")
    return n


def fill(con, limit: int = 600, log=print) -> int:
    """Upcoming shows: Instagram captions we keep (no request), then event pages read again with code,
    one source each, alternating sites so the 5 s per site wait overlaps. A source looked at keeps
    "tickets": "" so it isn't read again."""
    from .venues import fetch
    import itertools
    rows = con.execute("SELECT key, title, artists, sources FROM events WHERE date>=date('now')"
                       " AND COALESCE(fit, 1)>0 ORDER BY date").fetchall()
    one_show = {r[0] for r in con.execute("SELECT url FROM venue_pages WHERE events BETWEEN 1 AND 3")}
    # pages that list many shows: agendas, press listings, pages that gave several shows
    from .listings import load as listings
    many = {r[0] for r in con.execute("SELECT url FROM venue_pages WHERE events=0 OR events>3")} | \
        {r[0] for r in con.execute("SELECT agenda_url FROM venue_sites WHERE agenda_url IS NOT NULL")} | \
        {x["url"] for x in listings()}
    caps = {}
    todo: dict[str, list] = {}
    n_ig = 0
    # the addresses the captions give, all asked at once and before writing: one by one, 4 minutes with the database held
    said = set()
    for r in rows:
        for s in json.loads(r["sources"]):
            if s["type"] == "ig" and not s.get("tickets"):
                sc = s["url"].rstrip("/").rsplit("/", 1)[-1]
                if sc not in caps:
                    row = con.execute("SELECT caption FROM posts WHERE shortcode=?", (sc,)).fetchone()
                    caps[sc] = row["caption"] if row else None
                if (u := from_text(caps[sc], dict(r))) and not _is_shop(u):
                    said.add(u)
    with ThreadPoolExecutor(12) as pool:
        opens = dict(zip(said, pool.map(_answers, said)))
    for r in rows:
        srcs = json.loads(r["sources"])
        changed = False
        for s in srcs:
            if s.get("tickets") or "tickets" in s and s["type"] != "ig":  # captions cost nothing: looked at again with new rules
                continue
            if s["type"] == "ig":
                sc = s["url"].rstrip("/").rsplit("/", 1)[-1]
                if caps[sc] is not None:
                    was = s.get("tickets")
                    got = from_text(caps[sc], dict(r)) or ""
                    s["tickets"] = got if not got or _is_shop(got) else opens.get(got) or ""
                    n_ig += bool(s["tickets"])
                    changed |= s["tickets"] != was
            elif s["type"] == "web" and s.get("url") and s["url"] not in many:
                # a page per show; one from schema.org data (not in venue_pages) must name the show
                host = urllib.parse.urlsplit(s["url"]).netloc
                todo.setdefault(host, []).append((r["key"], s["url"], s["url"] not in one_show))
        if changed:
            con.execute("UPDATE events SET sources=? WHERE key=?", (json.dumps(srcs, ensure_ascii=False), r["key"]))
    con.commit()
    order = [x for batch in itertools.zip_longest(*todo.values()) for x in batch if x][:limit]
    n_web = 0
    for i, (key, url, strict) in enumerate(order):
        metrics.progress(i, len(order))
        try:
            got = fetch(url)
        except Exception as e:
            log(f"    ✗ {url}: {type(e).__name__}: {e}")
            got = None
            if not re.search(r"HTTP Error 4\d\d", str(e)):
                continue  # a timeout or 5xx: tried again another day
        r = con.execute("SELECT title, artists, sources FROM events WHERE key=?", (key,)).fetchone()
        if not r:
            continue  # joined into another show meanwhile
        tk = (got and from_page(got[0], url, dict(r), strict)) or ""
        srcs = json.loads(r["sources"])
        for s in srcs:
            if s.get("url") == url:
                s["tickets"] = tk
        con.execute("UPDATE events SET sources=? WHERE key=?", (json.dumps(srcs, ensure_ascii=False), key))
        con.commit()
        n_web += bool(tk)
    log(f"  entradas: {n_ig} de Instagram, {n_web} de {len(order)} páginas de concierto")
    return n_ig + n_web
