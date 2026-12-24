"""How our own Instagram posts and stories do (owner, 2026-12-24): reach, views, likes, comments, shares, saves, how many
of the accounts invited as collaborators accepted, and our followers, from Meta's API.

`insta stats` runs every hour on GitHub (telegram.yml): Meta gives a story's figures only while it is up (24 h), so each
live story is read every hour and its last figures stay; a post is read once a day for POST_DAYS. Kept in insights.json in
the `instagram` release, public like Grafana's boards: counts only, never who. `metrics.instagram` puts it in Grafana."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

from . import igapi, insta

FILE = "insights.json"
POST_DAYS = 30
MADRID = ZoneInfo("Europe/Madrid")
FIGURES = ("reach", "views", "likes", "comments", "shares", "saved", "replies", "interactions")


def load() -> dict:
    """What is kept. A download that fails is an error, not an empty history: saving over it would lose the stories."""
    r = subprocess.run([insta_gh(), "release", "view", insta.RELEASE, "--json", "assets", "-q", ".assets[].name",
                        "-R", insta.REPO], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"no puedo leer {insta.RELEASE}: {r.stderr.strip()[:200]}")
    if FILE not in r.stdout.split():
        return {"media": {}, "followers": {}}
    r = subprocess.run([insta_gh(), "release", "download", insta.RELEASE, "-p", FILE, "-O", "-", "-R", insta.REPO],
                       capture_output=True, text=True)
    if r.returncode or not r.stdout.strip():
        raise RuntimeError(f"no puedo bajar {FILE}: {r.stderr.strip()[:200]}")
    return json.loads(r.stdout)


def save(data: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / FILE
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        subprocess.run([insta_gh(), "release", "upload", insta.RELEASE, str(f), "--clobber", "-R", insta.REPO],
                       check=True, capture_output=True)


def insta_gh() -> str:
    from .gh import GH
    return GH


def _figures(media: dict, story: bool, get) -> dict:
    """{} when Meta doesn't give them (too few people saw it: error 10)."""
    names = "reach,views,shares,total_interactions," + ("replies" if story else "saved")
    try:
        got = {d["name"]: d["values"][0]["value"] for d in get(f"{media['id']}/insights", metric=names)["data"]}
    except igapi.ApiError as e:
        if e.code != 10:
            raise
        got = {}
    if "total_interactions" in got:
        got["interactions"] = got.pop("total_interactions")
    if not story:
        got |= {"likes": media.get("like_count"), "comments": media.get("comments_count")}
        who = get(f"{media['id']}/collaborators").get("data", [])
        got |= {"invited": len(who), "accepted": sum(c.get("invite_status") == "Accepted" for c in who)}
    return {k: v for k, v in got.items() if v is not None}


def update(data: dict, now: dt.datetime | None = None, get=None) -> int:
    """Reads what is due into `data`; how many were read."""
    now = now or dt.datetime.now(MADRID)
    today = now.astimezone(MADRID).date().isoformat()
    conf = igapi._conf()
    get = get or (lambda path, **k: igapi._get(path, conf["token"], conf.get("version") or igapi.VERSION, **k))
    me, n = conf["ig_user"], 0
    data["followers"][today] = get(me, fields="followers_count")["followers_count"]
    stories = get(f"{me}/stories", fields="id,permalink,timestamp").get("data", [])
    posts = get(f"{me}/media", fields="id,permalink,timestamp,like_count,comments_count", limit=50).get("data", [])
    for m, story in [(m, True) for m in stories] + [(m, False) for m in posts]:
        at = dt.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(MADRID)
        old = data["media"].get(m["id"], {})
        if not story and (old.get("read", "")[:10] == today or now - at > dt.timedelta(days=POST_DAYS)):
            continue
        try:
            got = _figures(m, story, get)
        except igapi.ApiError as e:  # the others all the same
            print(f"  instagram: sin las cifras de {m.get('permalink')} ({e})")
            continue
        data["media"][m["id"]] = {**old, "kind": "story" if story else "post", "link": m.get("permalink", ""),
                                  "at": at.isoformat(timespec="minutes"), **got,
                                  "read": now.astimezone(MADRID).isoformat(timespec="minutes")}
        n += 1
    return n


def run() -> int:
    data = load()
    n = update(data)
    save(data)
    return n


def _code(link: str) -> str:
    return link.rstrip("/").split("/")[-1]


def rows(con, data: dict, items: list[dict]) -> list[dict]:
    """One row per post or story for Grafana, the newest first, with the show's style and province."""
    from .metrics import STYLE_EN, STYLES, styles_of
    known = {_code(i["done"]): i for i in items if i.get("done") and i["done"] != "ok"}
    out = []
    for m in sorted(data["media"].values(), key=lambda m: m["at"], reverse=True):
        i = known.get(_code(m["link"]), {})
        r = con.execute("SELECT genres, province FROM events WHERE key=?", (i.get("key"),)).fetchone()
        styles = sorted(styles_of(r[0]) - {"otros"}) if r else []
        names = [STYLES.get(g, g) for g in styles]
        out.append({"day": m["at"][:10], "title": i.get("title") or "—",
                    "kind": "Story" if m["kind"] == "story" else "Publicación",
                    "kind_en": "Story" if m["kind"] == "story" else "Post",
                    "style": ", ".join(names) or "—", "style_en": ", ".join(STYLE_EN.get(n, n) for n in names) or "—",
                    "province": (r and r[1]) or "—",
                    **{k: m.get(k) for k in (*FIGURES, "invited", "accepted")}})
    return out
