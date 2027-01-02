"""Tell Bing (and the other IndexNow engines: Yandex, Seznam, Naver…) which pages changed.

ChatGPT, Copilot and other assistants search with Bing's index, so new show pages should reach it
quickly (owner, 2026-12-06, for GEO). IndexNow is a free ping: POST the changed URLs with a key; the
engine checks the key at https://agendaunderground.es/<key>.txt (site/<key>.txt, committed; the key
is public by design). Run after a deploy (daily.yml), reading the live pages-seen.json (changes.py): the
home page and the pages whose content changed since the last time (owner, 2026-12-22; until then ~6,700
addresses each time, half of them unchanged).

    python -m agenda.indexnow [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.parse
import urllib.request

KEY = "dceb88d619d0509364e701779a14f811"
HOST = "agendaunderground.es"
SITE_URL = f"https://{HOST}/"
ENDPOINT = "https://api.indexnow.org/indexnow"
UA = "agenda-underground (+https://agendaunderground.es/)"


def changed_urls(state: dict) -> list[str]:
    """Changed, and gone: Bing wants to hear of dead links too (owner, 2027-01-02)."""
    when = {p: w for p, (_, w) in state["pages"].items()} | state.get("gone", {})
    return [SITE_URL] + [SITE_URL + urllib.parse.quote(p) for p, w in when.items() if w > state["since"]]


def live_state(get, run: str, tries: int = 24) -> dict:
    """The deployed memory; GitHub Pages can serve the one before for up to 10 minutes: wait for this run's."""
    for i in range(tries):
        state = json.loads(get(f"{SITE_URL}pages-seen.json").read())
        if not run or state["run"] == run:
            return state
        time.sleep(30)
    raise SystemExit("IndexNow: the live site isn't this run's yet")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30)
    if get(f"{SITE_URL}{KEY}.txt").read().decode().strip() != KEY:
        raise SystemExit("IndexNow: the key file isn't live yet")
    urls = changed_urls(live_state(get, os.environ.get("GITHUB_RUN_ID", "")))[:10000]
    print(f"IndexNow: {len(urls)} direcciones")
    if a.dry_run or not urls:
        return
    body = json.dumps({"host": HOST, "key": KEY, "keyLocation": f"{SITE_URL}{KEY}.txt", "urlList": urls}).encode()
    req = urllib.request.Request(ENDPOINT, body, {"Content-Type": "application/json; charset=utf-8", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        print(f"IndexNow: respuesta {r.status}")  # 200 ok, 202 accepted (key being verified)


if __name__ == "__main__":
    main()
