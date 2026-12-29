"""When did each generated page really change? (owner, 2026-12-22)

Every build writes every page again, and the sitemap said "changed today" for all of them (~3,400 band, venue,
style and province pages; shows by `updated_at`, which moves whenever a source is read again), so Bing was sent
~6,700 addresses several times a day. Now each page has a fingerprint of what a reader sees; its date moves only
when that changes. GitHub's build can't keep anything (it never uploads the database), so the memory is a file of
the site itself, pages-seen.json: daily.yml brings the live one to data/ before building, and the build writes the
next. A deploy that doesn't go live leaves the live memory as it was, so nothing is lost.

    {"run": GitHub's run, "since": the last build that told Bing, "pinged": the same after this one,
     "pages": {path: [fingerprint, when it changed (UTC)]}}

indexnow.py sends the pages changed after `since`.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re

from .config import DATA, SITE

NAME = "pages-seen.json"
# what changes without the page changing: header and footer, the province's other shows that day, the page's own date
_SKIP = re.compile(r'<(header|footer) data-nosnippet>.*?</\1>|<p class="follow" data-nosnippet>.*?</p>|<h2>Ese día en .*?</ul>|<(script|style)\b.*?</\2>'
                   r'|<time datetime=.*?</time>', re.S)
_DATED = re.compile(r'("@type": "WebPage", "url": "[^"]*", "dateModified": ")[^"]*')


def fingerprint(html: str) -> str:
    """Of the text a reader sees, the title, the description and the pictures; not of the design or the markup."""
    head, _, body = html.partition("<body>")
    body = _SKIP.sub(" ", body)
    parts = re.findall(r"<title>(.*?)</title>", head, re.S) + re.findall(r'<meta name="description" content="([^"]*)"', head)
    parts += re.findall(r'<img src="([^"]*)"', body) + [re.sub(r"<[^>]+>", " ", body)]
    return hashlib.sha1(" ".join(" ".join(parts).split()).encode()).hexdigest()[:10]


def _load() -> dict | None:
    try:
        old = json.loads((DATA / NAME).read_text())
        return old if isinstance(old["pages"], dict) and old["pinged"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def stamp(paths: dict[str, float | None], now: str | None = None) -> dict[str, str]:
    """{path: when it last changed} for these indexed pages, already written in SITE. The value given is the date to
    start from (Unix time) when there is no memory yet. Also puts the date in each page's `dateModified`."""
    now = now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    old = _load()
    seen = old["pages"] if old else {}
    pages = {}
    for path, first in paths.items():
        f = SITE / (path + "index.html" if path.endswith("/") else path + ".html")
        html = f.read_text()
        fp, was = fingerprint(html), seen.get(path)
        if was and was[0] == fp:
            when = was[1]
        elif old or not first:
            when = now
        else:
            when = dt.datetime.fromtimestamp(first, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        pages[path] = [fp, when]
        dated = _DATED.sub(lambda m: m[1] + when, html, count=1)
        if dated != html:
            f.write_text(dated)
    since = old["pinged"] if old else now  # without memory everything would look new: nothing is sent
    state = {"run": os.environ.get("GITHUB_RUN_ID", ""), "since": since,
             "pinged": now if os.environ.get("AGENDA_PING") else since, "pages": pages}
    (SITE / NAME).write_text(json.dumps(state, ensure_ascii=False, separators=(",", ":")))
    return {p: when for p, (_, when) in pages.items()}
