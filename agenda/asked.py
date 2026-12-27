"""Do AI assistants send people here? (owner, 2026-12-27: "¿no puedes hacerlo tú? buscando en claude sin info de esta
sesión… periódicamente para comprobar cómo vamos con respecto a los okrs")

Once a month a clean Claude, with nothing but a web search (no memory, no project, not told who asks), gets the questions
people ask: "conciertos en X" and "conciertos de punk, metal o jazz en X" for TOWNS, and our own name. For each answer:
did the search bring our site (`seen`), does the answer name it (`cited`)? The month's figures stay in metrics.db, the
owner gets them on Telegram beside GOALS and the month before.

It is Claude's search, not ChatGPT's or Google's: a trend to follow, not everybody's answer. The model searches as it
likes, so two runs differ: read the change over months, not a point or two.

The other half, real people (owner, same day: ChatGPT had sent ~200 visits in a week while Claude's search didn't know us):
`visits` keeps each day's visits that came from an assistant (`visitas_chatgpt`…), from our visit counter's public page.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
from collections import Counter
from contextlib import closing
from urllib.parse import urlsplit

from . import budget, llm, metrics
from .config import GOATCOUNTER, USER_AGENT_CC, claude_bin

SITE = "agendaunderground.es"
EVERY = 28  # days
MODEL = "sonnet"
TOWNS = ["Granada", "Málaga", "Madrid", "Barcelona", "Valencia", "Sevilla", "Zaragoza", "Bilbao", "Murcia", "Vigo", "Gijón",
         "A Coruña", "Alicante", "Córdoba", "Valladolid", "Pamplona", "San Sebastián", "Santander", "Almería", "Jerez de la Frontera"]
KINDS = ["punk", "metal", "jazz"]
SYSTEM = ("You are a helpful assistant. Search the web when the answer depends on current information, and name the "
          "websites you used with their links.")
# the owner's OKRs (2026-12-27), % of the answers that name us: from this day on, the goal is…
GOALS = {"escena": [("2027-03-31", 20), ("2027-06-30", 50), ("2027-12-31", 80)],
         "general": [("2027-06-30", 15), ("2027-12-31", 40)],
         "nombre": [("2027-03-31", 100), ("2027-12-31", 100)]}
LABEL = {"general": "«Conciertos en X»", "escena": "«Conciertos de punk, metal o jazz en X»", "nombre": "Nuestro nombre"}


COUNTED_SINCE = "2026-12-20"  # GoatCounter's first day
ASSISTANTS = {"chatgpt": ("ChatGPT", r"chatgpt|openai"), "perplexity": ("Perplexity", r"perplexity"),
              "gemini": ("Gemini", r"gemini\.google|bard\.google"), "copilot": ("Copilot", r"copilot"),
              "claude": ("Claude", r"claude\.ai"), "meta_ai": ("Meta AI", r"meta\.ai")}


def _referrers(day: str, offset: int) -> tuple[Counter, bool]:
    """A page of where a day's visits came from, and whether there are more."""
    q = urllib.parse.urlencode({"widget": 2, "total": 1000, "key": "", "offset": offset, "period-start": day, "period-end": day})
    req = urllib.request.Request(f"https://{GOATCOUNTER}.goatcounter.com/load-widget?{q}",
                                 headers={"User-Agent": USER_AGENT_CC, "X-Requested-With": "XMLHttpRequest"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())
    page = Counter()  # one source can come twice: by its address and by the link's own tag
    for key, n in re.findall(r'data-key="([^"]*)".*?class="col-count">\s*([\d\s.,\u202f]+)<', d["html"], re.S):
        page[key.lower()] += int(re.sub(r"\D", "", n))
    if not offset and not page and "Nothing to display" not in d["html"]:
        raise ValueError("the counter's page has changed")
    return page, bool(page) and d.get("more", True)


def visits(log=print) -> None:
    """Each whole day's visits from an assistant that we don't have yet."""
    have = {d for d, _ in _past("visitas_chatgpt")}
    day, end = dt.date.fromisoformat(COUNTED_SINCE), dt.date.fromisoformat(metrics.today())
    while GOATCOUNTER and day < end:
        if (d := day.isoformat()) not in have:
            refs, offset, more = Counter(), 0, True
            while more and offset < 120:
                page, more = _referrers(d, offset)
                refs, offset = refs + page, offset + 6
                time.sleep(1)
            for k, (_, rx) in ASSISTANTS.items():
                metrics.put(f"visitas_{k}", sum(n for r, n in refs.items() if re.search(rx, r)), d)
            log(f"  {d}: {sum(n for r, n in refs.items() if re.search(ASSISTANTS['chatgpt'][1], r))} visitas desde ChatGPT")
        day += dt.timedelta(days=1)


def visits_line(today: str) -> str:
    """The last EVERY days' visits from assistants, beside the EVERY before when we have them whole."""
    now = dt.date.fromisoformat(today)
    cut, old = ((now - dt.timedelta(days=EVERY * i)).isoformat() for i in (1, 2))
    got, was, first = {}, 0, None
    for k, (name, _) in ASSISTANTS.items():
        past = _past(f"visitas_{k}")
        first = min([d for d, _ in past] + ([first] if first else []), default=None)
        got[name] = sum(v for d, v in past if cut <= d < today)
        was += sum(v for d, v in past if old <= d < cut)
    if not first:
        return ""
    d = dt.date.fromisoformat(max(first, cut))
    who = ", ".join(f"{n} {v:.0f}" for n, v in sorted(got.items(), key=lambda x: -x[1]) if v)
    out = f"\nVisitas desde asistentes, del {d.day}/{d.month} a ayer: {sum(got.values()):.0f}" + (f" ({who})." if who else ".")
    return out + (f" En los {EVERY} días de antes: {was:.0f}." if first <= old else "")


def questions() -> list[tuple[str, str]]:
    return ([("general", f"dime conciertos en {t}") for t in TOWNS]
            + [("escena", f"conciertos de {KINDS[i % len(KINDS)]} en {t}") for i, t in enumerate(TOWNS)]
            + [("nombre", "qué es la web Agenda Underground de conciertos en España"),
               ("nombre", "agenda underground conciertos")])


def read(stream: str) -> dict:
    """What a `claude -p --output-format stream-json` run searched and answered."""
    found, answer = [], ""
    for line in stream.split("\n"):
        if not line.strip():
            continue
        d = json.loads(line)
        if d.get("type") == "user":
            found += re.findall(r'https?://[^\s"\\<>)\]]+', json.dumps(d.get("message"), ensure_ascii=False))
        elif d.get("type") == "result":
            if d.get("is_error"):
                raise RuntimeError(str(d.get("result"))[:300])
            answer = d.get("result") or ""
    host = lambda u: (urlsplit(u).hostname or "").removeprefix("www.")
    named = {host(u) for u in re.findall(r"https?://[^\s\"<>)\]]+", answer)} - {""}
    # its name alone may only be the question said back
    return {"seen": SITE in {host(u) for u in found}, "cited": SITE in answer.lower(), "sites": sorted(named)}


def ask(q: tuple[str, str]) -> dict:
    budget.take("claude")
    llm.NEUTRAL_DIR.mkdir(exist_ok=True)
    r = subprocess.run([claude_bin(), "-p", "--model", MODEL, "--output-format", "stream-json", "--verbose", "--no-session-persistence",
                        "--system-prompt", SYSTEM, "--tools", "WebSearch", "--allowedTools", "WebSearch", "--permission-prompts", "none"],
                       input=q[1], capture_output=True, text=True, timeout=300, cwd=llm.NEUTRAL_DIR)
    if r.returncode != 0:
        raise RuntimeError(f"claude -p failed ({r.returncode}): {r.stderr[-300:] or r.stdout[-300:]}")
    return read(r.stdout)


def _past(name: str) -> list[tuple[str, float]]:
    with closing(metrics._open()) as m:
        return [tuple(r) for r in m.execute("SELECT day, value FROM daily WHERE name=? ORDER BY day", (name,))]


def goal(kind: str, today: str) -> tuple[str, int] | None:
    return next(((d, g) for d, g in GOALS[kind] if d >= today), None)


def report(got: dict[str, list[dict]], before: dict[str, float], today: str) -> str:
    from .pages import MONTHS
    out = ["📈 ¿Nos citan los asistentes? Preguntas hechas a un Claude limpio, solo con el buscador:"]
    for kind, rs in got.items():
        n, cited, seen = len(rs), sum(r["cited"] for r in rs), sum(r["seen"] for r in rs)
        line = f"\n{LABEL[kind]}: nos cita en {cited} de {n} ({100 * cited / n:.0f}%); salimos en su búsqueda en {seen}."
        if kind in before:
            line += f" La vez anterior: {before[kind]:.0f}%."
        if g := goal(kind, today):
            d = dt.date.fromisoformat(g[0])
            line += f" Objetivo: {g[1]}% en {MONTHS[d.month - 1]} de {d.year}."
        out.append(line)
    top = Counter(s for k in ("general", "escena") for r in got.get(k, []) for s in r["sites"] if s != SITE)
    if top:
        out.append("\nA quién cita más: " + ", ".join(f"{s} ({c})" for s, c in top.most_common(6)) + ".")
    if line := visits_line(today):
        out.append(line)
    return "\n".join(out)


def run(log=print, tell=None) -> str | None:
    """Ask everything, keep the figures, tell the owner."""
    got: dict[str, list[dict]] = {}
    failed = 0
    for q, r in llm.each(ask, questions()):
        if isinstance(r, Exception):
            failed += 1
            log(f"  sin respuesta: {q[1]}: {str(r)[:120]}")
            continue
        got.setdefault(q[0], []).append(r)
        log(f"  {'CITADA' if r['cited'] else 'vista' if r['seen'] else '-'}  {q[1]}  [{', '.join(r['sites'][:5])}]")
    if failed > len(questions()) / 4:
        log("  demasiadas sin respuesta: no se apunta")
        return None
    got = {k: got[k] for k in LABEL if k in got}
    today = metrics.today()
    before = {k: p[-1][1] for k in got if (p := [x for x in _past(f"citas_{k}") if x[0] < today])}
    text = report(got, before, today)
    with closing(metrics._open()) as m, m:
        for k, rs in got.items():
            for name, field in (("citas", "cited"), ("vistas", "seen")):
                m.execute("INSERT OR REPLACE INTO daily VALUES (?,?,?,0)",
                          (today, f"{name}_{k}", 100 * sum(r[field] for r in rs) / len(rs)))
    log(text)
    if tell:
        tell(text)
    return text


def monthly(log=print) -> None:
    """The daily run's step: only when the last time was EVERY days ago or more."""
    from . import telegram
    try:
        visits(log)
    except Exception as e:  # tried again tomorrow; the questions don't depend on it
        log(f"  visitas desde asistentes: {type(e).__name__}: {str(e)[:120]}")
    last = _past("citas_general")
    if last and (dt.date.fromisoformat(metrics.today()) - dt.date.fromisoformat(last[-1][0])).days < EVERY:
        log("  preguntado hace menos de un mes")
        return
    run(log, telegram.notify)
