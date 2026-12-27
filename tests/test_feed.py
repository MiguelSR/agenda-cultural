"""The owner's exported Instagram feed (agenda/feed.py)."""
import json
import time

from agenda import events, feed


def _har(tmp_path):
    def post(code, user, text):
        return {"node": {"media": {"code": code, "taken_at": int(time.time()), "user": {"username": user, "full_name": user},
                                   "caption": {"text": text}, "image_versions2": {"candidates": [
                                       {"width": 1080, "url": "https://cdn/x1080"}, {"width": 640, "url": "https://cdn/x640"}]}}}}
    body = {"data": {"feed": [post("AAA", "festi.es", "Festi, 5 junio, Hacinas"), post("BBB", "toca.cl", "Tocata en Valparaíso"),
                              post("CCC", "atiro", "17 de abril, Sala Starving"), post("DDD", "mudo", "Feliz Navidad")]}}
    har = {"log": {"entries": [
        {"request": {"url": "https://www.instagram.com/graphql/query", "headers": [{"name": "cookie", "value": "SECRETO"}]},
         "response": {"content": {"text": json.dumps(body)}}},
        {"request": {"url": "https://otra.com/x"}, "response": {"content": {"text": json.dumps(post("ZZZ", "ad", "x"))}}}]}}
    p = tmp_path / "f.har"
    p.write_text(json.dumps(har))
    return p


def test_only_spain_and_the_skipped_one_asked_again(con, monkeypatch, tmp_path):
    def ask(prompt, schema, **k):
        assert "SECRETO" not in prompt
        return {"posts": [{"post": c, "country": w, "kind": k, "province": ""} for c, w, k in
                          (("AAA", "spain", "festival"), ("BBB", "other", "venue"), ("CCC", "spain", "band"), ("DDD", "unknown", "band"))]}
    monkeypatch.setattr(feed.llm, "ask", ask)

    def ev(post, title, province):
        return {"post": post, "title": title, "artists": [title], "date": "2099-04-17", "time": "", "venue": "Sala " + title,
                "city": "", "province": province, "genres": ["punk"], "price": "", "fit": 2, "description": ""}

    def posts(rows, today, names=()):
        codes = [r["shortcode"] for r in rows]
        assert "BBB" not in codes
        out = [ev("AAA", "Festi", "Burgos"), ev("AAA", "Fuera", "")] if "AAA" in codes else []
        return {"events": out + ([ev("CCC", "A Tiro", "Madrid")] if codes == ["CCC"] else []), "needs_poster": []}, None
    monkeypatch.setattr(events, "_ask_posts", posts)
    monkeypatch.setattr(events, "_ask_posters", lambda rows, today: None)
    path = _har(tmp_path)
    try:
        assert feed.run(con, path, dry=True) == 2
        assert not con.execute("SELECT 1 FROM posts WHERE shortcode='AAA'").fetchone()
        assert feed.run(con, path) == 2
        got = {r["title"]: r["image_url"] for r in con.execute("SELECT title, image_url FROM events WHERE date='2099-04-17'")}
        assert got == {"Festi": "https://cdn/x640", "A Tiro": "https://cdn/x640"}
        acc = {r["username"]: r["priority"] for r in con.execute(
            "SELECT username, priority FROM accounts WHERE username IN ('festi.es','toca.cl','atiro','mudo')")}
        assert acc == {"festi.es": 4}  # bands and what is abroad aren't followed
        assert {r["shortcode"] for r in feed.read(path)} == {"AAA", "BBB", "CCC", "DDD"}
    finally:
        con.execute("DELETE FROM events WHERE date='2099-04-17'")
        con.execute("DELETE FROM posts WHERE shortcode IN ('AAA','BBB','CCC','DDD')")
        con.execute("DELETE FROM accounts WHERE username='festi.es'")
        con.commit()
