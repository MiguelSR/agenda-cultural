"""Subgenres: the words people search with ("grindcore Madrid", "techno Bilbao", "stoner Granada").

The site's styles (config.STYLES) are broad on purpose, for usable filters; searches use subgenres
(owner, 2026-12-06). Each show gets subgenre tags from Claude (a free `subgenres` field in the
extraction prompts, stored in events.tags) and, for every show old or new, from this dictionary run
over its title, bill and description, with code. Only subgenres in the site's scope: no trap or
reggaeton (commercial music is outside the site), so they never get a page.

Used for: tags on show cards and pages (schema.org `genre`), the agenda's search ("techno" finds
Electrónica shows tagged techno), the intro of style pages and the nationwide subgenre pages.
"""
from __future__ import annotations

import json
import re
import unicodedata

# slug: (label, parent style, regex over accent-free lowercase text)
SUB: dict[str, tuple[str, str, str]] = {
    # metal
    "death-metal": ("death metal", "metal", r"\b(brutal )?death ?metal\b|\bdeath\b(?= ?(/|y|and|,) ?(black|thrash|doom|grind))"),
    "black-metal": ("black metal", "metal", r"\bblack ?metal\b|\bblackened\b|\bdsbm\b"),
    "doom": ("doom", "metal", r"\bdoom\b"),
    "sludge": ("sludge", "metal", r"\bsludge\b"),
    "stoner": ("stoner", "metal", r"\bstoner\b|\bdesert rock\b"),
    "thrash": ("thrash metal", "metal", r"\bthrash\b"),
    "heavy-metal": ("heavy metal", "metal", r"\bheavy metal\b|\bheavy clasico\b|\bnwobhm\b|\bheavy\b(?= (y|and|,) )"),
    "speed-metal": ("speed metal", "metal", r"\bspeed ?metal\b"),
    "power-metal": ("power metal", "metal", r"\bpower ?metal\b"),
    "grindcore": ("grindcore", "metal", r"\bgrind(core)?\b|\bgoregrind\b|\bpowerviolence\b"),
    "metalcore": ("metalcore", "metal", r"\bmetalcore\b"),
    "deathcore": ("deathcore", "metal", r"\bdeathcore\b"),
    "nu-metal": ("nu metal", "metal", r"\bnu[ -]?metal\b"),
    "post-metal": ("post-metal", "metal", r"\bpost[ -]?metal\b"),
    "prog-metal": ("metal progresivo", "metal", r"\bmetal progresivo\b|\bprog(ressive)? metal\b|\bdjent\b"),
    "folk-metal": ("folk metal", "metal", r"\b(folk|pagan|viking) ?metal\b"),
    "drone": ("drone", "metal", r"\bdrone\b"),
    # hardcore and punk
    "crust": ("crust", "punk", r"\bcrust\b|\bd-?beat\b"),
    "oi": ("oi!", "punk", r"\boi!|\bstreet ?punk\b"),
    "anarcopunk": ("anarcopunk", "punk", r"\banarco[ -]?punk\b"),
    "skate-punk": ("skate punk", "punk", r"\bskate ?punk\b|\bmelodic hardcore\b|\bhardcore melodico\b"),
    "pop-punk": ("pop punk", "punk", r"\bpop[ -]?punk\b"),
    "ska": ("ska", "reggae", r"\bska\b"),
    "hardcore": ("hardcore", "punk", r"(?<!post )(?<!post-)(?<!melodic )\bhardcore\b(?! (punk|techno|melodico))"),
    "hardcore-punk": ("hardcore punk", "punk", r"\bhardcore punk\b|\bhc ?punk\b|\bnyhc\b|\bbeatdown\b|\byouth crew\b"),
    "emo": ("emo", "punk", r"\bemo\b"),
    "screamo": ("screamo", "punk", r"\bscreamo\b|\bskramz\b"),
    "post-hardcore": ("post-hardcore", "punk", r"\bpost[ -]?hardcore\b"),
    "math-rock": ("math rock", "indie", r"\bmath[ -]?rock\b"),
    # post-punk and noise
    "post-punk": ("post-punk", "postpunk", r"\bpost[ -]?punk\b"),
    "noise": ("noise", "postpunk", r"\bnoise( rock)?\b"),
    "shoegaze": ("shoegaze", "postpunk", r"\bshoegaze\b"),
    "darkwave": ("darkwave", "postpunk", r"\b(dark|cold|minimal) ?wave\b"),
    "gothic": ("rock gótico", "postpunk", r"\bgoth\b|\bgotic[oa]s?\b|\bdeathrock\b"),
    "industrial": ("industrial", "postpunk", r"(?<!poligono )(?<!nave )\bindustrial\b(?! (de|del|park))"),
    "ebm": ("EBM", "electronica", r"\bebm\b"),
    # indie and rock
    "psych": ("psicodelia", "rock", r"\bpsicodel\w*|\bpsych\w*|\bkrautrock\b"),
    "post-rock": ("post-rock", "indie", r"\bpost[ -]?rock\b"),
    "dream-pop": ("dream pop", "indie", r"\bdream ?pop\b"),
    "lo-fi": ("lo-fi", "indie", r"\blo-?fi\b"),
    "garage": ("garage", "rock", r"\bgarage\b"),
    "rockabilly": ("rockabilly", "rock", r"\brockabilly\b|\bpsychobilly\b"),
    "surf": ("surf", "rock", r"\bsurf\b"),
    "rock-and-roll": ("rock and roll", "rock", r"\brock ?(and|&|n|'n') ?roll\b"),
    "hard-rock": ("hard rock", "rock", r"\bhard ?rock\b"),
    "rock-urbano": ("rock urbano", "rock", r"\brock urbano\b"),
    "blues": ("blues", "jazz", r"\bblues\b"),
    # jazz, soul
    "free-jazz": ("free jazz", "jazz", r"\bfree ?jazz\b|\bimprovisacion libre\b|\bfree improv\w*"),
    "swing": ("swing", "jazz", r"\bswing\b"),
    "soul": ("soul", "jazz", r"\bsoul\b"),
    "funk": ("funk", "jazz", r"\bfunk(y)?\b"),
    # electronic
    "techno": ("techno", "electronica", r"\btechno\b"),
    "house": ("house", "electronica", r"\b(deep |tech )?house\b(?! (party|of))"),
    "trance": ("trance", "electronica", r"\b(psy)?trance\b(?! (de|del|en))"),
    "drum-and-bass": ("drum and bass", "electronica", r"\bdrum ?(and|&|n|'n') ?bass\b|\bdnb\b|\bjungle\b"),
    "dubstep": ("dubstep", "electronica", r"\bdubstep\b|\bbass music\b"),
    "breakbeat": ("breakbeat", "electronica", r"\bbreakbeat\b|\bbreaks\b"),
    "ambient": ("ambient", "electronica", r"\bambient\b"),
    "synthwave": ("synthwave", "electronica", r"\bsynth ?wave\b|\bsynth ?pop\b"),
    "electro": ("electro", "electronica", r"\belectro\b(?![ -]?(pop|swing))"),
    "experimental": ("experimental", "electronica", r"\bexperimental\b"),
    # folk
    "cantautor": ("cantautor", "folk", r"\bcantautor(a|es|as)?\b"),
    "celta": ("música celta", "folk", r"\bcelta\b|\bfolk celta\b"),
    "country": ("country", "folk", r"\bcountry\b|\bbluegrass\b|\bamericana\b"),
    # hip hop
    "rap": ("rap", "hiphop", r"\brap\b|\bhip[ -]?hop\b"),
    "boom-bap": ("boom bap", "hiphop", r"\bboom ?bap\b"),
    "freestyle": ("freestyle", "hiphop", r"\bfreestyle\b|\bbatalla de gallos\b"),
    # others
    "reggae": ("reggae", "reggae", r"\breggae\b|\broots\b(?= reggae)|\bdub\b"),
    "cumbia": ("cumbia", "latina", r"\bcumbia\b"),
    "afrobeat": ("afrobeat", "otros", r"\bafro ?beat\b"),
    "rumba": ("rumba", "flamenco", r"\brumba\b"),
}
_RX = {k: re.compile(v[2]) for k, v in SUB.items()}


def _plain(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def find(text: str) -> list[str]:
    t = _plain(text)
    return [k for k, rx in _RX.items() if rx.search(t)]


def of_event(r) -> list[str]:
    """Subgenres of a show (sqlite row or dict): Claude's tags and the dictionary over its texts."""
    g = lambda k: r[k] if k in r.keys() else None
    arts = g("artists")
    arts = json.loads(arts) if isinstance(arts, str) else (arts or [])
    tags = g("tags")
    tags = json.loads(tags) if isinstance(tags, str) else (tags or [])
    desc = g("description") or ""
    srcs = g("sources")
    srcs = json.loads(srcs) if isinstance(srcs, str) else (srcs or [])
    if srcs and all(x.get("type") == "cc" for x in srcs):
        desc = ""  # conciertos.club's "description" is its category ("Jazz/Swing"): says nothing of the show
    # names are left out: a band called "Doom", a venue called "Fun House" or "Industrial Copera"
    text = " | ".join([g("title") or "", desc, " | ".join(tags)])
    for a in [*arts, g("venue") or ""]:
        text = re.sub(re.escape(a), " ", text, flags=re.I) if len(a) > 2 else text
    return find(text)


def label(k: str) -> str:
    return SUB[k][0]
