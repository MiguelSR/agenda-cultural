"""Tell Bing (and the other IndexNow engines: Yandex, Seznam, Naver…) which pages changed.

ChatGPT, Copilot and other assistants search with Bing's index, so new show pages should reach it
quickly (owner, 2026-12-06, for GEO). IndexNow is a free ping: POST the changed URLs with a key; the
engine checks the key at https://agendaunderground.es/<key>.txt (site/<key>.txt, committed; the key
is public by design). Run after a deploy (daily.yml), reading the live sitemap: the home page, the
province pages and the shows whose page changed in the last day.

    python -m agenda.indexnow [--days 1] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import urllib.request

KEY = "dceb88d619d0509364e701779a14f811"
HOST = "agendaunderground.es"
SITE_URL = f"https://{HOST}/"
ENDPOINT = "https://api.indexnow.org/indexnow"
UA = "agenda-underground (+https://agendaunderground.es/)"


def changed_urls(sitemap: str, days: int) -> list[str]:
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    urls = []
    for block in re.findall(r"<url>(.*?)</url>", sitemap, re.S):
        loc = re.search(r"<loc>(.*?)</loc>", block)
        mod = re.search(r"<lastmod>(.*?)</lastmod>", block)
        if loc and (not mod or mod[1] >= since):  # no lastmod: home and province pages, daily
            urls.append(loc[1].replace("&amp;", "&"))
    return urls


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30)
    if get(f"{SITE_URL}{KEY}.txt").read().decode().strip() != KEY:
        raise SystemExit("IndexNow: the key file isn't live yet")
    urls = changed_urls(get(f"{SITE_URL}sitemap.xml").read().decode(), a.days)[:10000]
    print(f"IndexNow: {len(urls)} direcciones")
    if a.dry_run or not urls:
        return
    body = json.dumps({"host": HOST, "key": KEY, "keyLocation": f"{SITE_URL}{KEY}.txt", "urlList": urls}).encode()
    req = urllib.request.Request(ENDPOINT, body, {"Content-Type": "application/json; charset=utf-8", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        print(f"IndexNow: respuesta {r.status}")  # 200 ok, 202 accepted (key being verified)


if __name__ == "__main__":
    main()
