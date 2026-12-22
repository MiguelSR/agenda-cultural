"""Builds agenda/words/words.txt.gz, the dictionary handles.py uses to tell an account from a word.

    python tools/build-words.py <folder of an unpacked wordfreq wheel>    (needs msgpack; run once in a while, by hand)

wordfreq's large lists of Spanish, Catalan, English, Portuguese (near Galician), French and Italian, plus the lowercase
words of our own posts that carry their @ (there a bare word is a word), used by two accounts or more. No accents, a-z only.
"""
import gzip
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import msgpack

sys.path.insert(0, str(Path(__file__).parent.parent))
from agenda.config import DB_PATH, ROOT  # noqa: E402
from agenda.db import _plain  # noqa: E402
from agenda.handles import NOISE  # noqa: E402

words = set()
for lang in ("es", "ca", "en", "pt", "fr", "it"):
    data = msgpack.unpackb(gzip.open(Path(sys.argv[1]) / f"wordfreq/data/large_{lang}.msgpack.gz").read(), raw=False)
    words |= {_plain(w) for band in data[1:] for w in band}
own = defaultdict(set)
con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
for u, cap in con.execute("SELECT username, caption FROM posts WHERE caption LIKE '%@%'"):
    text = re.sub(r"@[\w.]+", " ", NOISE.sub(" ", cap))
    for w in set(re.findall(r"(?<![\w.])[^\W\d_]+(?!\w)", text)):
        if w == w.lower():
            own[_plain(w)].add(u)
ours = {r[0] for r in con.execute("SELECT username FROM accounts")}  # 'wurlitzerballroom', written without its @
words |= {w for w, us in own.items() if len(us) >= 2 and w not in ours}
words = sorted(w for w in words if re.fullmatch(r"[a-z]{4,30}", w))
out = ROOT / "agenda" / "words" / "words.txt.gz"
with open(out, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, compresslevel=9) as g:
    g.write("\n".join(words).encode())
print(len(words), "palabras,", out.stat().st_size // 1024, "KB")
