"""A style for the shows that came without one (agenda/styles.py; owner, 2026-12-16)."""
import json

from agenda import styles


def event(con, key, artists, genres, title=None):
    con.execute("INSERT INTO events(key, date, fit, title, artists, genres, sources) VALUES (?,'2099-01-01',2,?,?,?,'[]')",
                (key, title or " + ".join(artists), json.dumps(artists), json.dumps(genres)))


def genres(con, key):
    return json.loads(con.execute("SELECT genres FROM events WHERE key=?", (key,)).fetchone()[0])


def test_the_bands_other_shows_give_the_style_when_they_agree(con):
    for i in range(2):
        event(con, f"z{i}", ["Los Zigarros"], ["rock"])
    event(con, "z", ["Zigarros"], ["otros"])
    event(con, "m1", ["Malú"], ["indie"])  # one listing alone isn't enough
    event(con, "m", ["Malú"], [])
    event(con, "kept", ["Los Zigarros"], ["punk"])
    styles.apply(con)
    assert (genres(con, "z"), genres(con, "m"), genres(con, "kept")) == (["rock"], [], ["punk"])


def test_claude_is_asked_once_per_bill_and_may_not_know(con, monkeypatch):
    event(con, "a1", ["Pothamus"], ["otros"]); event(con, "a2", ["Pothamus"], [])
    event(con, "b", ["Los Sexys"], ["otros"]); event(con, "c", [], ["otros"], "Concierto de órgano")
    asked = []

    def ask(prompt, schema, model):
        shows = json.loads(prompt[prompt.index("[{"):])
        asked.append(len(shows))
        say = {"Pothamus": ("known", ["metal"], "ninguno"), "Los Sexys": ("unknown", ["rock"], "ninguno"),
               "Concierto de órgano": ("text", [], "clasica")}
        return {"shows": [dict(zip(("basis", "styles", "other"), say[s["title"]]), id=s["id"]) for s in shows]}

    monkeypatch.setattr(styles.llm, "ask", ask)
    styles.fill(con, log=lambda s: None)
    styles.fill(con, log=lambda s: None)
    assert asked == [3]
    assert genres(con, "a1") == genres(con, "a2") == ["metal"]
    assert genres(con, "b") == ["otros"]  # a guess it says it can't back isn't taken
    assert dict(con.execute("SELECT bill, other FROM bill_styles"))["t:conciertodeorgano"] == "clasica"
