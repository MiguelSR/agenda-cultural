"""Where to buy tickets (owner, 2026-12-14): the shop's own link, never a referral one."""
import json

from agenda import cc, db, pages, tickets

EV = {"title": "Buio Omega Fest", "artists": ["Gruesome Stuff Relish", "Cannibal Ferox"]}


def test_referral_links_are_unwrapped_or_dropped():
    # conciertos.club's Fever buttons go through an affiliate redirector: the target, without it
    assert tickets.clean("https://fever.pxf.io/c/3875474/1928078/16345?u=https%3A%2F%2Ffeverup.com%2Fm%2F809215") \
        == "https://feverup.com/m/809215"
    assert tickets.clean("https://entradium.com/es/events/x?ref=abc&utm_source=ig&aff=7&lang=es") \
        == "https://entradium.com/es/events/x?lang=es"
    assert tickets.clean("https://ticketmaster-es.tm7508.net/c/3875474/427744/7508?u=https%3A%2F%2Fwww.ticketmaster.es"
                         "%2Fevent%2Fandre-rieu-entradas%2F811553694") == "https://www.ticketmaster.es/event/andre-rieu-entradas/811553694"
    assert tickets.clean("https://ticketmaster.evyy.net/c/1/2/3") is None  # an affiliate link with no target
    assert tickets.clean("https://www.viagogo.es/Entradas/x") is None  # resale


def test_a_show_page_link_to_a_shop_or_its_buy_button():
    page = ('<a href="https://instagram.com/sala">IG</a><a href="https://entradium.com/es/events/otra-cosa">Ver</a>'
            '<a href="https://entradium.com/es/events/buio-omega-gruesome-stuff-relish?ref=sala">Entradas</a>')
    assert tickets.from_page(page, "https://sala.es/e/buio", EV) == \
        "https://entradium.com/es/events/buio-omega-gruesome-stuff-relish"  # the one naming the show
    assert tickets.from_page('<a href="https://sala.es/tienda/producto/42">Comprar entradas</a>',
                             "https://sala.es/e/buio", EV) == "https://sala.es/tienda/producto/42"
    assert tickets.from_page('<a href="https://entradium.com/">Entradium</a>', "https://sala.es/e", EV) is None
    # a page not known to show one show: only a link naming it
    assert tickets.from_page('<a href="https://dice.fm/event/abc-otra">Tickets</a>', "https://s.es/e", EV, True) is None
    # Planta Baja's menu "Taquilla" is its staff's back office, not a shop (owner, 2026-12-14)
    assert tickets.from_page('<a href="https://plantabaja.club/wp-admin/">Taquilla</a>',
                             "https://plantabaja.club/buio-19-12-26/", EV) is None
    # the menu's general shop beside the show's own button (Lennon's Club)
    assert tickets.from_page('<a href="/tienda/">COMPRAR ENTRADAS</a><a href="/product/hola-2027/">Comprar entradas'
                             ' anticipadas</a>', "https://lennonsclub.com/hola-2027-31-de-diciembre/",
                             {"title": "DISPËL", "artists": ["DISPËL"]}) == "https://lennonsclub.com/product/hola-2027/"
    # a shop's product page sells its own show (Quintessence Metal Club's ticket shop)
    shop = "https://www.quintessencemetalclub.es/product/24544870/13-02-2027-extreme-lobotomy-party-vol-v"
    assert tickets.from_page('<button>Añadir al carrito</button>', shop, EV) == shop
    assert tickets.from_page('<button>Añadir al carrito</button>', shop, EV, True) is None
    assert tickets.clean("https://sala.es/mi-cuenta/") is None and tickets.clean("https://sala.es/carrito") is None


def test_caption_link_and_the_best_source():
    assert tickets.from_text("Entradas: https://entradium.com/es/events/buio-omega. Link en bio", EV) == \
        "https://entradium.com/es/events/buio-omega"
    assert tickets.from_text("link en bio", EV) is None
    srcs = [{"type": "cc", "url": "c", "tickets": "https://entradas.conciertos.club/es/events/x"},
            {"type": "web", "url": "u25", "account": "Union 25", "tickets": "https://entradium.com/a"},
            {"type": "web", "url": "s", "account": "Sala Riff", "tickets": ""},
            {"type": "web", "url": "v", "account": "Sala Riff", "tickets": "https://dice.fm/event/b"}]
    assert tickets.best(srcs) == "https://dice.fm/event/b"
    assert tickets.best(srcs[:2]) == "https://entradium.com/a"
    assert tickets.best(srcs[:1]) == "https://entradas.conciertos.club/es/events/x"


def test_conciertos_club_button_and_a_later_read_of_a_known_source(con):
    li = ('<li itemscope itemtype="http://schema.org/MusicEvent"><meta itemprop="startDate" content="2027-01-02T20:30">'
          '<a class="nombre" href="/conciertos/1-le-gatto">Le Gatto Swing Band</a>'
          '<span itemprop="location"><meta itemprop="name" content="JJ Taberna"></span>'
          '<span class="precio_wrap"><span class="precio">9&euro;</span> <a class="comprarentradas" '
          'href="https://fever.pxf.io/c/1/2/3?u=https%3A%2F%2Ffeverup.com%2Fm%2F9">Comprar&nbsp;entradas</a></span></li>')
    evs, _ = cc.parse(f"<ul>{li}</ul>", "Granada", "https://www.conciertosengranada.es")
    assert evs and evs[0]["tickets"] == "https://feverup.com/m/9"
    ev = {"key": "2027-01-02|jjtaberna|legatto", "date": "2027-01-02", "title": "Le Gatto", "artists": ["Le Gatto"],
          "venue": "JJ Taberna", "province": "Granada"}
    db.upsert_event(con, ev, {"type": "web", "url": "https://tabernajj.es/e/1", "account": "JJ Taberna"})
    db.upsert_event(con, ev, {"type": "web", "url": "https://tabernajj.es/e/1", "account": "JJ Taberna",
                              "tickets": "https://entradium.com/events/le-gatto"})
    srcs = json.loads(con.execute("SELECT sources FROM events").fetchone()[0])
    assert len(srcs) == 1 and srcs[0]["tickets"] == "https://entradium.com/events/le-gatto"


def test_offer_url_is_the_ticket_shop():
    r = dict(key="2027-01-23|riff|gruesome", date="2027-01-23", time="20:00", title="Buio Omega Fest",
             artists="[]", venue="Sala Riff", city="Armilla", province="Granada", price=None, description=None,
             image_url=None, sources=json.dumps([{"type": "web", "url": "https://sala.es/e",
                                                  "tickets": "https://entradium.com/es/events/buio"}]))
    assert pages.event_ld(r)["offers"] == {"@type": "Offer", "url": "https://entradium.com/es/events/buio", "priceCurrency": "EUR"}
    assert pages.event_ld({**r, "price": "16 €"})["offers"]["url"] == "https://entradium.com/es/events/buio"


def test_a_free_show_has_nothing_to_buy():
    """Free shows linked to "comprar entradas" (owner, 2026-12-15): only a shop's page to book one stays."""
    best = lambda url, price: tickets.best([{"type": "web", "url": "https://s.es", "tickets": url}], price)
    page, shop = "https://plantabaja.club/reyerta/", "https://entradium.com/es/events/stereolikes"
    for p in ("gratis", "Entrada libre", "0 €", "gratis con invitación", "Entrada libre hasta completar aforo"):
        assert best(page, p) is None and best(shop, p) == shop, p
        assert best("https://mobydickclub.seetickets.com/venue/moby-dick-club/23991", p) is None
    for p in (None, "", "12 €", "14 € (con copa; entrada libre hasta las 00:30)", "Entrada libre hasta 00:30",
              "gratis socios / 5 €"):
        assert best(page, p) == page, p
    assert best("https://union25.org/concierto-gratuito", None) is None
    r = dict(key="2027-01-23|riff|gruesome", date="2027-01-23", time="20:00", title="Gruesome", artists="[]",
             venue="Sala Riff", city="Armilla", province="Granada", price="gratis", description=None, genres="[]",
             tags="[]", image_url=None, updated_at=0,
             sources=json.dumps([{"type": "web", "url": "https://s.es", "tickets": shop}]))
    assert "Reservar entrada gratis" in pages._show_page(r, [], "2026-12-15")
    assert "Comprar entradas" in pages._show_page({**r, "price": "5 €"}, [], "2026-12-15")


def test_an_agenda_named_after_a_year_moves_to_the_next_one():
    """Quintessence's 'calendario-2026' gives way to 'calendario-2027' once its menu links it (owner, 2026-12-14)."""
    from agenda import venues
    a = "https://www.quintessencemetalclub.es/calendario-2026"
    menu = '<a href="/calendario-2026">Calendario 2026</a><a href="/eventos-2025">Eventos 2025</a>'
    assert venues.next_year_agenda(a, [(menu, a)]) is None
    menu += '<a href="https://quintessencemetalclub.es/calendario-2027">Calendario 2027</a>'
    assert venues.next_year_agenda(a, [(menu, a)]) == "https://quintessencemetalclub.es/calendario-2027"
    assert venues.next_year_agenda("https://es.in-edit.org/programacion-2026/",
                                   [('<a href="/programacion-2027/">2027</a>', "https://es.in-edit.org/")]) \
        == "https://es.in-edit.org/programacion-2027/"
    assert venues.next_year_agenda("https://sala.es/agenda/", [(menu, "https://sala.es/")]) is None


def test_a_show_without_any_place_still_names_its_location():
    """Search Console flagged location.name null (Drunk-O-Rama's Record Hop, no venue, town or province)."""
    r = {"key": "2026-12-26||tvdanger", "title": "Record Hop", "artists": "[]", "venue": "", "city": "",
         "province": "", "date": "2026-12-26", "time": None, "image_url": None, "price": "", "sources": "[]",
         "genres": "[]", "description": "", "tags": "[]"}
    assert pages.event_ld(r)["location"]["name"] == "España"


def test_a_free_pass_for_some_hours_is_not_free():
    # owner, 2026-12-16: World Groove at Marula, 'FREE PASS de 22.30h a 23h', 10 €
    assert not tickets.is_free("gratis de 22:30 a 23:00") and not tickets.is_free("gratis de 22.30h a 23h")
    assert tickets.is_free("gratis") and tickets.is_free("entrada libre")


def test_a_free_pass_is_not_called_the_ticket():
    # PUBLÏC CLUB (2026-12-24): its Eventbrite link is a pass for 00:00 to 00:30; later one pays at the door
    u = "https://www.eventbrite.com/e/entradas-long-play-david-longoria-y-sfhir-pase-gratuito-2006350275684"
    assert tickets.is_pass(u) and not tickets.is_pass("https://www.eventbrite.com/e/entradas-long-play-1")
    r = dict(key="2027-01-09|public|x", date="2027-01-09", time="23:59", title="Long Play", artists="[]", venue="PUBLÏC CLUB",
             city="Oviedo", province="Asturias", price="10 €; gratis de 00:00 a 00:30 con QR", description=None, genres="[]", tags="[]",
             image_url=None, updated_at=0, sources=json.dumps([{"type": "web", "url": "https://p.es/x", "tickets": u}]))
    page = pages._show_page(r, [], "2026-12-24")
    assert "Pase QR gratuito" in page and "Comprar entradas" not in page
    assert pages.event_ld(r)["offers"]["url"] == "https://p.es/x" and pages.event_ld(r)["offers"]["price"] == "10"


def test_the_address_a_caption_gives_for_tickets_without_https():
    """Owner, 2027-01-01: Manguales' posts say "ENTRADAS: MANGUAL.ES" and none of its shows had the button."""
    t = lambda c: tickets.from_text(c, EV)
    assert t("20 € socios\n\n🌐 ENTRADAS: MANGUAL.ES\n\nOrganiza: M.") == "https://mangual.es"
    assert t("🎟️ TICKETS & INFO: DRUMSOFWAR.COM") == "https://drumsofwar.com"
    assert t("🎟️ Entradas disponibles en:\nwww.drumsofwar.com/es") == "https://www.drumsofwar.com/es"
    assert t("Entradas: https://entradium.com/es/events/x y en mangual.es") == "https://entradium.com/es/events/x"
    for no in ("Entradas en entradium.com", "Entradas en el enlace de la bio", "Entradas: reservas@gmail.com", "Entradas: @mangual.es",
               "Entradas: instagram.com/mangual", "Entradas en taquilla. Sala x.y", "https://mangual.es"):
        assert t(no) is None, no
    web = {"type": "web", "url": "a", "tickets": "https://mangual.es"}
    shop = {"type": "ig", "url": "b", "tickets": "https://shop.weeztix.com/b2/tickets?event=45"}
    assert tickets.best([web, shop]) == shop["tickets"] and tickets.best([web]) == web["tickets"]  # a front page, the last resort


def test_a_captions_address_that_doesnt_open_is_no_link(con, monkeypatch):
    import datetime as dt
    day = (dt.date.today() + dt.timedelta(9)).isoformat()
    for i, site in enumerate(("mangual.es", "misspelt.es")):
        con.execute("INSERT INTO posts(shortcode, username, caption, taken_at) VALUES (?,?,?,0)", (f"P{i}", "m", f"ENTRADAS: {site.upper()}"))
        # looked at before, with the old rules
        db.upsert_event(con, {"key": f"{day}|sala{i}|banda{i}", "date": day, "title": f"Banda{i}", "artists": [f"Banda{i}"], "venue": f"Sala {i}", "province": "Madrid", "fit": 3},
                        {"type": "ig", "url": f"https://www.instagram.com/p/P{i}/", "account": "m", "tickets": ""})
    monkeypatch.setattr(tickets, "_answers", lambda u: u if "mangual" in u else None)
    tickets.fill(con, log=lambda *a: None)
    got = {r["title"]: tickets.best(r["sources"]) for r in con.execute("SELECT title, sources FROM events WHERE date=?", (day,))}
    assert got == {"Banda0": "https://mangual.es", "Banda1": None}


def test_an_affiliates_short_link_becomes_the_shops_own(con, monkeypatch):
    """Owner, 2027-01-02: union25's tidd.ly links paid it a commission."""
    import datetime as dt
    day = (dt.date.today() + dt.timedelta(9)).isoformat()
    for x in ("good", "down", "gone"):
        db.upsert_event(con, {"key": f"{day}|sala{x}|{x}", "date": day, "title": x, "artists": [x], "venue": f"Sala {x}", "province": "Madrid", "fit": 2},
                        {"type": "web", "url": f"https://union25.org/{x}", "account": "Union 25", "tickets": f"https://tidd.ly/{x}"})
    awin = "https://www.awin1.com/cread.php?awinmid=1&awinaffid=2&ued=https%3A%2F%2Fwww.elcorteingles.es%2Fentradas%2Fx%2F&platform=sl"
    monkeypatch.setattr(tickets, "_leads_to", lambda u: {"good": awin, "down": None, "gone": ""}[u.rsplit("/", 1)[-1]])
    assert tickets.unshorten(con, log=lambda *a: None) == 1
    srcs = {r["title"]: r["sources"] for r in con.execute("SELECT title, sources FROM events WHERE date=?", (day,))}
    assert {t: tickets.best(s) for t, s in srcs.items()} == {"good": "https://www.elcorteingles.es/entradas/x/", "down": None, "gone": None}
    assert "tidd.ly/down" in srcs["down"] and "tidd.ly" not in srcs["gone"]  # no answer: asked again another day
