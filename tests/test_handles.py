"""Accounts in captions that lost their @ (agenda/handles.py; owner, 2026-12-22)."""
import json
import types

from agenda import discover, handles, triage

KNOWN = {"salatren": "ok", "entradas": "pending", "kontatu": "word"}


def test_the_owner_s_example_and_the_rest():
    find = lambda t: handles.find(t, KNOWN)
    assert find("se despiden nuestros amados los_putos_oddballs . En core.disco, mañana") == ["los_putos_oddballs", "core.disco"]
    assert find("Este viernes tocan salvardonana y corrosive en salatren") == ["salvardonana", "salatren"]
    assert find("Compra tus entradas, no puedes reencontrarnos ni comprarlas luego") == []  # words, one an account of ours
    assert find("Vol.2 y vol.3, no.10, a las 21h, 14.12.26, www.sala.com/x_y info@la_sala.es entradium.com #fiesta_loca") == []


def test_basque_needs_the_name_spelt_out():
    t = "Gaur gure kontzertua izango da, eta sarrerak hemen. Salvar Doñana ere bai: salvardonana, kontzertuarekin batera"
    assert handles.find(t, {}) == ["salvardonana"]


def test_what_triage_calls_a_word_is_not_asked_again():
    assert handles.find("vamos a kontatu cosas", KNOWN) == []


def test_api_posts_bring_their_mentions_to_discovery(con, monkeypatch):
    con.execute("INSERT INTO accounts(username, status, source, fit, country) VALUES ('mazo', 'ok', 'seed', 3, 'ES')")
    post = {"shortcode": "Z1", "taken_at": 1, "caption": "Hoy salvardonana, organiza la_promotora y un poco de psikodelia rarunada",
            "alt": "", "image_url": None, "mentions": []}
    prof = types.SimpleNamespace(username="mazo", full_name="Mazo", bio="", followers=1, external_url=None, posts=[post],
                                 pro=True, via="api", fb_page="")
    discover.store_profile(con, prof)
    said = json.loads(con.execute("SELECT mentions FROM posts WHERE shortcode='Z1'").fetchone()[0])
    assert said[:2] == ["salvardonana", "la_promotora"]
    discover.expand(con)
    asked = []

    def ask(prompt, schema, **k):
        asked.append(prompt)
        return {"items": [{"username": u, "guess": "promoter" if u == "la_promotora" else "word" if u == "rarunada" else "band_es",
                           "priority": 3 if u == "la_promotora" else 1} for u in said]}
    monkeypatch.setattr(triage.llm, "ask", ask)
    triage.run(con, log=lambda *a: None)
    assert "organiza la_promotora" in asked[0]
    got = {r["username"]: (r["status"], r["priority"]) for r in con.execute("SELECT * FROM accounts WHERE source='mention'")}
    assert got["la_promotora"] == ("pending", 3) and got["salvardonana"] == ("pending", 1)
    assert got["rarunada"] == ("word", 0)  # never fetched, and not asked again
