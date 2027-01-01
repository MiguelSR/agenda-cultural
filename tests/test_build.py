"""The built site, read as files: what crawlers, link previews and the page get."""
import json
import re

import pytest

from tests import fixture as F


def read(out, path):
    return (out / path).read_text()


def data(out, name="data.js"):
    from agenda import site as site_mod
    stem = name.removesuffix(".js")
    return site_mod.read_data([out / name, *sorted(out.glob(f"{stem}-[0-9]*.js"), key=lambda f: int(f.stem.split("-")[-1]))])


def ld(html):
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


def test_fit0_never_shipped(site):
    _, out, _ = site
    keys = {e["k"] for e in data(out)["events"]} | {e["k"] for e in data(out, "data-more.js")["events"]}
    assert F.eid(F.TRIBUTE) not in keys
    assert F.eid(F.AVULSED) in keys


def test_near_days_in_data_js_the_rest_in_data_more(site):
    _, out, _ = site
    near = {e["k"] for e in data(out)["events"]}
    assert F.eid(F.LATER) not in near
    assert F.eid(F.LATER) in {e["k"] for e in data(out, "data-more.js")["events"]}
    assert data(out)["more"][0].startswith("data-more.js?v=")


def test_directory_has_each_org_once_with_the_right_place(site):
    _, out, _ = site
    d = data(out)["directory"]
    names = [o["n"] for o in d]
    assert len(names) == len(set(names))
    assert sum("Las Vegas" in n for n in names) == 1        # CSA Las Vegas = Sopa Jervía (owner, 2026-12-06)
    by = {o["n"]: o for o in d}
    assert by["Sala Holländer"]["p"] == "Sevilla"
    assert (by["Order of the Satanis Music"]["p"], by["Order of the Satanis Music"]["c"]) == ("Álava", "Vitoria-Gasteiz")
    lv = by["CSA Las Vegas (Sopa Jervía)"]
    assert lv["e"] == 2                                       # its shows link to it


def test_home_seo(site):
    _, out, _ = site
    h = read(out, "index.html")
    assert "<title>Agenda underground: conciertos independientes en España</title>" in h
    assert '<link rel="canonical" href="https://agendaunderground.es/">' in h
    assert 'og:image" content="https://agendaunderground.es/og-noche.png"' in h
    assert 'name="google-site-verification"' in h
    assert ld(h)[0]["@type"] == "WebSite" and ld(h)[0]["dateModified"]
    for tag in ("<header", "<footer"):  # Google's snippet must not be the header, filters or footer
        assert re.search(tag + r'[^>]*data-nosnippet', h)
    assert re.search(r'class="filters[^"]*"[^>]*data-nosnippet|data-nosnippet[^>]*class="filters', h)
    # the static block: shows of the next days linked to their pages, provinces, the owner's heading
    assert f'href="e/{F.eid(F.AVULSED)}"' in h
    assert "Próximos conciertos independientes y underground" in h
    assert 'href="granada/"' in h


def test_contact_address_never_in_plain_text(site):
    _, out, _ = site
    h = read(out, "index.html")
    codes = [int(x) for x in re.search(r"const MAILX = \[([\d, ]+)\]", h)[1].split(",")]
    mail = "".join(chr(c ^ 0x2A) for c in codes)[::-1]
    assert "@" in mail
    for f in out.rglob("*"):
        if f.is_file() and f.suffix in (".html", ".js", ".txt", ".xml"):
            assert mail not in f.read_text(errors="ignore"), f


def test_show_page(site):
    _, out, _ = site
    h = read(out, f"e/{F.eid(F.AVULSED)}.html")
    assert "<title>Avulsed + Carnation en Sala El Tren, Granada · " in h
    assert f'<link rel="canonical" href="https://agendaunderground.es/e/{F.eid(F.AVULSED)}">' in h
    assert 'og:image" content="https://agendaunderground.es/p/' in h
    assert 'name="robots"' not in h
    kinds = [x.get("@type") for x in ld(h)]
    assert "MusicEvent" in kinds and "WebPage" in kinds and "BreadcrumbList" in kinds
    ev = next(x for x in ld(h) if x["@type"] == "MusicEvent")
    assert ev["offers"]["price"] == "15" and ev["organizer"]["url"].endswith("/org/sala-el-tren-granada/")
    # every show page's MusicEvent has a location, a description and organizers with a url when known
    for f in (out / "e").glob("*.html"):
        for x in ld(f.read_text()):
            if x.get("@type") == "MusicEvent":
                assert x["location"]["name"] and x["description"] and x["eventStatus"], f
    assert "Datos de este concierto actualizados el" in h       # not the site's update date (owner, 2026-12-07)
    assert 'data-theme' in h and "agenda.theme" in h          # the theme applies on every page
    assert 'href="../granada/"' in h                          # breadcrumb/button to its province


def test_show_without_poster_uses_the_preview_image(site):
    _, out, _ = site
    h = read(out, f"e/{F.eid(F.JAZZ)}.html")
    assert 'og:image" content="https://agendaunderground.es/og-noche.png"' in h
    ev = next(x for x in ld(h) if x["@type"] == "MusicEvent")
    assert ev["offers"]["availability"] == "https://schema.org/SoldOut"


def test_past_show_is_noindex_and_not_in_sitemap(site):
    _, out, _ = site
    h = read(out, f"e/{F.eid(F.PAST)}.html")
    assert '<meta name="robots" content="noindex">' in h and "Este concierto ya pasó" in h
    sm = read(out, "sitemap.xml")
    assert F.eid(F.PAST) not in sm and F.eid(F.AVULSED) in sm
    assert sm.count("<url>") == sm.count("<lastmod>")


def test_province_pages_only_with_shows(site):
    _, out, _ = site
    assert (out / "granada" / "index.html").exists()
    assert not (out / "almeria").exists()
    p = read(out, "granada/index.html")
    assert "ItemList" in p and f'e/{F.eid(F.AVULSED)}' in p
    assert "granada/" in read(out, "provincias/index.html")


def test_org_pages_have_a_stable_path_with_the_province(site):
    _, out, con = site
    assert (out / "org" / "sala-hollander-sevilla" / "index.html").exists()
    paths = {r["path"]: r["kind"] for r in con.execute("SELECT path, kind FROM seo_pages WHERE kind LIKE 'org:%'")}
    assert "org/sala-hollander-sevilla/" in paths
    assert not any("madrid" in p and "hollander" in p for p in paths)


def test_robots_and_llms(site):
    _, out, _ = site
    r = read(out, "robots.txt")
    assert "Sitemap: https://agendaunderground.es/sitemap.xml" in r and "ClaudeBot" in r
    llms = read(out, "llms.txt")
    assert llms.startswith("# Agenda underground") and "granada/" in llms
    # owner, 2026-12-19: the body in Spanish, a summary in English for whoever asks in English
    # owner, 2026-12-26: Gemini listed every feature but the Telegram alerts; nothing it can read named them
    assert "avisos por Telegram" in llms and "Telegram alerts" in llms
    home = read(out, "index.html")
    assert any("Telegram" in d.get("description", "") for d in ld(home)) and "cada día en Telegram" in home
    assert "## In English" in llms and "`estilo` (styles: `metal`, `punk`" in llms


@pytest.mark.parametrize("asset", ["og-noche.png", "og-riso.png", "og.png", "favicon.svg", "favicon-32.png", "apple-touch-icon.png"])
def test_preview_images_and_icons_exist(site, asset):
    _, out, _ = site
    assert (out / asset).stat().st_size > 0


def test_show_page_adds_to_calendar(site):
    # owner, 2026-12-09: the show's own page has the calendar buttons too
    out = site[1]
    page = read(out, f"e/{F.eid(F.AVULSED)}.html")
    assert "calendar.google.com/calendar/render?action=TEMPLATE" in page
    assert f'href="{F.eid(F.AVULSED)}.ics"' in page
    ics = read(out, f"e/{F.eid(F.AVULSED)}.ics")
    assert ics.startswith("BEGIN:VCALENDAR") and "SUMMARY:Avulsed + Carnation" in ics
    assert all(len(line.encode()) <= 75 for line in ics.split("\n"))
    # a past show: no buttons, no file
    assert "calendar.google.com" not in read(out, f"e/{F.eid(F.PAST)}.html")
    assert not (out / "e" / f"{F.eid(F.PAST)}.ics").exists()


def test_show_without_town_takes_its_venues(con):
    # owner, 2026-12-10: a show at 'Calle Andrés Pérez, 8' (Málaga) had no town anywhere on its page
    import json
    from agenda import site
    src = json.dumps([{"type": "ig", "url": "https://www.instagram.com/p/x/", "account": "nobody"}])
    for key, venue, city, prov in [("a", "Sala El Tren", "Granada", "Granada"), ("b", "Sala El Tren", None, None),
                                   ("c", "Sitio Raro", None, None)]:
        con.execute("INSERT INTO events (key, date, title, venue, city, province, fit, sources) VALUES (?,?,?,?,?,?,?,?)",
                    (key, "2099-01-01", "X", venue, city, prov, 2, src))
    site.fill_places(con)
    got = {r["key"]: (r["city"], r["province"]) for r in con.execute("SELECT key, city, province FROM events")}
    assert got["b"] == ("Granada", "Granada") and got["c"] == (None, None)


def test_a_show_with_only_its_province_takes_its_venues_town(con):
    # owner, 2027-01-01: 'Sala Fundición' alone on the image; the venue's website doesn't say Logroño
    from agenda import site
    for key, venue, city, prov in [("a", "Sala Fundición", "Logroño", "La Rioja"), ("b", "Fundición", "", "La Rioja"),
                                   ("c", "Sala Fundición", None, "Sevilla"), ("d", "Bar Único", None, "Huesca")]:
        con.execute("INSERT INTO events (key, date, title, venue, city, province, fit, sources) VALUES (?,?,?,?,?,?,?,?)",
                    (key, "2099-01-01", "X", venue, city, prov, 2, "[]"))
    con.execute("INSERT INTO orgs (key, name, kind, city, province) VALUES ('unico', 'Único', 'venue', 'Jaca', 'Huesca'),"
                " ('barunico', 'Bar Único', 'venue', 'Jaca', 'Huesca')")
    site.fill_places(con)
    got = {r["key"]: r["city"] for r in con.execute("SELECT key, city FROM events")}
    assert got == {"a": "Logroño", "b": "Logroño", "c": None, "d": "Jaca"}


def test_show_page_links_where_to_buy(site):
    # owner, 2026-12-14: "para que el usuario se ahorre un clic"
    out = site[1]
    page = read(out, f"e/{F.eid(F.HOLLANDER)}.html")
    assert 'href="https://entradium.com/es/events/dub-christmas"' in page and "en entradium.com" in page
    assert "Comprar entradas" not in read(out, f"e/{F.eid(F.AVULSED)}.html")  # none known: no button
    free = read(out, f"e/{F.eid(F.MEACULPA)}.html")  # free: nothing to buy (owner, 2026-12-15)
    assert "Comprar entradas" not in free and "Reservar" not in free


def test_data_files_come_in_pieces_any_text_survives(tmp_path, monkeypatch):
    # owner, 2026-12-26 (PageSpeed): one file of 3.6 MB kept a phone from answering while it was read
    from agenda import site as site_mod
    monkeypatch.setattr(site_mod, "SITE", tmp_path)
    (tmp_path / "data-99.js").write_text("old")
    evs = [{"ti": f"L'Hospitalet \\ \"{i}\"\nlínea" + "x" * 9000} for i in range(80)]
    d = {"built": "x", "events": evs, "directory": [{"n": "A"}]}
    files = site_mod.data_files("data", d)
    assert files[:2] == ["data.js", "data-2.js"] and len(files) > 3 and not (tmp_path / "data-99.js").exists()
    assert site_mod.read_data([tmp_path / f for f in files]) == d
    assert site_mod.read_data([tmp_path / f for f in site_mod.data_files("data-more", {"events": []})]) == {"events": [], "directory": []}
