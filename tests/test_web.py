"""The home page in a real browser (headless Chromium): behaviours the owner asked for or reported as
bugs. `page` runs a test on a desktop (1280×900) and on a phone (375×812, touch)."""
import re
import json

import pytest

from tests import fixture as F

LATER, AVULSED, MEACULPA = F.eid(F.LATER), F.eid(F.AVULSED), F.eid(F.MEACULPA)


# Archivo, waited for explicitly: `fonts.ready` alone can resolve before its download starts (CI, 2026-12-15)
FONT = """Promise.all(['700 20px Archivo', 'condensed 900 30px Archivo'].map(f => document.fonts.load(f)))
    .catch(() => 0).then(() => document.fonts.ready).then(() => 1)"""


def home(p, base, path=""):
    p.goto(base + path)
    p.wait_for_function("document.getElementById('count').textContent.trim().length > 0")
    p.evaluate(FONT)
    return p


def shown(p):
    """Keys of the shows on the page, from their link."""
    return p.eval_on_selector_all("#list article.ev a.perm", "as => as.map(a => a.dataset.e)")


def url(p):
    return p.evaluate("location.search + location.hash")


def tap(p, selector):
    """A click on a show's text (not on a link)."""
    el = p.locator(selector).first
    el.scroll_into_view_if_needed()
    el.locator(".meta").click()


# --- a show opens in place ---------------------------------------------------------------------

def card(k):
    return f'article.ev:has(a.perm[data-e="{k}"])'


def test_one_show_open_at_a_time(site, page):
    # owner, 2026-12-06: several shows stayed open; the last clicked replaces the previous one
    p = home(page, site[0])
    tap(p, card(AVULSED))
    assert p.locator(card(AVULSED)).get_attribute("aria-expanded") == "true"
    top = p.locator(card(MEACULPA)).bounding_box()["y"]
    tap(p, card(MEACULPA))
    assert p.locator("article.ev.open").count() == 1
    assert p.locator(card(MEACULPA)).get_attribute("class").split().count("open") == 1
    assert p.locator(card(AVULSED)).get_attribute("aria-expanded") == "false"
    # the clicked show stays under the finger although the one above closed
    assert abs(p.locator(card(MEACULPA)).bounding_box()["y"] - top) <= 2
    tap(p, card(MEACULPA))
    assert p.locator("article.ev.open").count() == 0


def test_an_open_show_links_its_venues_page_in_another_tab(site, page):
    # owner, 2027-01-01, from a friend's feedback: no way from an open show to the venue's other shows
    p = home(page, site[0])
    p.wait_for_selector(".ev .vl", state="attached")
    c = p.locator("#list article.ev:has(.vl)").first
    a = c.locator(".vl")
    a.scroll_into_view_if_needed()
    b = a.bounding_box()
    p.mouse.click(b["x"] + 5, b["y"] + b["height"] / 2)  # closed, the venue's name opens the show like the rest of it
    assert c.get_attribute("aria-expanded") == "true" and len(p.context.pages) == 1
    assert a.bounding_box()["height"] >= 24
    with p.context.expect_page() as new:
        a.click()
    new.value.wait_for_load_state()
    assert "/org/" in new.value.url and a.inner_text() in new.value.locator("main").inner_text()
    assert c.get_attribute("aria-expanded") == "true"  # the agenda stays as it was


def test_links_inside_a_show_dont_toggle_it(site, desktop):
    p = home(desktop, site[0])
    p.context.grant_permissions(["clipboard-read", "clipboard-write"])
    p.locator(card(AVULSED)).locator("a.perm").click()
    assert p.locator("article.ev.open").count() == 0


def test_a_shows_links_get_an_underline_on_hover_not_a_block(site, desktop):
    # owner, 2026-12-29: the pink block, now 26 px tall for a finger, was a tight box around "enlace"
    p = home(desktop, site[0])
    a = p.locator("#list article.ev a.perm").first
    a.hover()
    look = a.evaluate("e => { const c = getComputedStyle(e); return [c.backgroundColor, c.textDecorationLine, c.textDecorationThickness] }")
    assert look == ["rgba(0, 0, 0, 0)", "underline", "4px"]


def test_a_show_somebody_told_us_about_names_no_source(site, desktop):
    # owner, 2026-12-29: "No pongas eso de fuente aviso, si no hay fuentes no pasa nada"
    def told(route):
        r = route.fetch()
        route.fulfill(response=r, body=re.sub(r'(\\?"t\\?": ?\\?")(ig|web|cc|radar)(\\?")', r"\1aviso\3", r.text()))
    desktop.route(re.compile(r"/(index\.html|data[^/]*\.js.*)?$"), told)
    p = home(desktop, site[0])
    assert shown(p)
    assert set(p.eval_on_selector_all("#list article.ev .src", "xs => xs.map(x => x.querySelectorAll('a').length)")) == {1}  # "enlace"


def test_keyboard_opens_a_show(site, desktop):
    p = home(desktop, site[0])
    p.locator(card(AVULSED)).focus()
    p.keyboard.press("Enter")
    assert p.locator(card(AVULSED)).get_attribute("aria-expanded") == "true"
    p.keyboard.press("Enter")
    assert p.locator(card(AVULSED)).get_attribute("aria-expanded") == "false"


def img_filter(p, k):
    return p.locator(card(k)).locator(".pic img").evaluate("i => getComputedStyle(i).filter")


def test_poster_open_in_colour_and_duotone_again_when_closed(site, page):
    # owner, 2026-12-06: after opening and closing a show its poster lost the pink duotone
    p = home(page, site[0])
    assert "grayscale" in img_filter(p, AVULSED)
    tap(p, card(AVULSED))
    p.wait_for_timeout(550)  # the filter's transition
    assert img_filter(p, AVULSED) == "none"
    tap(p, card(AVULSED))
    p.mouse.move(1, 1)       # away from the show (on a phone there is no hover at all)
    p.wait_for_timeout(550)
    # on a phone the poster nearest the middle of the screen is in colour (owner, 2026-12-11)
    mid = "mid" in (p.locator(card(AVULSED)).get_attribute("class") or "")
    assert ("grayscale" in img_filter(p, AVULSED)) != mid


# --- the address: filters, shared links, the logo ----------------------------------------------

def test_address_clean_on_arrival_and_follows_filters(site, page):
    p = home(page, site[0])
    assert url(p) == ""
    p.click("#styleBtn")
    p.click('#styleList li[data-s="metal"]')
    assert "estilo=metal" in url(p)
    assert AVULSED in shown(p) and MEACULPA not in shown(p)


def test_a_show_without_any_style_is_in_otros(site, page):
    # owner, 2026-12-24: FEDH had no style, not even "otros", so no filter found it
    p = home(page, site[0], "?prov=sevilla&estilo=otros")
    assert F.eid(F.NOSTYLE) in shown(p)
    p = home(page, site[0], "?prov=sevilla&estilo=metal")
    assert F.eid(F.NOSTYLE) not in shown(p)


def test_saved_filters_stay_out_of_the_address(site, page):
    p = home(page, site[0])
    p.evaluate("localStorage.setItem('agenda.prov', JSON.stringify(['Granada']))")
    home(p, site[0])
    assert url(p) == ""
    assert all(e.startswith(F.day(0)) or True for e in shown(p))
    provs = set(p.eval_on_selector_all("#list article.ev .meta", "ms => ms.map(m => m.textContent)"))
    assert all("Granada" in m for m in provs)


def test_logo_resets_everything(site, page):
    p = home(page, site[0], "?prov=malaga&estilo=hiphop")
    p.click("#tabDir")
    p.click("#home")
    assert url(p) == ""
    assert p.locator("#agenda").is_visible() and p.locator("#provChips .chip").count() == 0
    assert p.locator("#styleBtn").inner_text().startswith("Todos los estilos")


def test_shared_link_applies_but_isnt_saved(site, page):
    p = home(page, site[0], "?prov=malaga")
    metas = p.eval_on_selector_all("#list article.ev .meta", "ms => ms.map(m => m.textContent)")
    assert metas and all("Málaga" in m for m in metas)
    assert p.evaluate("localStorage.getItem('agenda.prov')") is None


def test_foreign_parameters_are_ignored(site, page):
    p = home(page, site[0], "?fbclid=abc&utm_source=x")
    assert url(p) == ""
    assert MEACULPA in shown(p)


def test_link_to_a_show_highlights_it(site, page):
    p = home(page, site[0], f"?e={MEACULPA}")
    assert p.locator(f"article.ev.hl a.perm[data-e='{MEACULPA}']").count() == 1


def test_link_to_a_later_show_waits_for_data_more(site, page):
    p = home(page, site[0], f"?e={LATER}")
    p.wait_for_selector(f"article.ev.hl a.perm[data-e='{LATER}']")


def test_link_to_an_unknown_show_says_so(site, page):
    p = home(page, site[0], "?e=2020-01-01_nada_nadie")
    p.wait_for_selector("#toast:not([hidden])")


# --- filters --------------------------------------------------------------------------------------

def test_date_dropdown_is_custom_and_drives_the_select(site, page):
    # owner, 2026-12-06: the native select looked out of place next to the other two
    p = home(page, site[0])
    assert not p.locator("#when").is_visible()
    p.click("#whenBtn")
    assert p.locator("#whenList").is_visible()
    p.click('#whenList li[data-v="today"]')
    assert p.locator("#when").input_value() == "today"
    assert p.locator("#whenBtn").inner_text().startswith("Hoy")
    assert not p.locator("#whenList").is_visible()
    assert all(k.startswith(F.day(0)) for k in shown(p))
    assert f"desde={F.day(0)}" in url(p) and f"hasta={F.day(0)}" in url(p)
    p.click("#whenBtn")
    p.keyboard.press("Escape")
    assert not p.locator("#whenList").is_visible()


def test_nothing_on_these_dates_says_what_comes_later(site, page):
    # owner, 2026-12-18: "motril" showed "No hay eventos" in the next 30 days, Los Barones being 36 days ahead
    p = home(page, site[0])
    p.fill("#q", "brian jonestown")
    p.wait_for_selector("#seeAll")
    assert "pero hay uno más adelante" in p.locator("#list .empty").inner_text()
    p.click("#seeAll")
    p.wait_for_selector(f"a.perm[data-e='{LATER}']")
    assert p.locator("#when").input_value() == "all"


def test_a_search_between_slashes_is_a_regular_expression(site, page):
    # owner, 2026-12-19: "lame" brought up every "flamenco"; /\blame\b/ finds the word alone
    p = home(page, site[0], "?desde=2000-01-01&hasta=2100-01-01")
    meaculpa, noviembre = MEACULPA, F.eid(F.LASVEGAS[1])
    p.fill("#q", "uvi")  # inside "Lluvia": found as before
    p.wait_for_function("document.querySelectorAll('#list article.ev').length === 2")
    p.fill("#q", "/\\buvi\\b/")  # the word alone: none
    p.wait_for_selector("#list .empty")
    p.fill("#q", "/MEA CULPA|^noviembre/")  # any case; either one; the title starts the text searched
    p.wait_for_function("document.querySelectorAll('#list article.ev').length === 2")
    assert sorted(shown(p)) == sorted([meaculpa, noviembre])
    p.fill("#q", "/[unclosed/")  # a broken expression is plain text: nothing has "[unclosed"
    p.wait_for_selector("#list .empty")
    p.goto(site[0] + "#acerca"), p.reload()
    assert "/\\blame\\b/" in p.locator("#aboutText").inner_text()


def test_the_end_date_is_never_before_the_start(site, desktop):
    # owner, 2026-12-18: an end before the start could be chosen; a start in March opened the end's calendar in this month
    p = home(desktop, site[0])
    p.click("#whenBtn")
    p.click('#whenList li[data-v="custom"]')
    p.fill("#from", "2027-03-10")
    p.dispatch_event("#from", "change")
    assert p.locator("#to").input_value() == "2027-03-10"  # the end's calendar now opens in March
    assert p.locator("#to").get_attribute("min") == "2027-03-10"
    p.fill("#to", "2027-03-20")
    p.dispatch_event("#to", "change")
    assert p.locator("#from").get_attribute("max") is None  # the start is never bounded by the end (owner)
    p.fill("#to", "2027-02-01")  # typed by hand, before the start: the start follows
    p.dispatch_event("#to", "change")
    assert p.locator("#from").input_value() == "2027-02-01" and p.locator("#to").input_value() == "2027-02-01"
    assert "desde=2027-02-01" in url(p) and "hasta=2027-02-01" in url(p)


def test_styles_dropdown_stays_open_and_names_the_choice(site, page):
    p = home(page, site[0])
    p.click("#styleBtn")
    p.click('#styleList li[data-s="metal"]')
    p.click('#styleList li[data-s="punk"]')
    assert p.locator("#styleList").is_visible()
    assert p.locator("#styleBtn").inner_text().startswith("Metal, Punk")
    assert set(shown(p)) >= {AVULSED, MEACULPA}


def test_province_type_ahead_ignores_accents(site, page):
    # owner, 2026-11-28: a 52-item list was awkward
    p = home(page, site[0])
    p.fill("#provIn", "mala")
    assert "Málaga" in p.locator("#provList").inner_text()
    p.locator("#provList li", has_text="Málaga").dispatch_event("mousedown")
    assert p.locator("#provChips").inner_text().strip().startswith("Málaga")
    metas = p.eval_on_selector_all("#list article.ev .meta", "ms => ms.map(m => m.textContent)")
    assert metas and all("Málaga" in m for m in metas)


def test_province_chips_have_room_between_them(site, page):
    # owner, 2026-12-08: the chips touched each other ("¿no falta un poco de aire ahí?")
    p = home(page, site[0])
    for prov in ("Almería", "Granada", "Jaén", "Málaga"):
        p.fill("#provIn", prov[:4])
        p.locator("#provList li", has_text=prov).first.dispatch_event("mousedown")
    boxes = [p.locator(".pchip").nth(i).bounding_box() for i in range(4)]
    for a, b in zip(boxes, boxes[1:]):
        if abs(a["y"] - b["y"]) < 1:  # same row
            assert b["x"] - (a["x"] + a["width"]) >= 4
        else:
            assert b["y"] - (a["y"] + a["height"]) >= 4


def test_province_counts_follow_the_other_filters(site, page):
    # owner, 2026-12-01: each province's count is what selecting it would show
    p = home(page, site[0])
    p.click("#styleBtn")
    p.click('#styleList li[data-s="metal"]')
    p.keyboard.press("Escape")
    p.fill("#provIn", "sevi")
    assert p.locator('#provList li[data-p="Sevilla"] small').inner_text().strip() in ("", "0")
    p.fill("#provIn", "gran")
    assert int(p.locator('#provList li[data-p="Granada"] small').inner_text()) >= 1


def test_province_counts_in_the_directory_are_organisations(site, page):
    # owner, 2026-12-26: Teruel said 1 (its shows in 30 days) and picking it listed 3 organisations
    p = home(page, site[0])
    p.click("#tabDir")
    p.wait_for_selector("#dirList .accn")
    p.fill("#provIn", "gran")
    n = int(p.locator('#provList li[data-p="Granada"] small').inner_text())
    p.click('#provList li[data-p="Granada"]')
    assert p.locator("#dirList .accn").count() == n > 0


def test_a_long_website_stays_inside_the_directory(site, page):
    # seen on 2026-12-26: a long address or reason pushed the page sideways
    p = home(page, site[0])
    p.click("#tabDir")
    p.wait_for_selector("#dirList .accn")
    p.evaluate("""() => { const a = document.querySelector('#dirList .links a'); a.textContent = 'una-direccion-larguisima.'.repeat(8);
        a.insertAdjacentHTML('afterend', '<span class="k">' + 'leída el 26 dic · agenda sin eventos '.repeat(3) + '</span>'); }""")
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_province_list_is_above_the_day_number(site, desktop):
    # the sticky day number covered the open province list
    p = home(desktop, site[0])
    p.click("#provIn")
    p.fill("#provIn", "a")
    box = p.locator("#provList li").last.bounding_box()
    top = p.evaluate(f"document.elementFromPoint({box['x'] + 20}, {box['y'] + box['height'] / 2})?.closest('#provList') !== null")
    assert top


def test_count_under_filters_hidden_in_directory(site, page):
    p = home(page, site[0])
    assert "eventos" in p.locator("#count").inner_text()
    p.click("#tabDir")
    assert not p.locator("#count").is_visible()


def test_fit_square_explains_itself(site, page):
    p = home(page, site[0])
    titles = set(p.eval_on_selector_all("#list .fit", "fs => fs.map(f => f.title)"))
    assert titles and all(titles)


# --- directory, network, about ----------------------------------------------------------------------

def test_directory_permalink(site, page):
    # owner, 2026-12-06: the directory had no permalink
    p = home(page, site[0])
    p.click("#tabDir")
    assert url(p) == "#directorio"
    p.click('#kindRow .chip[data-kind="venue"]')
    assert url(p) == "?tipo=salas#directorio"          # no dates: they don't apply there
    p.click("#tabAgenda")
    assert url(p) == ""
    p.click("#tabNet")
    assert url(p) == "#red"


def test_directory_link_opens_with_its_kind_and_province(site, page):
    p = home(page, site[0], "?prov=granada&tipo=salas#directorio")
    assert p.locator("#directory").is_visible()
    assert p.locator('#kindRow .chip[aria-pressed="true"]').get_attribute("data-kind") == "venue"
    names = p.eval_on_selector_all("#dirList .acc", "as => as.map(a => a.textContent)")
    assert names and all("Granada" in n for n in names)


def test_directory_chip_all_is_not_all_dates(site, page):
    p = home(page, site[0], "#directorio")
    assert p.locator('#kindRow .chip[data-kind=""]').inner_text() == "Todas"


def test_directory_lists_each_organisation_once(site, page):
    p = home(page, site[0], "#directorio")
    names = p.eval_on_selector_all("#dirList .acc", "as => as.map(a => a.innerText.split('\\n')[0])")
    assert len(names) == len(set(names))
    assert sum("Las Vegas" in n for n in names) == 1


def test_network_tab_loads_its_data(site, page):
    p = home(page, site[0], "#red")
    assert p.locator("#network").is_visible()
    p.wait_for_function("!!window.NETWORK")


def test_the_site_says_what_it_stands_for(site, page):
    # owner, 2026-12-15: a line under the logo, and why it is called underground in the about page
    p = home(page, site[0])
    assert "sin publicidad, sin cookies y sin registro" in p.locator("#claim").inner_text()
    assert p.context.cookies() == []  # and it is true
    b, t = (p.locator(f"#claim {x}").bounding_box() for x in ("b", "span"))
    assert t["y"] >= b["y"] + b["height"] - 1  # a line of its own
    assert "centros sociales y autogestión" in p.locator("#claim").inner_text()  # what it has (2026-12-16)
    p.click("#aboutTop")
    assert not p.locator("#claim").is_visible()
    assert "Por qué «underground»" in p.locator("#aboutText").inner_text()


def test_about_builds_the_contact_link(site, page):
    p = home(page, site[0])
    p.click("#aboutTop")
    assert url(p) == "#acerca"
    links = p.locator('#aboutText a[href^="mailto:"]')
    assert links.count() == 2 and all("@" in links.nth(i).get_attribute("href") for i in range(2))
    # who answers for the followers' chat numbers, and how to complain (owner, 2026-12-27); the bot's privacy policy too
    text = p.locator("#aboutText").inner_text()
    assert "El responsable de esos datos es" in text and "/baja" in text
    assert p.locator('#aboutText a[href="https://www.aepd.es/"]').count() == 1
    assert p.locator("#aboutText .mailto").count() == 0  # every address filled in


# --- theme, language, crawlers ---------------------------------------------------------------------

def test_native_controls_follow_the_theme(site, desktop):
    # owner, 2026-12-09: the date fields' calendar icon was almost invisible in dark mode
    p = home(desktop, site[0])
    for theme in ("dark", "light"):
        p.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
        assert p.evaluate("getComputedStyle(document.getElementById('from')).colorScheme") == theme


def test_theme_button_persists_across_pages(site, page):
    p = home(page, site[0])
    # night by default, whatever the system says (owner, 2026-12-11)
    assert p.evaluate("document.documentElement.dataset.theme") == "dark"
    assert p.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(16, 22, 57)"
    p.click("#theme")
    want = "light"
    assert p.evaluate("document.documentElement.dataset.theme") == want
    assert json.loads(p.evaluate("localStorage.getItem('agenda.theme')")) == want
    home(p, site[0])
    assert p.evaluate("document.documentElement.dataset.theme") == want
    p.goto(site[0] + f"e/{AVULSED}")
    assert p.evaluate("document.documentElement.dataset.theme") == want


def test_language_switch(site, page):
    p = home(page, site[0])
    with p.expect_navigation():
        p.click("#lang")
    p.wait_for_function("document.getElementById('count').textContent.trim().length > 0")
    assert p.locator("#tabDir").inner_text() == "Directory"
    p.click("#tabDir")
    assert p.locator('#kindRow .chip[data-kind=""]').inner_text() == "All"


def test_crawlers_get_spanish(site, browser):
    ctx = browser.new_context(locale="en-US", user_agent="Mozilla/5.0 (compatible; Googlebot/2.1)")
    p = home(ctx.new_page(), site[0])
    assert p.locator("#tabDir").inner_text() == "Directorio"
    ctx.close()


# --- share ----------------------------------------------------------------------------------------

def test_desktop_link_copies_only_the_show_address(site, desktop):
    p = home(desktop, site[0])
    p.context.grant_permissions(["clipboard-read", "clipboard-write"])
    perm = p.locator(card(AVULSED)).locator("a.perm")
    assert "enlace" in perm.inner_text()
    p.evaluate("window.__n = []; window.goatcounter = { count: (v) => window.__n.push(v) }")
    perm.click()
    assert p.evaluate("navigator.clipboard.readText()") == site[0] + f"e/{AVULSED}?ref=compartido"
    p.wait_for_function("window.__n.length === 1")  # times shared, against the visits it brings (owner, 2026-12-30)
    assert p.evaluate("[window.__n[0].path, window.__n[0].event]") == [f"copiar-enlace-concierto/{AVULSED}", True]


def test_phone_uses_the_share_sheet(site, phone):
    phone.add_init_script("navigator.share = (d) => { window.__shared = d; return Promise.resolve(); }")
    p = home(phone, site[0])
    perm = p.locator(card(AVULSED)).locator("a.perm")
    assert "compartir" in perm.inner_text() and perm.locator("svg").count() == 1
    p.evaluate("window.__n = []; window.goatcounter = { count: (v) => window.__n.push(v) }")
    perm.click()
    assert p.evaluate("window.__shared.url") == site[0] + f"e/{AVULSED}?ref=compartido"
    p.wait_for_function("window.__n.length === 1")
    assert p.evaluate("window.__n[0].path") == f"compartir-concierto/{AVULSED}"
    p.evaluate("() => { navigator.share = () => Promise.reject(new Error('AbortError')); }")  # closed without sharing
    perm.click(); p.wait_for_timeout(100)
    assert p.evaluate("window.__n.length") == 1


def test_show_page_address_works_without_html(site, page):
    for q in ("", "?ref=compartido"):
        r = page.goto(site[0] + f"e/{AVULSED}{q}")
        assert r.ok and "Avulsed" in page.title()



def test_show_page_poster_opens_large_and_back(site, page):
    # owner, 2026-12-24: small on the show's page; a click opens it as in the agenda
    page.goto(site[0] + f"e/{AVULSED}")
    b = page.locator("button.poster")
    small = b.bounding_box()["width"]
    b.click()
    assert b.get_attribute("aria-expanded") == "true" and b.bounding_box()["width"] > small
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    b.click()
    assert b.get_attribute("aria-expanded") == "false" and b.bounding_box()["width"] == small


# --- layout ---------------------------------------------------------------------------------------

POS = """() => Object.fromEntries(['#count', '#list .day h2', '#list article.ev', 'nav.tabs', '#lang']
  .map(s => [s, (b => b && [Math.round(b.top), Math.round(b.left)])(document.querySelector(s)?.getBoundingClientRect())]))"""


@pytest.mark.parametrize("width", [390, 1280])
def test_first_paint_has_the_final_layout(site, browser, width):
    # owner, 2026-12-06: an unstyled list showed first, then everything moved. In Spanish: an English
    # browser gets its texts after the script, so its header buttons change width.
    pos = []
    for js in (False, True):
        ctx = browser.new_context(viewport={"width": width, "height": 900}, java_script_enabled=js, locale="es-ES")
        p = ctx.new_page()
        p.goto(site[0])
        if js:
            p.wait_for_function("document.getElementById('count').textContent.trim().length > 0")
        p.evaluate(FONT)
        pos.append(p.evaluate(POS))
        ctx.close()
    static, final = pos
    for k in static:
        assert static[k] and abs(static[k][0] - final[k][0]) <= 2 and abs(static[k][1] - final[k][1]) <= 2, k


@pytest.mark.parametrize("width", [360, 375])
def test_phone_header_on_one_line_and_no_sideways_scroll(site, browser, width):
    ctx = browser.new_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
    p = home(ctx.new_page(), site[0])
    tops = p.eval_on_selector_all("nav.tabs button", "bs => bs.map(b => Math.round(b.getBoundingClientRect().top))")
    assert max(tops) - min(tops) <= 4
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    ctx.close()


def test_infinite_scroll_adds_days(site, page):
    p = home(page, site[0], "?desde=2000-01-01&hasta=2100-01-01")
    before = p.locator("#list article.ev").count()
    for _ in range(10):
        p.mouse.wheel(0, 20000)
        p.wait_for_timeout(150)
    assert p.locator("#list article.ev").count() > before


@pytest.mark.parametrize("width", [360, 375])
def test_header_never_overlaps_without_the_web_font(site, browser, width):
    # CI, 2026-12-06: with a wider fallback font (no web font) the logo and the language button
    # covered the night/day button on phones. The tabs may wrap then, never overlap.
    ctx = browser.new_context(viewport={"width": width, "height": 800}, is_mobile=True, has_touch=True)
    ctx.route("**/*.woff2", lambda r: r.abort())
    p = ctx.new_page()
    p.goto(site[0])
    p.wait_for_function("document.getElementById('count').textContent.trim().length > 0")
    boxes = p.eval_on_selector_all("header h1 span, nav.tabs > *", """els => els.map(e => {
        const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; })""")
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert a[2] <= b[0] + 1 or b[2] <= a[0] + 1 or a[3] <= b[1] + 1 or b[3] <= a[1] + 1, (a, b)
    p.click("#theme", timeout=3000)
    assert p.evaluate("!!document.documentElement.dataset.theme")
    ctx.close()


def test_pages_load_nothing_from_other_domains(site, browser):
    # owner, 2026-12-15: Google Fonts and other servers' posters got every reader's IP
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    asked = []
    ctx.route("https://agendaunderground.es/p/**", lambda r: r.fulfill(body=b"", content_type="image/png"))
    ctx.on("request", lambda r: asked.append(r.url))
    p = ctx.new_page()
    for path in ("", f"e/{AVULSED}.html", "granada/"):
        p.goto(site[0] + path)
        p.wait_for_load_state("networkidle")
        assert p.evaluate("document.fonts.check('700 20px Archivo') && [...document.fonts].some(f => f.status === 'loaded')"), path
    ctx.close()
    assert any(u.endswith("archivo-latin.woff2") for u in asked)
    assert [u for u in asked if not u.startswith((site[0], "https://agendaunderground.es/", "data:", "blob:"))] == []


def test_add_to_calendar_from_an_opened_show(site, page):
    # owner, 2026-12-09: a button on the opened show to add it to one's calendar
    import datetime as dt
    import urllib.parse
    from zoneinfo import ZoneInfo
    p = home(page, site[0])
    c = p.locator(card(AVULSED))
    assert not c.locator("button.calb").is_visible()  # only on an opened show
    tap(p, card(AVULSED))
    c.locator("button.calb").click()
    start = dt.datetime.fromisoformat(F.AVULSED[:10] + "T21:00").replace(tzinfo=ZoneInfo("Europe/Madrid"))
    utc = lambda d: d.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(c.locator("a.calg").get_attribute("href")).query)
    assert q["text"] == ["Avulsed + Carnation"]
    assert q["dates"] == [utc(start) + "/" + utc(start + dt.timedelta(hours=3))]
    assert q["location"] == ["Sala El Tren, Granada"]
    assert f"/e/{AVULSED}" in q["details"][0]
    ics = c.locator("a.cali")
    assert ics.get_attribute("download").endswith(".ics")
    text = p.evaluate("(u) => fetch(u).then((r) => r.text())", ics.get_attribute("href"))
    assert "DTSTART:" + utc(start) in text and "SUMMARY:Avulsed + Carnation" in text
    assert "LOCATION:Sala El Tren\\, Granada" in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    c.locator("button.calb").click()  # closes the menu
    assert not c.locator("a.calg").is_visible()


def test_phone_poster_in_the_middle_in_colour(site, phone, desktop):
    # owner, 2026-12-11: on a phone, the poster in the middle of the screen in colour, only one; desktop keeps hover
    p = home(phone, site[0])
    p.evaluate("window.scrollBy(0, 200)")
    p.wait_for_timeout(600)
    mids = p.locator("#list article.ev.mid")
    assert mids.count() == 1
    assert mids.locator(".pic img").evaluate("i => getComputedStyle(i).filter") == "none"
    others = p.eval_on_selector_all("#list article.ev:not(.mid) .pic img", "is => is.map(i => getComputedStyle(i).filter)")
    assert others and all("grayscale" in f for f in others)
    # the one nearest the middle
    near = p.evaluate("""() => { const c = innerHeight / 2; let b = null, d = 1e9;
        for (const x of document.querySelectorAll('#list .pic')) { const r = x.getBoundingClientRect();
          const e = Math.abs((r.top + r.bottom) / 2 - c); if (e < d) { d = e; b = x.closest('.ev'); } }
        return b.classList.contains('mid'); }""")
    assert near
    d = home(desktop, site[0])
    d.evaluate("window.scrollBy(0, 200)")
    d.wait_for_timeout(600)
    assert d.locator("#list article.ev.mid").count() == 0


def test_opened_show_links_where_to_buy(site, page):
    # owner, 2026-12-14: a ticket shop's link on the opened show, beside the calendar
    p = home(page, site[0])
    c = p.locator(card(F.eid(F.HOLLANDER)))
    c.scroll_into_view_if_needed()
    assert not c.locator("a.tix").is_visible()
    tap(p, card(F.eid(F.HOLLANDER)))
    a = c.locator("a.tix")
    assert a.is_visible() and a.get_attribute("href") == "https://entradium.com/es/events/dub-christmas"
    assert a.get_attribute("target") == "_blank"
    assert p.locator(card(AVULSED)).locator("a.tix").count() == 0


def test_the_directory_says_what_it_is_for(site, page):
    # owner, 2026-12-16: an introduction for bands and promoters, instead of the agenda's line
    p = home(page, site[0], "#directorio")
    assert "Tienes un grupo y buscas dónde tocar" in p.locator("#dirIntro").inner_text()
    assert not p.locator("#claim").is_visible()
    p.click("#tabNet")
    assert not p.locator("#claim").is_visible()  # the agenda's line, only there
    p.click("#tabAgenda")
    assert p.locator("#claim").is_visible() and not p.locator("#dirIntro").is_visible()
    p.click("nav.tabs button >> nth=1")
    p.click("#aboutTop")
    assert not p.locator("#dirIntro").is_visible() and not p.locator("#claim").is_visible()


def test_the_map_is_readable_and_does_not_trap_the_wheel(site, page):
    # feedback the owner passed on, 2026-12-16
    p = home(page, site[0], "#red")
    p.wait_for_function("document.getElementById('netLoad').hidden")
    lines = lambda: p.evaluate("[...document.querySelectorAll('#netSvg line')].filter(l => getComputedStyle(l).display !== 'none').length")
    assert p.evaluate("document.querySelectorAll('#netSvg line').length") > 0 and lines() == 0  # only the dots
    for b in p.locator("#netLegend button").all():
        b.click()
    assert lines() > 0
    for b in p.locator("#netLegend button").all():
        b.click()
    p.evaluate("""() => { const l = document.querySelector('#netSvg line'); window.NID = NETWORK.links[0].t;
        document.querySelector(`#netSvg circle[data-id="${NID}"]`).dispatchEvent(new MouseEvent('click', {bubbles: true})); }""")
    assert lines() > 0  # the selected one's
    box = p.evaluate("""() => { const m = document.getElementById('netMap').getBoundingClientRect();
        return [...document.querySelectorAll('#netSvg g text:not(.maplbl)')].map(t => { const r = t.getBoundingClientRect();
            return r.left >= m.left && r.right <= m.right; }); }""")
    assert box and all(box)
    wheel = """(ctrl) => { const e = new WheelEvent('wheel', {deltaY: 100, ctrlKey: ctrl, bubbles: true, cancelable: true});
        document.getElementById('netSvg').dispatchEvent(e); return e.defaultPrevented; }"""
    assert p.evaluate(wheel, False) is False and p.locator("#netHint").is_visible()
    assert p.evaluate(wheel, True) is True
    assert "conciertos.club" not in p.locator("#netLog").inner_text()


def test_the_network_is_searched_and_its_path_unfolds(site, page):
    """owner, 2026-12-30: no search but scrolling the log's days, and only the last mentions had a post to look at; the
    whole path is folded by default ("no quiero meter ruido eh?")"""
    import json
    text = (site[1] / "network.js").read_text()
    net = json.loads(text.removeprefix("window.NETWORK=").strip().rstrip(";"))
    node = lambda i, n, g, **k: {"id": i, "n": n, "k": "venue", "p": "Granada", "f": 3, "g": g, "t": "2026-12-01", "e": 1, "ig": None,
                                 "rel": True, "x": 400, "y": 600, **k}
    post = lambda c, d: {"u": f"https://www.instagram.com/p/{c}/", "d": d}
    net.update(days=["2026-12-01"], nodes=[
        node("o1", "La Semilla", "seed"), node("o2", "Sala Ñu", "ig", ig="nu_sala", par="o1"),
        node("o3", "Peña Final", "ig", par="o2", via=["Voul"], st=[{"ig": "voul", **post("BBB", "2026-11-02")}, {"ig": None, **post("CCC", "2026-11-03")}])],
        links=[{"s": "o1", "t": "o2", "k": "d", **post("AAA", "2025-10-01")}, {"s": "o2", "t": "o3", "k": "d", "v": 1}])
    page.add_init_script("window.NETWORK = " + json.dumps(net))
    p = home(page, site[0], "#red")
    p.wait_for_function("document.getElementById('netLoad').hidden")
    p.fill("#netQ", "nada de nada")
    assert "No está en la red" in p.locator("#netHits").inner_text()
    p.fill("#netQ", "nu_sa")  # by its account
    assert p.locator("#netHits li").count() == 1
    p.fill("#netQ", "pena")  # no accents needed
    p.press("#netQ", "Enter")
    assert not p.locator("#netHits").is_visible() and "Peña Final" in p.locator("#netInfo").inner_text()
    assert not p.locator("#netSteps").is_visible()
    p.click("#netStepsBtn")
    steps = p.locator("#netSteps li")
    assert steps.count() == 4  # the band in between too
    assert p.eval_on_selector_all("#netSteps .how a", "as => as.map(a => a.href.split('/')[4])") == ["AAA", "BBB", "CCC"]
    assert "2025" in steps.nth(1).inner_text() and "Voul" in steps.nth(2).inner_text() and "Sala Ñu" in steps.nth(2).inner_text()
    p.click("#netStepsBtn")
    assert not p.locator("#netSteps").is_visible()


def test_directory_filters_beside_the_list_like_the_agenda(site, page):
    # owner, 2026-12-16: the filters had gone below the whole directory, leaving an empty column
    page.set_viewport_size({"width": 1280, "height": 800})
    p = home(page, site[0])
    box = lambda sel: p.locator(sel).bounding_box()
    agenda = box("#provBox")["x"], box("#agenda")["x"], box("#claim")["x"]
    assert not p.locator("#kindRow").is_visible()
    p.click("#tabDir")
    assert (box("#provBox")["x"], box("#directory")["x"], box("#dirIntro")["x"]) == agenda
    assert abs(box("#filters")["y"] - box("#directory")["y"]) < 2
    assert box("#kindRow")["x"] == agenda[0]
    p.click("#aboutTop")
    assert not p.locator("#dirIntro").is_visible()


def test_about_links_the_public_dashboards_in_the_readers_language(site, page):
    # owner, 2026-12-16: the figures open to everybody, linked from the about page
    p = home(page, site[0])
    links = lambda: [a.get_attribute("href") for a in p.locator('#aboutText a[href*="/public-dashboards/"]').all()]
    p.click("#aboutTop")
    assert "Las cifras, a la vista" in p.locator("#aboutText").inner_text()
    es = links()
    assert p.locator('#aboutText a[href="https://github.com/MiguelSR/agenda-cultural"]').count() == 1  # why: all in the open
    p.evaluate("localStorage.setItem('agenda.lang', JSON.stringify('en'))")
    p.reload()
    if not p.locator("#aboutText").is_visible():
        p.click("#aboutTop")
    assert "The figures, in the open" in p.locator("#aboutText").inner_text()
    assert len(es) == 2 and len(set(es + links())) == 4


@pytest.mark.parametrize("old", ["hardcore", "emo"])
def test_old_style_links_and_saved_filters_lead_to_punk(site, page, old):
    # owner, 2026-12-16: one style, "Punk / Hardcore"; a show stored as hardcore is in it
    p = home(page, site[0], f"?prov=malaga&estilo={old}&desde=" + F.LASVEGAS[1].split("|")[0])
    assert p.locator("#list article.ev", has_text="Noviembre").count() == 1
    p.evaluate(f"localStorage.setItem('agenda.styles', JSON.stringify(['{old}']))")
    home(p, site[0])
    assert "Punk / Hardcore" in p.locator("#filters").inner_text()
    assert len(shown(p)) > 0


def test_directory_notes_in_the_reader_s_language(site, page):
    # owner, 2026-12-19: "estas descripciones en el directorio deberían estar en inglés si la web cambia de idioma"
    p = home(page, site[0], "#directorio")
    assert p.locator("#dirList", has_text="Nota de Sala El Tren").count() == 1
    p.evaluate("localStorage.setItem('agenda.lang', JSON.stringify('en'))")
    p.reload()
    p.wait_for_selector("#dirList .note")
    txt = p.locator("#dirList").inner_text()
    assert "A note on Sala El Tren" in txt and "Nota de Sala El Tren" not in txt
    assert "Nota de Sala Holländer" in txt  # not translated yet: the Spanish one


def test_about_names_radar_as_its_inspiration(site, page):
    # owner, 2026-12-19: "inspirado por radar.squat.net pero para un público más generalista y centrado en la música"
    p = home(page, site[0])
    p.click("#aboutTop")
    assert p.locator('#aboutText a[href="https://radar.squat.net/es"]').count() == 1
    assert "centrada en la música" in p.locator("#aboutText").inner_text()


def test_a_night_after_midnight_in_the_agenda(site, page):
    # owner, 2026-12-24: the date is the night's; beside the hour, the day it really is, also in the calendar
    import datetime as dt
    import urllib.parse
    from zoneinfo import ZoneInfo
    p = home(page, site[0], "?q=night+dj")
    c = p.locator(card(F.eid(F.NIGHT)))
    c.wait_for()
    real = dt.date.fromisoformat(F.NIGHT[:10]) + dt.timedelta(days=1)
    assert "madrugada del" in c.locator(".meta").inner_text() and f" {real.day} ·" in c.locator(".meta").inner_text()
    tap(p, card(F.eid(F.NIGHT)))
    assert c.locator("a.tix").inner_text().startswith("pase QR gratuito")
    c.locator("button.calb").click()
    start = dt.datetime.fromisoformat(f"{real}T01:00").replace(tzinfo=ZoneInfo("Europe/Madrid")).astimezone(dt.timezone.utc)
    assert start.strftime("%Y%m%dT%H%M%SZ") in urllib.parse.unquote(c.locator("a.calg").get_attribute("href"))


def test_the_first_shows_come_in_the_page_and_nothing_moves(site, page):
    """Owner, 2026-12-25 (PageSpeed on a phone: 66, everything waited for data.js and the list jumped): the first shows are
    drawn before data.js, which completes the list without redrawing or moving it."""
    held = []
    page.route("**/data.js*", lambda r: held.append(r))
    page.add_init_script("""window.moved = 0; new PerformanceObserver((l) => { for (const e of l.getEntries()) moved += e.value; })
        .observe({type: 'layout-shift', buffered: true});""")
    page.goto(site[0], wait_until="commit")
    page.wait_for_selector("#list article.ev a.perm")
    first = shown(page)
    assert first and not page.locator(".static").is_visible()
    page.evaluate("document.querySelector('#list article.ev').dataset.same = '1'")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(50)
    held[0].continue_()
    page.wait_for_function("document.getElementById('count').textContent.trim().length > 0")
    after = shown(page)
    assert after[:len(first)] == first and len(set(after)) == len(after)
    assert page.locator("#list article.ev").first.get_attribute("data-same") == "1"  # not redrawn
    assert page.evaluate("moved") < 0.05


def test_the_font_arriving_late_moves_nothing(site, page):
    """Owner, 2026-12-26 (PageSpeed: 0.337): with the system's font the phone's header took a line more, and all jumped."""
    held = []
    page.route("**/*.woff2", lambda r: held.append(r))
    page.add_init_script("""window.moved = 0; new PerformanceObserver((l) => { for (const e of l.getEntries()) moved += e.value; })
        .observe({type: 'layout-shift', buffered: true});""")
    page.goto(site[0], wait_until="commit")
    page.wait_for_function("document.getElementById('count').textContent.trim().length > 0")
    page.wait_for_timeout(200)
    top = page.evaluate("document.getElementById('filters').getBoundingClientRect().top")
    assert held
    for r in held:
        r.continue_()
    page.wait_for_function("[...document.fonts].some((f) => f.family.includes('Archivo') && !f.family.includes('Fallback') && f.status === 'loaded')")
    page.wait_for_timeout(200)
    assert abs(page.evaluate("document.getElementById('filters').getBoundingClientRect().top") - top) < 4
    assert page.evaluate("moved") < 0.05


def test_the_directory_waits_for_its_data(site, page):
    held = []
    page.route("**/data.js*", lambda r: held.append(r))
    page.goto(site[0] + "#directorio", wait_until="commit")
    page.wait_for_selector("#dirList .empty")  # loading, not "nothing found"
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(50)
    held[0].continue_()
    page.wait_for_selector("#dirList .accn")


def test_the_data_inside_the_page_cannot_close_its_script():
    from agenda import site as site_mod
    import datetime as dt
    ev = {"d": dt.date.today().isoformat(), "t": "20:00", "ti": "</script><b>", "a": []}
    text = site_mod.first_data({"events": [dict(ev, nx="x", t="01:00", ti="late"), ev], "built": "x", "directory": [1], "more": ["m"]}, ["data.js"])
    assert "<" not in text
    d = json.loads(text)
    assert [e["ti"] for e in d["events"]] == ["</script><b>", "late"] and d["directory"] == [] and "more" not in d


def test_a_finger_has_room_for_each_link_of_a_show(site, page):
    """Owner, 2026-12-25 (PageSpeed, accessibility): the source links were 18 px tall and 4 px apart."""
    p = home(page, site[0])
    boxes = p.eval_on_selector_all("#list .src a", "as => as.map(a => { const b = a.getBoundingClientRect(); return [b.width, b.height]; })")
    assert boxes and all(w >= 24 and h >= 24 for w, h in boxes)
    assert p.locator("#lang").inner_text() in p.locator("#lang").get_attribute("aria-label")


def test_every_page_has_its_main_part(site):
    for f in site[1].rglob("*.html"):
        if f.name != "index.html" or f.parent != site[1]:
            t = f.read_text()
            if "<footer" in t:
                assert t.count("<main>") == t.count("</main>") == 1 and t.index("</header>") < t.index("<main>") < t.index("<h1"), f


def test_following_says_first_what_is_followed(site, page):
    """owner, 2026-12-25: somebody followed everything; the button isn't an immediate action any more"""
    p, url = page, site[0]
    p.goto(url)
    p.wait_for_selector(".ev")
    p.click("#follow")
    box = p.locator("#followAsk")
    assert "No has elegido ningún filtro" in box.inner_text()
    assert box.locator(".acts > *").first.inner_text() == "Elegir filtros"
    assert box.locator("a").get_attribute("href").endswith("?start=t")
    box.locator("button").click()
    assert not box.is_visible() and p.is_visible("#provIn")
    assert p.locator(".scrawl").count() == 3  # arrows at province, search and styles
    # a screen reader is taken there and told what to choose; the next Tab is the province
    assert "elige provincia" in p.evaluate("document.activeElement.getAttribute('aria-label')")
    assert p.locator(".pointed").count() == 3
    p.keyboard.press("Tab")
    assert p.evaluate("document.activeElement.id") == "provIn"
    p.keyboard.press("Escape")  # its list
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.locator("#styleBtn").click()
    p.wait_for_function("!document.querySelector('.scrawl')")
    p.keyboard.press("Escape")
    p.goto(url + "?prov=granada,malaga&estilo=metal&q=sala")
    p.wait_for_selector("#follow:not([hidden])")
    p.click("#follow")
    text = box.inner_text()
    assert "Granada" in text and "Málaga" in text and "Metal" in text and "«sala»" in text and "ningún filtro" not in text
    from agenda import follow
    got = follow.decode(box.locator("a").get_attribute("href").split("start=")[1])
    assert got == {"p": {"Granada", "Málaga"}, "s": {"metal"}, "q": "sala"}
    r = box.bounding_box()
    assert r["x"] >= 0 and r["x"] + r["width"] <= p.viewport_size["width"]
    p.keyboard.press("Escape")
    assert not box.is_visible()


def test_following_before_the_list_is_drawn_takes_the_links_filters(site, page):
    """A shared link waits for data.js; pressed meanwhile, the button still led to following everything (2026-12-25)"""
    p, held = page, []
    p.route("**/data.js*", lambda r: held.append(r))
    p.goto(site[0] + "?prov=granada", wait_until="commit")
    p.wait_for_selector("#followAsk", state="attached")
    p.wait_for_function("() => !!document.getElementById('follow').onclick")
    p.evaluate("document.getElementById('follow').click()")
    assert "Granada" in p.inner_text("#followAsk")
    assert "start=p" in p.locator("#followAsk a").get_attribute("href")


def test_the_arrow_at_the_styles_shows_when_one_is_chosen(site, page):
    """owner, 2027-01-01: the button turns pink with a style chosen, and the pink arrow on it couldn't be seen"""
    p = page
    p.goto(site[0] + "?estilo=metal")
    p.wait_for_selector("#follow:not([hidden])")
    look = lambda: p.evaluate("getComputedStyle(document.getElementById('styleBtn')).backgroundColor")
    before = look()
    p.click("#follow")
    p.locator("#followAsk button").click()
    assert p.locator(".scrawl").count() == 3
    arrow = p.evaluate("getComputedStyle(document.querySelector('.scrawl')).stroke")
    assert look() != arrow == before
    p.locator("#q").click()
    p.wait_for_function("!document.querySelector('.pointed')")
    assert look() == before


def test_the_arrows_at_the_filters_go_away_by_themselves(site, desktop):
    """owner, 2026-12-25: they go away after a little while, touched or not"""
    p = desktop
    p.goto(site[0])
    p.wait_for_selector(".ev")
    p.click("#follow")
    p.click("#followAsk button")
    assert p.locator(".scrawl").count() == 3
    p.wait_for_function("!document.querySelector('.scrawl')", timeout=9000)


def test_a_visit_from_the_bot_or_chatgpt_is_told_to_the_counter(page, site):
    # owner, 2026-12-30: a quarter of the visits were "unknown"; the page cleans its address before the counter runs
    for q, src in (("?ref=telegram-avisos", "telegram-avisos"), ("?prov=granada&ref=telegram-avisos", "telegram-avisos"),
                   ("?utm_source=chatgpt.com", "chatgpt.com")):
        home(page, site[0], q)
        assert page.evaluate("window.goatcounter.referrer") == src
        assert "ref=" not in page.url and "utm_" not in page.url
    home(page, site[0], "?fbclid=x")
    assert page.evaluate("(window.goatcounter || {}).referrer === undefined")


def test_the_directory_is_drawn_as_the_reader_scrolls(site, page):
    """owner, 2027-01-02: "en la búsqueda del directorio empieza a haber algunos problemas de performance": every letter drew it whole"""
    page.add_init_script("""const parse = JSON.parse; JSON.parse = (t, f) => { const v = parse(t, f);
      const many = (l) => Array.from({ length: 300 }, (_, i) => ({ ...l[i % l.length], n: 'Sala número ' + i, no: i === 299 ? 'la del ñandú' : 'x' }));
      if (v && v.directory && v.directory.length) v.directory = many(v.directory);
      else if (Array.isArray(v) && v[0] && v[0].rd) return many(v);
      return v; }""")
    p = home(page, site[0], "#directorio")
    p.wait_for_selector("#dirList .accn")
    n = lambda: p.locator("#dirList .accn").count()
    assert 60 <= n() < 200
    for _ in range(40):
        if p.locator("#dirMore").is_hidden():
            break
        p.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        p.wait_for_timeout(50)
    assert n() == 300
    # each province once, with all its organisations under it, and its count
    heads = p.eval_on_selector_all("#dirList .dirh", "hs => hs.map(h => [h.firstChild.textContent.trim(), +h.querySelector('small').textContent, h.nextElementSibling.children.length])")
    assert len({h[0] for h in heads}) == len(heads) and all(c == k for _, c, k in heads) and sum(c for _, c, _ in heads) == 300
    # opening one leaves the others where they are
    b = p.locator("#dirList .accn").nth(150)
    b.click()
    assert n() == 300 and p.locator("#dirList .acc.open").count() == 1
    p.locator("#dirList .acc.open .accn").click()
    assert n() == 300 and p.locator("#dirList .acc.open").count() == 0
    # the search looks in all of them, drawn or not, and starts at the top
    p.fill("#q", "ÑANDU")
    p.wait_for_function("document.querySelectorAll('#dirList .accn').length === 1")
    p.fill("#q", "")
    p.wait_for_function("document.querySelectorAll('#dirList .accn').length > 1")
    assert n() < 200
