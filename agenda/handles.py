"""Accounts named in a caption without their @ (owner, 2026-12-22).

Meta's API gives captions with the @ taken away ('… nuestros amados los_putos_oddballs .'), so the posts it reads had no
mentions and discovery, which lives on them, saw nothing. Here they are told from the words around them:
  1. a lowercase token with a dot or an underscore inside, or digits after letters, is an account;
  2. so is one without them that we already know and is no dictionary word ('salatren');
  3. another that no dictionary has (owner's idea: 'salvardonana') is a suspect: it goes in as a mention, and triage.py
     (Claude, with the sentence around it) says whether it is a word before any request is spent on it.
Basque and Galician aren't in the dictionary: in such texts the third rule asks for the name spelt out nearby too.
Measured on 4,491 posts whose real mentions we have.
"""
from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache

from .config import ROOT
from .db import _plain

_TLD = r"(?:com|es|org|net|cat|eus|gal|info|io|tv|fm|eu|me|co|shop|ly|uk|de|fr|it|pt)"
NOISE = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+|\b[\w-]+(?:\.[\w-]+)*\." + _TLD + r"(?:/\S*|(?![\w.]))|#\w+", re.I)
TOKEN = re.compile(r"(?<![\w./@#&'’-])[a-z0-9_](?:[a-z0-9._]{0,28}[a-z0-9_])?(?![\w/@’'-])")
# 'comprarlas', 'reencontrarnos', 'cartelazo': words no list has, made from one it has
_SUFFIX = re.compile(r"(?:me|te|se|nos|os|lo|la|los|las|le|les|mente|azo|azos|ito|ita|itos|itas|isimo|isima|isimos|isimas)+$")
_BASQUE = set("eta da dira dugu dute ez bat baina gara zara izan izango egin gure zure hau hori ere berri gaur bihar".split())
_GALICIAN = set("unha unhas cos coa coas dun dunha polo pola neste nesta ata moito moita xa mais grazas".split())


@lru_cache(maxsize=1)
def words() -> frozenset[str]:
    return frozenset(gzip.open(ROOT / "agenda" / "words" / "words.txt.gz", "rt").read().split("\n"))


def is_word(w: str) -> bool:
    if w in words():
        return True
    stem = _SUFFIX.sub("", w)
    return len(stem) >= 5 and stem != w and stem in words()


def _spelt(text: str) -> set[str]:
    """Runs of two to six words of the text, joined: 'Salvar Doñana' → 'salvardonana'."""
    ws = re.findall(r"[a-z0-9]+", _plain(text))
    return {"".join(ws[i:j]) for i in range(len(ws)) for j in range(i + 2, min(i + 6, len(ws)) + 1)}


def find(caption: str, known: dict[str, str]) -> list[str]:
    """The accounts a caption without @ names, in order. `known`: usernames we have and their status
    ('word': triage said it is none)."""
    text = NOISE.sub(" ", caption or "")
    bag = set(re.findall(r"[a-z]+", _plain(text)))
    other = len(bag & _BASQUE) >= 2 or len(bag & _GALICIAN) >= 3
    out, spelt = [], None
    for w in TOKEN.findall(text):
        if w in out or known.get(w) == "word" or len(re.findall("[a-z]", w)) < 3:
            continue
        if re.search(r"[._]", w):
            # 'vol.2', 'no.10', '3.ª': an abbreviation; 'a.b.c' initials
            ok = not re.fullmatch(r"[a-z]{1,4}\.\d+|\d+[a-z.]*|(?:[a-z]\.)+[a-z]", w)
        elif re.search(r"\d", w):
            ok = bool(re.match(r"[a-z]{4}", w))
        elif w in known:
            ok = len(w) >= 4 and not is_word(w)
        else:
            ok = len(w) >= 6 and not is_word(w)
            if ok and other:
                spelt = _spelt(text) if spelt is None else spelt
                ok = w in spelt
        if ok:
            out.append(w)
    return out


def usernames(con) -> dict[str, str]:
    return {r[0]: r[1] for r in con.execute("SELECT username, status FROM accounts")}


def backfill(con, days: int = 60) -> int:
    """The posts the API read before this existed."""
    known, n = usernames(con), 0
    for r in con.execute("SELECT shortcode, username, caption FROM posts WHERE via='api' AND mentions='[]' AND caption<>''"
                         " AND taken_at > strftime('%s', 'now') - ?", (days * 86400,)).fetchall():
        if got := [u for u in find(r["caption"], known) if u != r["username"]]:
            con.execute("UPDATE posts SET mentions=? WHERE shortcode=?", (json.dumps(got), r["shortcode"]))
            n += 1
    con.commit()
    return n
