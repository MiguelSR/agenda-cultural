"""Pure helpers: search-result lengths, show page titles, schema.org, listings, subgenres, Instagram."""
import datetime as dt
import json
import re

from agenda import ig, listings, pages, site, subgenres


def row(**kw):
    r = dict(key="2026-12-06|eltren|avulsed", date="2026-12-06", time="21:00", title="Avulsed + Carnation",
             artists='["Avulsed", "Carnation"]', venue="El Tren", city="Granada", province="Granada", price=None,
             description=None, image_url=None, sources="[]")
    r.update(kw)
    return r


def test_meta_description_is_cut_at_a_word():
    s = "palabra " * 40
    out = pages.short(s)
    assert len(out) <= 158 and out.endswith("…") and not out.endswith(" …")
    assert pages.short("corto") == "corto"


def test_show_page_title_has_bill_venue_town_and_date():
    # owner, 2026-12-06
    assert pages.page_title(row(), "Avulsed + Carnation + Fleshcrawl") == \
        "Avulsed + Carnation + Fleshcrawl en El Tren, Granada · 6 dic 2026"
    # the venue already in the title is not repeated
    assert pages.page_title(row(venue="Movistar Arena", city="Madrid", province="Madrid"),
                            "Malmö 040 en Movistar Arena") == "Malmö 040 en Movistar Arena en Madrid · 6 dic 2026"


def test_offers_parse_only_what_the_price_says():
    off = lambda p: pages._offer(row(price=p), "https://x")
    assert off("15 €")["price"] == "15"
    assert off("16,50€")["price"] == "16.50"
    assert off("Desde 38,99 €")["price"] == "38.99"
    assert off("Gratis")["price"] == "0"
    assert off("Entradas agotadas")["availability"] == "https://schema.org/SoldOut"
    assert off(None) is None and off("taquilla") is None  # never invented


def test_event_ld_times_end_and_fallback_image():
    ld = pages.event_ld(row())
    assert ld["startDate"] == "2026-12-06T21:00+01:00"   # Madrid's offset
    assert ld["endDate"] == "2026-12-07T00:00+01:00"     # estimate: start + 3 h
    assert ld["image"] == ["https://agendaunderground.es/og-noche.png"]
    assert ld["organizer"]["name"] == "El Tren"          # no organisers known: the venue hosts it
    assert [p["name"] for p in ld["performer"]] == ["Avulsed", "Carnation"]
    assert ld["description"].startswith("Concierto: Avulsed + Carnation en El Tren")   # Search Console, 2026-12-07
    assert pages.event_ld(row(description="Death metal."))["description"] == "Death metal."
    no_time = pages.event_ld(row(time=None))
    assert no_time["startDate"] == no_time["endDate"] == "2026-12-06"
    summer = pages.event_ld(row(date="2026-07-01", key="2026-07-01|x|y"))
    assert summer["startDate"].endswith("+02:00")


def test_offer_url_is_never_conciertos_club():
    ld = pages.event_ld(row(price="10 €", sources='[{"type": "cc", "url": "https://conciertos.club/x"},'
                                                   ' {"type": "web", "url": "https://sala.es/e"}]'))
    assert ld["offers"]["url"] == "https://sala.es/e"


def test_static_block_uses_the_lists_markup():
    today = dt.date.today().isoformat()
    evs = [{"k": f"{today}_sala_banda", "d": today, "t": "21:00", "ti": "Banda <b>", "a": [], "v": "Sala",
            "c": "Granada", "p": "Granada", "f": 2}]
    html = site.static_block(evs)
    assert '<section class="day">' in html and '<article class="ev">' in html
    assert f'href="e/{today}_sala_banda"' in html and "Banda &lt;b&gt;" in html   # escaped
    assert "Próximos conciertos independientes y underground" in html               # owner's heading
    assert html.index('<section class="day">') < html.index("Próximos conciertos")   # after the days
    assert 'href="granada/"' in html


def test_listing_countdowns_dont_change_chunks():
    page = "<div>{}</div>" + "".join(f"<p>Concierto {i} en Sala {i}</p>" for i in range(800))
    a = listings.chunks(listings.listing_text(page.format("⏳ Faltan 12 días")))
    b = listings.chunks(listings.listing_text(page.format("⏳ Faltan 11 días")))
    assert a == b and len(a) > 1


def test_listing_new_show_changes_one_chunk():
    lines = [f"<p>Concierto {i} en Sala {i}</p>" for i in range(1500)]
    a = listings.chunks(listings.listing_text("".join(lines)))
    lines.insert(700, "<p>Concierto nuevo</p>")
    b = listings.chunks(listings.listing_text("".join(lines)))
    assert len(set(b) - set(a)) <= 2


def test_subgenres_from_text_not_from_names():
    assert "grindcore" in subgenres.find("Noche de grindcore y crust")
    r = {"title": "Doom", "artists": '["Doom"]', "description": "", "tags": None, "venue": "Sala", "sources": "[]"}
    assert "doom" not in " ".join(subgenres.of_event(r))   # a band called Doom isn't the subgenre
    cc = {"title": "X", "artists": "[]", "description": "Jazz/Swing", "tags": None, "venue": "",
          "sources": '[{"type": "cc", "url": "u"}]'}
    assert subgenres.of_event(cc) == []                      # conciertos.club's description is its category
    assert not any(k in ("trap", "reggaeton") for k in subgenres.find("trap y reggaeton"))


def test_instagram_post_time_and_mentions():
    # post time = (pk >> 23) + 1314220021721 ms
    assert ig.post_time(1 << 23) == (1 + 1314220021721) / 1000
    assert ig.mentions("con @Hellions_hmfc y @slowlywepromote. y @hellions_hmfc") == ["hellions_hmfc", "slowlywepromote"]


def test_collab_post_authors_count_as_mentions():
    # owner, 2026-12-07: Cavernal Producciones' collab posts on VOUL's profile had no @mention
    node = {"user": {"username": "CavernalProducciones"}, "coauthor_producers": [{"username": "voul_official"},
                                                                                {"username": "casajuglar"}]}
    assert ig.authors(node, "voul_official") == ["cavernalproducciones", "casajuglar"]
    assert ig.authors({"user": {"username": "voul_official"}}, "voul_official") == []


def test_organizer_outside_the_directory_has_its_website(con):
    # owner, 2026-12-07: Cadillac Solitario (fit 1, not in the directory) organizer without url
    from agenda import hubs
    today = dt.date.today().isoformat()
    con.execute("INSERT INTO events(key, date, title, artists, venue, city, province, fit, sources) VALUES"
                " ('k', ?, 'Hijos del Invierno', '[\"Hijos del Invierno\"]', 'Cadillac Solitario', 'Madrid',"
                " 'Madrid', 1, '[]')", (today,))
    con.execute("INSERT INTO orgs(id, name, key, kind, province, fit) VALUES"
                " (7, 'Cadillac Solitario', 'cadillacsolitario', 'venue', 'Madrid', 1)")
    con.execute("INSERT INTO channels(org_id, type, value) VALUES (7, 'web', 'https://cadillacsolitario.com')")
    con.execute("INSERT INTO org_events(org_id, event_key, role) VALUES (7, 'k', 'venue'), (7, 'k', 'organiser')")
    rows = con.execute("SELECT * FROM events").fetchall()
    H = hubs.Hubs(con, rows, today)
    assert H.organizers("k") == [{"@type": "Organization", "name": "Cadillac Solitario",
                                  "url": "https://cadillacsolitario.com"}]


def test_titles_are_at_most_70_characters():
    # owner, 2026-12-18: Bing flagged titles over 70 characters
    t = pages.page_title(row(venue="Wurlitzer Ballroom", city="Madrid", province="Madrid"), "Rosita y los Bigotes + Gudielo")
    assert t == "Rosita y los Bigotes + Gudielo en Wurlitzer Ballroom · 6 dic 2026"  # the town went first
    t = pages.page_title(row(venue="Wurlitzer Ballroom", city="Madrid", province="Madrid"),
                         "Stereolikes: Rosita y los Bigotes + Gudielo")
    assert len(t) <= 70 and t.startswith("Stereolikes: Rosita y los Bigotes + Gudielo")
    long = pages.page_title(row(), "Projección «La mort de Guillem» y coloquio con la directora y el equipo del documental")
    assert len(long) <= 70 and long.endswith(" dic") and "…" in long
    assert pages.fit_title("Conciertos independientes en Santa Cruz de Tenerife · Agenda underground") == \
        "Conciertos independientes en Santa Cruz de Tenerife"
    assert pages.fit_title("Avulsed: conciertos · Agenda underground").endswith("Agenda underground")


def test_venues_own_websites_are_linked_without_nofollow(con):
    # owner, 2026-12-23: venues' and promoters' own sites count for search engines; guides, press and Instagram don't
    from agenda import hubs
    con.execute("INSERT INTO venue_sites(name, province, site) VALUES ('El Tren', 'Granada', 'https://www.salaeltren.com/agenda/')")
    r = row(genres='[]', tags='[]', updated_at=1.0, sources='[{"type": "web", "url": "https://salaeltren.com/e/avulsed", "account": "El Tren"},'
                    ' {"type": "web", "url": "https://union25.org/concierto/avulsed", "account": "union25"},'
                    ' {"type": "web", "url": "https://zgzenvivo.es/concierto/avulsed-2027-01-09/", "account": "ZGZ en vivo"},'
                    ' {"type": "ig", "url": "https://www.instagram.com/p/x/", "account": "salatren"}]')
    H = hubs.Hubs(con, [], "2026-12-01")
    page = pages._show_page(r, [], "2026-12-01", H)
    assert '<a href="https://salaeltren.com/e/avulsed" rel="noopener" ' in page
    assert '<a href="https://zgzenvivo.es/concierto/avulsed-2027-01-09/" rel="noopener" ' in page  # non-profit too (2026-12-26)
    assert '<a href="https://union25.org/concierto/avulsed" rel="noopener nofollow" ' in page
    assert '<a href="https://www.instagram.com/p/x/" rel="noopener nofollow" ' in page


def test_a_show_somebody_told_us_about_names_no_source():
    # owner, 2026-12-29, on "Fuentes: aviso": "No pongas eso de fuente aviso, si no hay fuentes no pasa nada"
    told = '{"type": "aviso", "url": "https://agendaunderground.es/#acerca", "account": null}'
    page = pages._show_page(row(genres="[]", tags="[]", updated_at=1.0, sources=f"[{told}]"), [], "2026-12-01", None)
    assert "Fuentes:" not in page and "#acerca" not in page
    both = pages._show_page(row(genres="[]", tags="[]", updated_at=1.0, sources=f'[{told}, {{"type": "ig", "url": "https://www.instagram.com/p/x/", "account": "sala"}}]'),
                            [], "2026-12-01", None)
    assert "@sala" in both and ">aviso<" not in both


def test_places_say_what_there_is_before_who_we_are(site):
    """owner, 2026-12-30: "¿podemos decirles que tenemos conciertos de todo tipo?"; the words are theirs"""
    _, out, _ = site
    from agenda import hubs
    h = (out / "granada" / "index.html").read_text()
    lead = re.search(r'<p class="lead">(.*?)</p>', h, re.S)[1]
    assert re.match(r"\d+ conciertos? próximamente en Granada", lead)
    assert "con especial cariño por lo independiente y lo underground" in lead
    assert "circuito comercial" not in h and "no comerciales" not in (out / "llms.txt").read_text()
    rows = [{"genres": json.dumps([g])} for g in ("rock", "indie", "jazz", "metal", "flamenco")]
    text = hubs.Hubs.prov_intro(None, "Granada", rows)
    assert text.startswith("5 conciertos próximamente en Granada, de todos los estilos: rock, indie, jazz, metal, flamenco… Conciertos en salas")
    assert hubs.Hubs.prov_intro(None, "Begíjar", rows[3:4]).startswith("1 concierto próximamente en Begíjar: metal. Conciertos")
