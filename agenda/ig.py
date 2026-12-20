"""Anonymous, slow Instagram access: one page request per profile (bio + 12 latest posts).

Pacing state lives in data/ig_pace.json so every process (discovery, daily refresh, manual
checks) shares it: at most one request every IG_MIN_GAP (+jitter) seconds, and after a block
(401/429/"please wait") nothing is requested until the cooldown ends. Never bypass it — a burst
gets the owner's IP blocked, browser included (same lesson as Metal Atlas with iTunes).
"""
from __future__ import annotations

import fcntl
import json
import random
import re
import time
from dataclasses import dataclass, field

import instaloader
from instaloader.exceptions import (BadResponseException, ConnectionException,
                                    LoginRequiredException, QueryReturnedNotFoundException)

from . import budget, metrics
from .config import IG_COOLDOWN, IG_JITTER, IG_MIN_GAP, NO_ANON, PACE_FILE

IG_EPOCH_MS = 1314220021721
MENTION_RE = re.compile(r"(?<![\w.])@([A-Za-z0-9_](?:[A-Za-z0-9_.]{0,28}[A-Za-z0-9_])?)")


class Blocked(Exception):
    """Instagram is throttling us; the cooldown has been recorded."""


class Unreachable(Exception):
    """Instagram failed for a moment (5xx, timeout): the account stays as it was and is asked again later
    (owner, 2026-12-14: @pecho_cuchillo was marked missing after a 503)."""


class NotFound(Exception):
    pass


class Private(Exception):
    pass


class LoginWall(Exception):
    """Instagram answered this request with its login page. Not a private account: public profiles
    get it too when Instagram is wary of anonymous traffic, so retry later."""


class Elsewhere(Exception):
    """Not read here: on GitHub (AGENDA_NO_ANON, owner, 2026-12-18: "no quiero depender de mi ordenador") the
    anonymous page is never asked, since Instagram sends datacenter IPs to its login page; what the API can't read
    is left to the Mac's anonymous lane (agenda/home.py). `pro` is False when the API said it is a personal account."""
    def __init__(self, username: str, pro: bool | None):
        super().__init__(username)
        self.pro = pro


FULL_WAIT, FULL_WAIT_MAX = 600, 2.5 * 3600  # on GitHub, Meta's hourly limit is waited for (10 min at a time, 2.5 h at most per batch of reads: a GitHub job has 6 h)
WALLS_TO_BLOCK = 3      # consecutive login walls are treated as a block (cooldown)


@dataclass
class Profile:
    username: str
    full_name: str = ""
    bio: str = ""
    followers: int | None = None
    external_url: str | None = None
    # The Facebook page linked to the account: only professional accounts can link one (owner, 2026-12-12, weighing
    # the official API, which reads professional accounts only). Anonymous page data has no "is_business" field.
    fb_page: str = ""
    via: str = "anon"           # "api": Meta's Business Discovery (igapi.py), "anon": the anonymous page
    pro: bool | None = None     # the API answered (True) or said it isn't a professional account (False)
    posts: list[dict] = field(default_factory=list)


def _read_state() -> dict:
    try:
        return json.loads(PACE_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {"last": 0, "cooldown_until": 0, "strikes": 0}


def _write_state(st: dict) -> None:
    PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PACE_FILE.write_text(json.dumps(st))


def cooldown_left() -> float:
    return max(0.0, _read_state().get("cooldown_until", 0) - time.time())


def _wait_turn() -> None:
    """Block until this process may send the next request, then claim the slot."""
    PACE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(PACE_FILE.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        st = _read_state()
        if st.get("cooldown_until", 0) > time.time():
            raise Blocked(f"cooling down for {int(st['cooldown_until'] - time.time())} s")
        wait = st.get("last", 0) + IG_MIN_GAP + random.uniform(0, IG_JITTER) - time.time()
        if wait > 0:
            time.sleep(wait)
        st["last"] = time.time()
        _write_state(st)


def _record(ok: bool) -> None:
    st = _read_state()
    if ok:
        st["strikes"] = 0
        st["walls"] = 0
    else:
        st["strikes"] = st.get("strikes", 0) + 1
        st["cooldown_until"] = time.time() + IG_COOLDOWN * 2 ** (st["strikes"] - 1)
    _write_state(st)


_loader: instaloader.Instaloader | None = None


def _context():
    global _loader
    if _loader is None:
        _loader = instaloader.Instaloader(max_connection_attempts=1, quiet=True)
    return _loader.context


def post_time(pk: str | int) -> float:
    return ((int(pk) >> 23) + IG_EPOCH_MS) / 1000


def mentions(text: str) -> list[str]:
    out = []
    for m in MENTION_RE.findall(text or ""):
        m = m.lower().rstrip(".")
        if m not in out:
            out.append(m)
    return out


def authors(node: dict, username: str) -> list[str]:
    """Other authors of a post shown on this profile (owner, 2026-12-07: Cavernal Producciones' collab
    posts appeared on VOUL's and Casa Juglar's profiles, "Photo by CAVERNAL PRODUCCIONES", while the
    caption only said "Organiza Cavernal Producciones" with no @mention): the post's owner when it isn't
    this profile, and its co-authors. They count as mentions for discovery."""
    out = []
    for u in [node.get("user") or node.get("owner") or {}, *(node.get("coauthor_producers") or [])]:
        name = (u.get("username") or "").lower() if isinstance(u, dict) else ""
        if name and name != username.lower() and name not in out:
            out.append(name)
    return out


def fetch(username: str) -> Profile:
    """Meta's official API first (professional accounts, igapi.py; owner, 2026-12-12), else the anonymous page."""
    from . import igapi
    pro = None
    if igapi.configured():
        try:
            prof = igapi.fetch(username)
            prof.pro = True
            return prof
        except igapi.NotPro:
            pro = False
        except igapi.Unavailable as e:
            print(f"  · API de Instagram no disponible ({str(e)[:120]}); se pide anónimamente")
    prof = fetch_anon(username)
    prof.pro = pro
    return prof


def fetch_many(users, personal=frozenset()):
    """Yield (username, Profile or the exception it raised) for every user, in the order they finish.
    Two lanes at once (owner, 2026-12-13): Meta's API (2 s apart under 70% of its hourly limit) and the
    anonymous page (≥90 s apart, as always: one request at a time). The API lane takes the accounts in
    order; what it can't read (personal, unavailable) goes to the anonymous lane, which also takes the
    accounts already known to be personal (`personal`, accounts.pro=0) without asking the API.
    Only network work runs in the lanes: the caller writes to the database. Stop consuming early and
    the lanes stop after their current request."""
    import queue
    import threading
    from . import igapi
    results, anon_q, stop = queue.Queue(), queue.Queue(), threading.Event()
    users = list(users)

    def api_lane():
        said, deadline = False, time.time() + FULL_WAIT_MAX
        try:
            for u in users:
                if stop.is_set():
                    break
                if u in personal or not igapi.configured():
                    anon_q.put((u, False if u in personal else None))
                    continue
                try:
                    while True:
                        try:
                            prof = igapi.fetch(u)
                            break
                        except igapi.Full:
                            # on GitHub nothing else reads these accounts: wait for the rolling hour rather than
                            # pass the rest on (2026-12-19: discovery read 11 accounts, 157 were left for the Mac)
                            if not NO_ANON or time.time() > deadline or stop.wait(FULL_WAIT):
                                raise
                    prof.pro = True
                    results.put((u, prof))
                except igapi.NotPro:
                    anon_q.put((u, False))
                except igapi.Unavailable as e:
                    if not said:
                        print(f"  · API de Instagram no disponible ({str(e)[:120]}); se pide anónimamente")
                        said = True
                    anon_q.put((u, None))
                except Exception as e:  # noqa: BLE001 - reported to the caller like any other outcome
                    results.put((u, e))
        finally:
            anon_q.put(None)

    def anon_lane():
        halt = None  # a block or a spent budget: the rest are reported with it, not asked
        try:
            while (item := anon_q.get()) is not None:
                u, pro = item
                if halt or stop.is_set():
                    results.put((u, halt or Blocked("detenido")))
                    continue
                if NO_ANON:
                    results.put((u, Elsewhere(u, pro)))
                    continue
                try:
                    prof = fetch_anon(u)
                    prof.pro = pro
                    results.put((u, prof))
                except (Blocked, budget.Exhausted) as e:
                    halt = e
                    results.put((u, e))
                except Exception as e:  # noqa: BLE001
                    results.put((u, e))
        finally:
            results.put(None)

    lanes = [threading.Thread(target=f, daemon=True) for f in (api_lane, anon_lane)]
    for t in lanes:
        t.start()
    try:
        while (r := results.get()) is not None:
            yield r
    finally:
        stop.set()


def fetch_post(code: str) -> dict:
    """One post by its shortcode, from its public page (one request, paced like the rest; owner, 2026-12-20: a post the
    owner pastes that we don't keep). The same fields as a Profile's posts, plus "username"."""
    budget.take("ig")
    _wait_turn()
    metrics.count("ig_anon")
    try:
        page = _context().get_page_data(f"p/{code}/")
    except QueryReturnedNotFoundException:
        _record(True)
        raise NotFound(code)
    except LoginRequiredException:
        metrics.count("ig_walls")
        raise LoginWall(code)
    except (ConnectionException, BadResponseException) as e:
        msg = str(e)
        if re.search(r"429|401|wait a few minutes|rate limit|checkpoint|login", msg, re.I):
            _record(False)
            raise Blocked(msg[:200])
        _record(True)
        raise Unreachable(f"{code}: {msg[:200]}")
    _record(True)
    m = next((d["xig_polaris_media"] for d in page if isinstance(d.get("xig_polaris_media"), dict)), None)
    m = (m or {}).get("if_not_gated_logged_out") or m
    if not m or not (m.get("user") or {}).get("username"):
        raise NotFound(code)
    user = m["user"]["username"]
    cap = m.get("caption")
    cap = (cap.get("text") if isinstance(cap, dict) else cap) or ""
    return {"shortcode": code, "username": user, "taken_at": m.get("taken_at") or (post_time(m["pk"]) if m.get("pk") else None),
            "caption": cap, "alt": m.get("accessibility_caption") or "", "image_url": m.get("display_uri"),
            "mentions": authors(m, user) + [x for x in mentions(cap) if x not in authors(m, user)]}


def fetch_anon(username: str) -> Profile:
    """One request: profile page data with bio and the latest 12 posts."""
    budget.take("ig")
    _wait_turn()
    metrics.count("ig_anon")
    try:
        page = _context().get_page_data(f"{username}/")
    except QueryReturnedNotFoundException:
        _record(True)
        raise NotFound(username)
    except LoginRequiredException:
        st = _read_state()
        metrics.count("ig_walls")
        st["walls"] = st.get("walls", 0) + 1
        _write_state(st)
        if st["walls"] >= WALLS_TO_BLOCK:
            _record(False)
            raise Blocked(f"{st['walls']} redirecciones seguidas al login")
        raise LoginWall(username)
    except (ConnectionException, BadResponseException) as e:
        msg = str(e)
        if re.search(r"429|401|wait a few minutes|rate limit|checkpoint|login", msg, re.I):
            _record(False)
            raise Blocked(msg[:200])
        _record(True)
        if re.search(r"\b5\d\d\b|timed? ?out|temporarily|connection (reset|aborted|refused)", msg, re.I):
            raise Unreachable(f"{username}: {msg[:200]}")
        raise NotFound(f"{username}: {msg[:200]}")
    _record(True)
    users = [d["xig_user_by_username"] for d in page if isinstance(d.get("xig_user_by_username"), dict)]
    if not users:
        raise NotFound(username)
    info = next((u for u in users if "biography" in u or "full_name" in u), {})
    timeline = next((u["polaris_ordered_timeline_connection"] for u in users
                     if "polaris_ordered_timeline_connection" in u), None)
    if info.get("is_private"):
        raise Private(username)
    links = [b.get("url") for b in (info.get("bio_links") or []) if b.get("url")]
    prof = Profile(username=username, full_name=info.get("full_name") or "", bio=info.get("biography") or "",
                   followers=info.get("follower_count"), external_url=links[0] if links else None,
                   fb_page=(((info.get("linked_fb_info") or {}).get("linked_fb_page") or {}).get("name") or ""))
    for e in (timeline or {}).get("edges", []):
        n = e.get("node") or {}
        cap = ((n.get("caption") or {}).get("text")) or ""
        prof.posts.append({
            "shortcode": n.get("code"), "taken_at": post_time(n["pk"]) if n.get("pk") else None,
            "caption": cap, "alt": n.get("accessibility_caption") or "",
            "image_url": n.get("display_uri"), "mentions": authors(n, username) + [
                m for m in mentions(cap) if m not in authors(n, username)],
        })
    return prof
