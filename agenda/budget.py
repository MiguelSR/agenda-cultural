"""Daily budgets shared by every process (daily run, manual commands): Claude calls, WebSearch lookups,
Instagram requests and websites read for the first time.

A second run on the same day (manual + launchd) used to spend everything twice. Usage lives in
data/budget.json (with a lock, like the Instagram pacing) and resets at midnight. When a budget is
spent, `take` raises Exhausted and that step stops; the rest of the daily run goes on.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import sqlite3

from . import metrics
from .config import DATA

FILE = DATA / "budget.json"

# Per day. Override with AGENDA_BUDGET_<KIND>=n (e.g. AGENDA_BUDGET_CLAUDE=800).
LIMITS = {
    "claude": 800,      # claude -p calls of any kind (on the owner's subscription); 400 until 2026-12-12; 1,000 while
                        # the queue of new websites is emptied (`for_the_queue`)
    "websearch": 40,    # of those, the ones with WebSearch (website and handle lookups); 20 until
                        # 2026-12-05, raised to find busy venues' websites (replacing conciertos.club)
    "ig": 400,          # Instagram profile requests (also paced, ≥ 90 s apart)
    "new_sites": 60,    # websites read for the first time (each can mean 30 pages); 8 until 2026-12-05, 25 until
                        # 2026-12-23 (130 waiting, Kubik since the 7th)
}
NAMES = {"claude": "llamadas a Claude", "websearch": "búsquedas web", "ig": "peticiones a Instagram",
         "new_sites": "webs nuevas leídas"}


class Exhausted(Exception):
    """Today's budget for this kind is spent."""


def limit(kind: str) -> int:
    return int(os.environ.get(f"AGENDA_BUDGET_{kind.upper()}", LIMITS[kind]))


QUEUE_CLAUDE, QUEUE_UNTIL = 1000, "2026-12-31"


def for_the_queue(con, today: str | None = None) -> int:
    """1,000 Claude calls today only while more websites wait to be read than a few days bring, and never past that date
    (owner, 2026-12-23: "cuando vaciemos la cola vuelves a bajar el tope"); else the usual limit. Run as each day starts."""
    try:
        waiting = con.execute("SELECT COUNT(*) FROM venue_sites WHERE last_crawled IS NULL").fetchone()[0]
    except sqlite3.OperationalError:  # a new database
        waiting = 0
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FILE.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        st = _read()
        # the day keeps the limit it began with: its second part starts once the first has read the queue
        if st.get("queue") or (waiting > 20 and (today or dt.date.today().isoformat()) <= QUEUE_UNTIL):
            LIMITS["claude"] = QUEUE_CLAUDE
            st["queue"] = True
            FILE.write_text(json.dumps(st))
    return limit("claude")


def _read() -> dict:
    try:
        st = json.loads(FILE.read_text())
    except (FileNotFoundError, ValueError):
        st = {}
    today = dt.date.today().isoformat()
    return st if st.get("day") == today else {"day": today, "used": {}}


def take(kind: str, n: int = 1) -> None:
    """Spend n units of today's budget, or raise Exhausted (spending nothing)."""
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FILE.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        st = _read()
        used = st["used"].get(kind, 0)
        if used + n > limit(kind):
            raise Exhausted(f"tope diario de {NAMES.get(kind, kind)} alcanzado ({limit(kind)})")
        st["used"][kind] = used + n
        FILE.write_text(json.dumps(st))
    if kind in ("websearch", "new_sites"):  # the others are counted where they happen
        metrics.count(kind, n)


def try_take(kind: str) -> bool:
    try:
        take(kind)
        return True
    except Exhausted:
        return False


def usage() -> dict[str, tuple[int, int]]:
    used = _read()["used"]
    return {k: (used.get(k, 0), limit(k)) for k in LIMITS}
