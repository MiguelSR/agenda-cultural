"""Pages by town and by date, titles as people ask, and the monthly question to an assistant (owner, 2026-12-27)."""
import datetime as dt
import re
import json

import pytest

from agenda import asked, hubs, pages, towns


def show(i, d, city="Vigo", prov="Pontevedra", venue="Sala Uno", **kw):
    return dict(key=f"{d}|{venue}|g{i}", date=str(d), time="21:00", title=f"Grupo {i}", artists=json.dumps([f"Grupo {i}"]), venue=venue,
                city=city, province=prov, price=None, description=None, image_url=None, sources="[]", genres='["punk"]', fit=2,
                tags=None, updated_at=0) | kw


@pytest.fixture
def built(con, tmp_path):
    def go(rows, today):
        rows = sorted(rows, key=lambda r: r["date"])
        H = hubs.Hubs(con, rows, str(today))
        H.write(tmp_path, lambda *a: None)
        T = towns.Towns(H)
        T.write(tmp_path, lambda *a: None)
        return H, T, lambda p: (tmp_path / p / "index.html").read_text()
    return go


WED = dt.date(2027, 1, 13)
days = lambda n, start=WED: [start + dt.timedelta(days=i) for i in range(n)]


def test_a_town_gets_its_page_and_its_dates(built):
    H, T, read = built([show(i, d) for i, d in enumerate(days(25))] + [show(99, WED, city="Cangas")], WED)
    page = read("pontevedra/vigo")
    assert "<title>Conciertos en Vigo: hoy, este finde y próximos días" in page
    assert 'href="/pontevedra/vigo/este-fin-de-semana/"' in page and "Grupo 24" in page and "noindex" not in page
    assert H.indexed["pontevedra/vigo/"] and "pontevedra/cangas/" not in H.indexed  # one show isn't a page
    today = read("pontevedra/vigo/hoy")
    assert "hoy y mañana (13-14 de enero)" in today and "Grupo 1<" in today and "Grupo 2<" not in today
    wk = read("pontevedra/vigo/este-fin-de-semana")
    assert "15-17 de enero" in wk and "Grupo 2<" in wk and "Grupo 4<" in wk and "Grupo 5<" not in wk
    assert "en enero de 2027" in read("pontevedra/vigo/enero-2027")


def test_a_town_named_like_its_province_has_the_provinces_page(built):
    H, T, _ = built([show(i, d, city=c, prov="Granada") for i, (d, c) in enumerate(zip(days(24), ["Granada", "granada"] * 12))], WED)
    assert "granada/granada/" not in H.indexed and H.indexed["granada/hoy/"]


def test_spellings_of_a_town_are_one_page(built):
    names = ["Donostia", "San Sebastián", "San Sebastián-Donostia", "Donostia-San Sebastián", "donostia", "Donostia"]
    H, T, read = built([show(i, d, city=c, prov="Gipuzkoa") for i, (d, c) in enumerate(zip(days(6), names))], WED)
    assert [t[0] for t in T.all_towns()] == ["San Sebastián"]
    assert "q=San" not in read("gipuzkoa/san-sebastian")  # the agenda wouldn't find Donostia with those words


def test_a_day_without_shows_says_so_and_gives_the_next(built):
    H, T, read = built([show(i, d) for i, d in enumerate(days(25, WED + dt.timedelta(days=10)))], WED)
    page = read("pontevedra/vigo/hoy")
    assert "Hoy y mañana no hay conciertos en Vigo" in page and "Los próximos" in page and "Grupo 0<" in page
    assert H.indexed["pontevedra/vigo/hoy/"]  # the place decides, not the day: no going in and out of the index


def test_a_month_gone_by_sends_to_the_place(built, con):
    rows = [show(i, d) for i, d in enumerate(days(60))]
    built(rows, WED)
    feb = dt.date(2027, 2, 2)
    H, T, read = built([r for r in rows if r["date"] >= str(feb)], feb)
    assert 'url=/pontevedra/vigo/"' in read("pontevedra/vigo/enero-2027") and not H.indexed["pontevedra/vigo/enero-2027/"]
    assert not con.execute("SELECT indexed FROM seo_pages WHERE path='pontevedra/vigo/enero-2027/'").fetchone()[0]


def test_weekend_is_this_one_also_from_inside():
    d = dt.date
    assert towns.weekend(d(2027, 1, 11)) == (d(2027, 1, 15), d(2027, 1, 17))
    assert towns.weekend(d(2027, 1, 16)) == (d(2027, 1, 16), d(2027, 1, 17))
    assert towns.weekend(d(2027, 1, 17)) == (d(2027, 1, 17), d(2027, 1, 17))
    assert towns._span(d(2027, 1, 29), d(2027, 2, 1)) == "29 de enero - 1 de febrero"


def test_place_titles_are_never_cut():
    for name in ("Granada", "Santa Cruz de Tenerife", "L'Hospitalet de Llobregat", "San Cristóbal de La Laguna"):
        t = pages.fit_title(towns.place_title(name))
        assert t.startswith(f"Conciertos en {name}") and len(t) <= pages.TITLE_MAX and "…" not in t


def stream(answer, *found):
    return "\n".join(json.dumps(x) for x in (
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": " ".join(f'"url":"{u}"' for u in found)}]}},
        {"type": "result", "is_error": False, "result": answer}))


def test_reading_whether_an_assistant_names_us():
    r = asked.read(stream("Mira [La Guía](https://www.guia.es/vigo).", "https://agendaunderground.es/pontevedra/vigo/"))
    assert r == {"seen": True, "cited": False, "sites": ["guia.es"]}
    assert asked.read(stream("Según https://agendaunderground.es/granada/"))["cited"]
    assert not asked.read(stream("Agenda Underground no me suena."))["cited"]  # the question said back


def test_the_month_is_kept_told_and_compared(monkeypatch, tmp_path):
    monkeypatch.setattr(asked.metrics, "FILE", tmp_path / "m.db")
    day = ["2027-01-13"]
    monkeypatch.setattr(asked.metrics, "today", lambda: day[0])
    cited = [False]
    monkeypatch.setattr(asked, "ask", lambda q: {"seen": True, "cited": cited[0], "sites": ["laganzua.net"]})
    monkeypatch.setattr(asked, "_referrers", lambda day, offset: (asked.Counter(), False))  # not the real counter's page:
    monkeypatch.setattr(asked.time, "sleep", lambda s: None)  # it took 73 s of the suite's 77 (2026-12-27)
    from agenda import telegram
    told = []
    monkeypatch.setattr(telegram, "notify", lambda t: told.append(t) or True)
    asked.monthly(lambda *a: None)
    assert "0 de 20 (0%)" in told[0] and "Objetivo: 20% en marzo de 2027" in told[0] and "laganzua.net (40)" in told[0]
    day[0] = "2027-01-30"
    asked.monthly(lambda *a: None)
    assert len(told) == 1  # not a month yet
    day[0], cited[0] = "2027-02-12", True
    asked.monthly(lambda *a: None)
    assert "20 de 20 (100%)" in told[1] and "La vez anterior: 0%" in told[1]


def test_answers_that_fail_are_not_a_zero(monkeypatch, tmp_path):
    monkeypatch.setattr(asked.metrics, "FILE", tmp_path / "m.db")
    def boom(q):
        raise RuntimeError("sin conexión")
    monkeypatch.setattr(asked, "ask", boom)
    assert asked.run(lambda *a: None) is None and asked._past("citas_general") == []


def test_visits_from_assistants_are_kept_by_day_and_told(monkeypatch, tmp_path):
    # ChatGPT sent people while Claude's search didn't know us (owner, 2026-12-27)
    import io
    monkeypatch.setattr(asked.metrics, "FILE", tmp_path / "m.db")
    monkeypatch.setattr(asked.metrics, "today", lambda: "2026-12-23")
    monkeypatch.setattr(asked.time, "sleep", lambda s: None)
    row = lambda k, n: f'<div class="" data-key="{k}"><span class="col-count col-perc">5%</span><span class="col-count">{n}</span></div>'
    pages = {0: "<h2>Top referrers</h2>" + row("Google", 121) + row("chatgpt.com", "1 045") + row("ChatGPT.com", 2),
             6: row("perplexity", 1), 12: "<em>Nothing to display</em>"}
    asks = []

    def urlopen(req, timeout):
        asks.append(req.full_url)
        o = int(req.full_url.split("offset=")[1].split("&")[0])
        return io.BytesIO(json.dumps({"html": pages[o], "more": o < 6}).encode())
    monkeypatch.setattr(asked.urllib.request, "urlopen", urlopen)
    asked.visits(lambda *a: None)
    assert asked._past("visitas_chatgpt") == [(f"2026-12-{d}", 1047) for d in (20, 21, 22)]  # not today, unfinished
    n = len(asks)
    asked.visits(lambda *a: None)
    assert len(asks) == n  # nothing asked twice
    text = asked.report({"general": [{"seen": 0, "cited": 0, "sites": []}]}, {}, "2026-12-23")
    assert "del 20/12 a ayer: 3144 (ChatGPT 3141, Perplexity 3)." in text and "de antes" not in text
    pages[0] = "<p>something else</p>"
    monkeypatch.setattr(asked.metrics, "today", lambda: "2026-12-24")
    with pytest.raises(ValueError):
        asked.visits(lambda *a: None)
    assert len(asked._past("visitas_chatgpt")) == 3


def test_a_town_s_list_doesn_t_repeat_the_town_nor_name_every_style(built):
    """owner, 2026-12-29: the lists were "difícil de digerir"."""
    styles = ["punk", "metal", "jazz", "rock", "folk", "flamenco", "electronica", "indie"]
    H, T, read = built([show(i, d, genres=json.dumps([styles[i % 8]])) for i, d in enumerate(days(25))]
                       + [show(99, WED, venue=None)], WED)
    page = read("pontevedra/vigo")
    assert '<span class="m">Sala Uno' in page and "Sala Uno, Vigo" not in page and '<span class="m">Vigo' in page
    assert re.search(r"de todos los estilos: (?:[\w /-]+, ){5}[\w /-]+… Conciertos en salas", page)  # six of the eight
    assert "Sala Uno, Vigo" in read("pontevedra/este-fin-de-semana")  # the province's names its towns


def test_a_day_in_a_list_has_the_agendas_big_number():
    """Owner, 2026-12-29: "poca diferenciación entre días… usar los números grandes de la agenda". Read aloud or as
    text it is still 'Martes 29 de diciembre'."""
    import re
    from agenda.pages import day_head
    html = day_head("2026-12-29")
    assert "<b>29</b>" in html
    assert re.sub(r"<[^>]+>", "", html) == "Martes 29 de diciembre"


def test_a_day_with_one_show_leaves_no_gap(site, page):
    """Owner, 2026-12-31: a day with one show was twice as tall as it, and its hour far under a long title."""
    from agenda.pages import CSS, DAY_END, day_head
    li = lambda t: f'<li><span class="t">20:30</span> <span><a href="#">{t}</a><span class="m">Sala Riff</span></span></li>'
    one = lambda t: day_head("2027-01-23") + li(t) + DAY_END
    page.goto(site[0])
    for w in (1100, 390):
        page.set_viewport_size({"width": w, "height": 800})
        page.set_content(f"<style>{CSS}</style><main>{one('Uno')}{one('Buio Omega Fest: ' + 'Gruesome Stuff Relish + ' * 5)}</main>")
        gaps = page.evaluate("""[...document.querySelectorAll('.d li')].map(li => { const a = li.querySelector('a'), r = document.createRange();
            r.selectNodeContents(a); return li.querySelector('.m').getBoundingClientRect().top - r.getBoundingClientRect().bottom; })""")
        assert max(gaps) < 12
        if w > 700:
            assert page.evaluate("document.querySelector('.d').offsetHeight") < 125
