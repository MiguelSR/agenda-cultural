"""How people who come from a search leave the generated pages (owner, 2027-01-02): site/salidas.js."""
import re

from agenda import config, hubs
from tests import fixture as F

AVULSED = F.eid(F.AVULSED)




def open_from(page, url, referer):
    page.add_init_script("window.__n = JSON.parse(sessionStorage.n || '[]');"
                         "Object.defineProperty(window, 'goatcounter', { value: { count: (v) => {"
                         " window.__n.push(v.path); sessionStorage.n = JSON.stringify(window.__n); } }, writable: false });")
    page.goto(url, referer=referer)
    page.wait_for_load_state("load")
    page.wait_for_timeout(150)


def test_exits_are_counted_for_those_who_come_from_a_search(site, desktop):
    open_from(desktop, site[0] + f"e/{AVULSED}", "https://www.google.com/")
    assert desktop.evaluate("window.__n") == ["seo-concierto/0-llega"]
    # every link of the page, without leaving it
    desktop.evaluate("document.addEventListener('click', e => e.preventDefault())")
    desktop.evaluate("window.__n.length = 0; document.querySelectorAll('.go a, header a, footer a').forEach(a => a.click())")
    got = set(desktop.evaluate("window.__n"))
    assert {"seo-concierto/1-pulsa-algo", "seo-concierto/cabecera", "seo-concierto/pie", "seo-concierto/provincia", "seo-concierto/agenda-ese-dia",
            "seo-concierto/agenda-ese-dia-en-la-provincia", "seo-concierto/agenda-ese-concierto"} == got


def test_others_are_not_counted(site, desktop):
    for url, ref in ((f"e/{AVULSED}", site[0]), (f"e/{AVULSED}?ref=compartido", "https://www.google.com/"), ("granada/", "https://www.instagram.com/")):
        open_from(desktop, site[0] + url, ref)
        desktop.evaluate("document.addEventListener('click', e => e.preventDefault()); document.querySelector('main a').click()")
        assert desktop.evaluate("window.__n") == []


def test_every_style_page_is_known_to_the_counter():
    js = (config.ROOT / "site" / "salidas.js").read_text()
    known = set(re.search(r"STYLES = /\^\(([^)]*)\)", js)[1].split("|"))
    assert set(hubs.STYLE_SLUG.values()) <= known
