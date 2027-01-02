"""Each page's real last change, for the sitemap and Bing (agenda/changes.py; owner, 2026-12-22)."""
import json

from agenda import changes, indexnow
from tests import fixture as F

PAGE = ('<head><title>{t}</title><meta name="description" content="d"><style>{css}</style>'
        '<script type="application/ld+json">{{"@type": "WebPage", "url": "u", "dateModified": "2020-01-01"}}</script></head>'
        '<body><header data-nosnippet>x</header><h1>{t}</h1><p>al día: <time datetime="{d}">{d}</time></p>'
        '<h2>Ese día en Granada</h2><ul class="more"><li>{o}</li></ul><footer data-nosnippet>{d}</footer></body>')
T1, T2, T3 = "2026-12-22T05:00:00Z", "2026-12-23T05:00:00Z", "2026-12-24T05:00:00Z"


def test_only_what_a_reader_sees_counts():
    f = lambda t="Avulsed", css="a", d="1", o="otro": changes.fingerprint(PAGE.format(t=t, css=css, d=d, o=o))
    assert f() == f(css="b") == f(d="2") == f(o="nuevo")  # design, dates and the day's other shows
    assert f() != f(t="Avulsed + Fleshcrawl")


def test_dates_move_and_bing_is_told_only_on_a_change(tmp_path, monkeypatch):
    data, site = tmp_path / "data", tmp_path / "site"
    data.mkdir(); (site / "granada").mkdir(parents=True); (site / "e").mkdir()
    monkeypatch.setattr(changes, "DATA", data); monkeypatch.setattr(changes, "SITE", site)

    def build(now, prov, show, ping):
        monkeypatch.setenv("AGENDA_PING", "1" if ping else "")
        (site / "granada/index.html").write_text(PAGE.format(t=prov, css="", d=now, o=""))
        (site / "e/x.html").write_text(PAGE.format(t=show, css="", d=now, o=""))
        got = changes.stamp({"granada/": None, "e/x": 0.0}, now)
        state = json.loads((site / changes.NAME).read_text())
        (data / changes.NAME).write_text(json.dumps(state))  # it went live
        return got, indexnow.changed_urls(state)[1:]

    U = indexnow.SITE_URL
    assert build(T1, "Granada", "A", True) == ({"granada/": T1, "e/x": T1}, [])  # no memory yet: nothing sent
    got, _ = build(T2, "Granada: 2", "A", False)  # a code push: it isn't told to Bing…
    assert got == {"granada/": T2, "e/x": T1}
    got, sent = build(T3, "Granada: 2", "A", True)
    assert got == {"granada/": T2, "e/x": T1} and sent == [U + "granada/"]  # …but the next daily run does
    assert f'"dateModified": "{T2}"' in (site / "granada/index.html").read_text()
    assert build("2026-12-25T05:00:00Z", "Granada: 2", "A", True)[1] == []


def test_the_built_sitemap_uses_them(site):
    _, out, _ = site
    state, sm = json.loads((out / changes.NAME).read_text()), (out / "sitemap.xml").read_text()
    assert {"provincias/", "granada/", f"e/{F.eid(F.AVULSED)}"} <= set(state["pages"])
    assert f"provincias/</loc><lastmod>{state['pages']['provincias/'][1]}</lastmod>" in sm
    assert sm.count("<loc>") == len(state["pages"]) + 1  # and the home page


def test_waits_for_this_deploy(monkeypatch):
    import io
    monkeypatch.setattr(indexnow.time, "sleep", lambda s: None)
    answers = iter(['{"run": "1"}', '{"run": "2"}'])
    assert indexnow.live_state(lambda u: io.BytesIO(next(answers).encode()), "2") == {"run": "2"}


def test_bing_is_told_once_of_pages_gone_or_moved(tmp_path, monkeypatch):
    # owner, 2027-01-02: "you have not notified IndexNow about new dead links"
    data, site = tmp_path / "data", tmp_path / "site"
    data.mkdir(); (site / "e").mkdir(parents=True)
    monkeypatch.setattr(changes, "DATA", data); monkeypatch.setattr(changes, "SITE", site)
    monkeypatch.setenv("AGENDA_PING", "1")

    def build(now, shows, moved=()):
        for f in (site / "e").glob("*"):
            f.unlink()
        for x in [*shows, *moved]:
            (site / f"{x}.html").write_text(PAGE.format(t=x, css="", d=now, o=""))
        changes.stamp({x: None for x in shows}, now, moved)
        state = json.loads((site / changes.NAME).read_text())
        (data / changes.NAME).write_text(json.dumps(state))
        return [u.removeprefix(indexnow.SITE_URL) for u in indexnow.changed_urls(state)[1:]]
    build(T1, ["e/a", "e/b", "e/c"])
    assert build(T2, ["e/a"], ["e/b"]) == ["e/b", "e/c"]
    assert build(T3, ["e/a"], ["e/b"]) == []
