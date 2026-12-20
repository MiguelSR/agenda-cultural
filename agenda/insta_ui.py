"""A local page with what is scheduled on Instagram (owner, 2026-12-20: "esto es un infierno así hablado, prepárame
una UI para que entre en local"). `python -m agenda insta ui` serves it on http://localhost:8766: every story and post
in the `instagram` release's schedule.json, by day, with its image, hour, accounts and caption, whether it went out
(and its link), and a button to take it off the list. Only on this Mac (127.0.0.1); nothing is published from here.
"""
from __future__ import annotations

import html
import json
from collections import defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from . import insta

PORT = 8766
DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = insta.MONTHS_LONG


def _day(at: str) -> str:
    d = datetime.strptime(at[:10], "%Y-%m-%d")
    return f"{DAYS[d.weekday()].capitalize()} {d.day} de {MONTHS[d.month - 1]}"


def _state(i: dict) -> tuple[str, str]:
    if i.get("done"):
        link = i["done"] if str(i["done"]).startswith("http") else ""
        return "done", f'publicada · <a href="{html.escape(link)}" target="_blank">ver en Instagram ↗</a>' if link else "publicada"
    if i.get("dropped"):
        return "dropped", "no publicada: pasó la hora"
    if i.get("error"):
        return "error", "Instagram la rechazó, se reintenta cada hora: " + html.escape(i["error"])
    return "pending", "pendiente"


def page(items: list[dict], now: datetime | None = None) -> str:
    now = now or datetime.now()
    show_past = sorted(items, key=lambda i: i["at"])
    by_day: dict[str, list[dict]] = defaultdict(list)
    for i in show_past:
        by_day[i["at"][:10]].append(i)
    out = []
    for day, its in by_day.items():
        cards = []
        for i in its:
            p = i.get("params", {})
            tags = [t["username"] for t in json.loads(p.get("user_tags") or "[]")]
            collab = json.loads(p.get("collaborators") or "[]")
            state, label = _state(i)
            kind = "Publicación" if i["kind"] == "post" else "Story"
            cancel = "" if state != "pending" else (
                f'<form method="post" action="/cancel" onsubmit="return confirm(\'¿Quitar {kind.lower()} de '
                f'{html.escape(i["title"], quote=True)}?\')"><input type="hidden" name="key" value="{html.escape(i["key"])}">'
                f'<input type="hidden" name="kind" value="{i["kind"]}"><button>Quitar de la lista</button></form>')
            caption = f'<pre>{html.escape(p["caption"])}</pre>' if p.get("caption") else ""
            cards.append(f'''<article class="{state} {i["kind"]}">
<a href="{html.escape(p.get("image_url", ""))}" target="_blank"><img src="{html.escape(p.get("image_url", ""))}" alt="" loading="lazy"></a>
<div class="txt"><p class="when"><b>{i["at"][11:]}</b> · {kind}</p><h3>{html.escape(i["title"])}</h3>
<p class="state">{label}</p>
<p class="tags">{" ".join("@" + html.escape(t) for t in tags) or "sin etiquetas"}{
    f'<br><small>colaboradores invitados: {" ".join("@" + html.escape(c) for c in collab)}</small>' if collab else ""}</p>
{caption}{cancel}</div></article>''')
        past = " past" if day < now.strftime("%Y-%m-%d") else ""
        out.append(f'<section class="day{past}"><h2>{_day(day)}</h2>{"".join(cards)}</section>')
    body = "".join(out) or "<p>No hay nada programado.</p>"
    return f'''<!doctype html><html lang="es" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Instagram programado · Agenda underground</title>
<style>
body{{margin:0;background:#101639;color:#e8e8f0;font:16px/1.45 system-ui,sans-serif}}
header{{padding:24px 32px;border-bottom:4px solid #ff4aa5}}h1{{margin:0;font-size:28px}}
header p{{margin:4px 0 0;color:#aab}}main{{padding:8px 32px 48px;max-width:1100px}}
h2{{margin:32px 0 12px;font-size:20px;color:#ff4aa5}}.day.past{{opacity:.55}}
article{{display:flex;gap:20px;background:#182055;border-radius:6px;padding:16px;margin-bottom:14px}}
article img{{width:150px;display:block;border:3px solid #ff4aa5}}article.post img{{width:180px}}
.txt{{flex:1;min-width:0}}.when{{margin:0;color:#aab}}h3{{margin:2px 0 6px;font-size:19px}}
.state{{margin:0 0 6px;font-weight:600}}.pending .state{{color:#ffd84a}}.done .state{{color:#6fe39a}}
.error .state,.dropped .state{{color:#ff7a7a}}a{{color:#ff8cc6}}.tags{{margin:0 0 8px;color:#cfd2ec}}
pre{{white-space:pre-wrap;font:14px/1.45 system-ui,sans-serif;background:#0e1335;padding:10px 12px;border-radius:4px;margin:0 0 10px}}
button{{background:none;border:1px solid #ff7a7a;color:#ff7a7a;padding:5px 10px;border-radius:4px;cursor:pointer}}
button:hover{{background:#ff7a7a;color:#101639}}
@media(max-width:640px){{article{{flex-direction:column}}main,header{{padding-left:16px;padding-right:16px}}}}
</style></head><body><header><h1>Instagram programado</h1>
<p>Lo que GitHub publicará a su hora (se mira cada hora, a los pocos minutos de la hora en punto) y lo ya publicado.
Recarga para ver el estado de ahora.</p></header><main>{body}</main></body></html>'''


class _Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8", **headers) -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.split("?")[0] != "/":
            return self._send(404, "no")
        self._send(200, page(insta.schedule_get()))

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/cancel":
            return self._send(404, "no")
        form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
        key, kind = form.get("key", [""])[0], form.get("kind", [""])[0]
        if key and kind in ("post", "story"):
            insta.cancel(key, (kind,))
        self._send(303, "", Location="/")

    def log_message(self, *a) -> None:
        pass


def serve(port: int = PORT) -> None:
    print(f"Instagram programado: http://localhost:{port}/  (Ctrl+C para parar)")
    ThreadingHTTPServer(("127.0.0.1", port), _Handler).serve_forever()
