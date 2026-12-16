"""Writes grafana/producto.json and grafana/tecnico.json, the owner's two dashboards, from the lists of panels
below. They read metrics.json (agenda/metrics.py) through the Infinity data source.
    python tools/grafana-dashboard.py          write the files
    python tools/grafana-dashboard.py setup    (the owner, in a terminal) save the address and token of their Grafana
    python tools/grafana-dashboard.py push     write them, put them in that Grafana and ask every panel for its data
The token (a service account's, role Editor) is typed there and kept in data/grafana/config.json, 0600."""
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/MiguelSR/agenda-cultural/metrics/metrics.json"
DS = {"type": "yesoreyeram-infinity-datasource", "uid": "${DS_INFINITY}"}
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "grafana"  # a file per dashboard
CONF = ROOT / "data" / "grafana" / "config.json"

STEPS = {"instagram": "Instagram", "descubrimiento": "Descubrimiento", "extraccion": "Extracción", "red": "Red",
         "webs": "Webs", "union25": "union25", "agendas_de_prensa": "Prensa", "entradas": "Entradas",
         "conciertos_club": "conciertos.club", "duplicados": "Duplicados", "revision": "Revisión",
         "carteles": "Carteles", "clasificacion": "Clasificación", "web": "Generar la web"}
SOURCES = {"ig": "Instagram", "web": "Webs, prensa y union25", "cc": "conciertos.club", "radar": "Radar",
           "aviso": "Tus avisos"}

# A fixed colour per series: Grafana's own palette gave the first two the same green.
COLORS = ["#ff4aa5", "#5b9bff", "#ffc233", "#3ecf8e", "#ff7a45", "#b48cff", "#35c9d6", "#f25f5c", "#c6d84a", "#8a94b8",
          "#d98cd9", "#4f7cac", "#e0a96d", "#7fd1ae"]

# Two dashboards (owner, 2026-12-16): what the site offers, and how the machinery runs.
# row title, or (title, {column: name}, options)
PRODUCT = [
    "Ahora mismo",
    ("Conciertos próximos", {"upcoming": "Conciertos"}, {"kind": "stat"}),
    ("Nuevos el último día", {"new_events": "Nuevos"}, {"kind": "stat"}),
    ("En el directorio", {"directory": "Organizaciones"}, {"kind": "stat"}),
    "Conciertos",
    ("Conciertos nuevos cada día, por fuente", {f"new_{k}": v for k, v in SOURCES.items()}, {"stack": True}),
    ("Conciertos próximos en la web", {"upcoming": "Todos", "with_image": "Con cartel", "core": "De la escena"},
     {"kind": "line"}),
    ("Conciertos próximos por fuente", {f"upcoming_{k}": v for k, v in SOURCES.items()}, {"kind": "line", "w": 24,
     "help": "Un concierto que está en varias fuentes cuenta en cada una."}),
    "Por estilo",
    ("Todos los próximos, por estilo", {"shows": "Conciertos"}, {"kind": "ranking", "root": "styles", "h": 12,
     "help": "Un concierto de dos estilos cuenta en los dos."}),
    ("Nuevos en los últimos 7 días, por estilo", {"shows": "Conciertos"}, {"kind": "ranking", "root": "styles_new",
     "h": 12, "help": "Un concierto de dos estilos cuenta en los dos."}),
    "Por provincia",
    ("Todos los próximos, por provincia", {"shows": "Conciertos"}, {"kind": "ranking", "root": "provinces", "h": 32}),
    ("Nuevos en los últimos 7 días, por provincia", {"shows": "Conciertos"},
     {"kind": "ranking", "root": "provinces_new", "h": 32}),
    "La red",
    ("Organizaciones en el directorio", {"directory": "Directorio", "sites_read": "Webs que leemos"}, {"kind": "line"}),
    ("Organizaciones nuevas en el directorio", {"new_directory": "Nuevas"}, {}),
]
TECHNICAL = [
    "Ahora mismo",
    ("Última actualización diaria", {"run_hours": "Horas"}, {"kind": "stat", "unit": "h"}),
    ("Último despliegue", {"minutes": "Minutos"}, {"kind": "stat", "root": "deploys", "unit": "m"}),
    ("Cuentas en cola", {"queue": "En cola"}, {"kind": "stat"}),
    "Tiempos",
    ("Actualización diaria, de principio a publicada", {"run_hours": "Horas"}, {"unit": "h"}),
    ("En qué se va el tiempo", {f"step_{k}": v for k, v in STEPS.items()}, {"stack": True, "unit": "m",
     "help": "Minutos de cada paso. Desde el 17 de diciembre."}),
    ("Despliegue en GitHub", {"min_workflow_dispatch": "Datos", "min_push": "Código", "min_schedule": "Madrugada"},
     {"kind": "points", "root": "deploys", "unit": "m"}),
    ("Pasos que fallaron", {"step_errors": "Fallos"}, {}),
    "Instagram",
    ("Peticiones a Instagram", {"ig_api": "Por la API", "ig_anon": "Sin cuenta"}, {"stack": True,
     "help": "Hasta el 16 de diciembre, estimadas con los registros: solo cuentan las que salieron bien."}),
    ("Problemas con Instagram", {"ig_walls": "Muros de login", "ig_api_errors": "Errores de la API"}, {"stack": True}),
    ("Cuentas leídas por primera vez", {"new_accounts": "Cuentas"}, {}),
    ("Cuentas en cola que parecen salas o promotoras", {"queue": "En cola"}, {"kind": "line"}),
    "Claude y calidad",
    ("Llamadas a Claude", {"claude_calls": "Llamadas"}, {}),
    ("Tokens de Claude", {"claude_in": "Entrada", "claude_out": "Salida"}, {"stack": True, "unit": "short"}),
    ("Correcciones antes de publicar", {"corrections": "Revisión", "dupes": "Duplicados juntados"}, {"stack": True}),
    ("Tamaño de la base de datos", {"db_mb": "MB"}, {"kind": "line", "unit": "decmbytes"}),
]
BOARDS = {"producto": ("agenda-underground", "Agenda underground · producto", PRODUCT),
          "tecnico": ("agenda-tecnico", "Agenda underground · técnico", TECHNICAL)}


def target(cols: dict, root: str) -> dict:
    first = ({"selector": "name", "text": "Nombre", "type": "string"} if root not in ("days", "deploys") else
             {"selector": "at" if root == "deploys" else "day", "text": "Fecha", "type": "timestamp"})
    return {"refId": "A", "datasource": DS, "type": "json", "source": "url", "format": "table", "parser": "backend",
            "url": URL, "url_options": {"method": "GET", "data": ""}, "root_selector": root, "filters": [],
            "columns": [first] + [{"selector": k, "text": v, "type": "number"} for k, v in cols.items()]}


def panel(i: int, title: str, cols: dict, o: dict, pos: dict) -> dict:
    kind = o.get("kind", "bars")
    p = {"id": i, "title": title, "datasource": DS, "gridPos": pos, "targets": [target(cols, o.get("root", "days"))]}
    if o.get("help"):
        p["description"] = o["help"]
    field = {"unit": o.get("unit", "none"), "color": {"mode": "palette-classic"}}
    if kind == "stat":
        field["color"] = {"mode": "fixed", "fixedColor": "#ff4aa5"}
        p |= {"type": "stat", "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                                          "graphMode": "area", "colorMode": "value"}}
    elif kind == "ranking":  # horizontal bars, the most first
        field |= {"color": {"mode": "fixed", "fixedColor": COLORS[0]}, "min": 0,
                  "custom": {"fillOpacity": 80, "lineWidth": 0}}
        p |= {"type": "barchart", "options": {"orientation": "horizontal", "xField": "Nombre", "showValue": "always",
                                              "barWidth": 0.8, "legend": {"showLegend": False},
                                              "tooltip": {"mode": "single", "sort": "none"}}}
    else:
        if kind != "points":
            field["min"] = 0
        field["custom"] = {"drawStyle": kind, "lineWidth": 2 if kind == "line" else 1,
                           "fillOpacity": {"bars": 80, "line": 8}.get(kind, 0), "pointSize": 7 if kind == "points" else 5,
                           "showPoints": "auto", "spanNulls": True,
                           "stacking": {"mode": "normal" if o.get("stack") else "none", "group": "A"}}
        p |= {"type": "timeseries", "options": {"legend": {"displayMode": "list", "placement": "bottom",
                                                          "showLegend": len(cols) > 1},
                                                "tooltip": {"mode": "multi", "sort": "desc"}}}
    p["fieldConfig"] = {"defaults": field, "overrides": [] if kind in ("stat", "ranking") else [
        {"matcher": {"id": "byName", "options": name},
         "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]}
        for name, c in zip(cols.values(), COLORS)]}
    return p


def build(name: str) -> dict:
    uid, title_, panels = BOARDS[name]
    out, x, y, h = [], 0, 0, 0
    for i, it in enumerate(panels, 1):
        if isinstance(it, str):
            y, x, h = y + h, 0, 0
            out.append({"id": i, "type": "row", "title": it, "collapsed": False, "panels": [],
                        "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}})
            y += 1
            continue
        title, cols, o = it
        w, ph = (8, 4) if o.get("kind") == "stat" else (o.get("w", 12), o.get("h", 8))
        if x + w > 24:
            x, y = 0, y + h
        h = ph
        out.append(panel(i, title, cols, o, {"x": x, "y": y, "w": w, "h": h}))
        x += w
    return {
        "__inputs": [{"name": "DS_INFINITY", "label": "Infinity", "type": "datasource",
                      "pluginId": DS["type"], "pluginName": "Infinity"}],
        "__requires": [{"type": "datasource", "id": DS["type"], "name": "Infinity", "version": "2.0.0"}],
        "uid": uid, "title": title_, "tags": ["agenda"], "timezone": "utc",
        "schemaVersion": 39, "version": 1, "editable": True, "refresh": "", "time": {"from": "now-30d", "to": "now"},
        # a button to the other one
        "links": [{"type": "link", "title": BOARDS[k][1].split(" · ")[1].capitalize(), "url": f"/d/{BOARDS[k][0]}",
                   "icon": "dashboard", "targetBlank": False, "keepTime": True, "tags": [], "asDropdown": False,
                   "includeVars": False, "tooltip": ""} for k in BOARDS if k != name],
        "templating": {"list": []}, "annotations": {"list": []}, "panels": out}


def call(conf: dict, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(conf["url"] + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {conf['token']}", "Content-Type": "application/json",
                                          "Accept": "application/json", "User-Agent": "AgendaUnderground/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        if e.code == 400 and path == "/api/ds/query":  # a failed query answers with its error in the body
            try:
                return json.loads(text)
            except ValueError:
                pass
        raise SystemExit(f"Grafana responde {e.code} en {path}: {text[:300]}") from None
    except OSError as e:
        raise SystemExit(f"No se pudo conectar con {conf['url']}: {e}") from None


def source_uid(conf: dict) -> str:
    """The Infinity data source (Grafana Cloud brings one); these settings are readable without being admin."""
    for d in call(conf, "/api/frontend/settings").get("datasources", {}).values():
        if d.get("type") == DS["type"]:
            return d["uid"]
    raise SystemExit("Ese Grafana no tiene la fuente de datos Infinity")


def setup() -> None:
    m = re.match(r"(?:https://)?([\w-]+\.grafana\.net)\b", input("Dirección de tu Grafana (https://….grafana.net): ").strip())
    if not m:
        raise SystemExit("Tiene que ser una dirección https://….grafana.net")
    conf = {"url": f"https://{m[1]}",
            "token": getpass.getpass("Token de la cuenta de servicio (no se muestra al pegarlo): ").strip()}
    source_uid(conf)
    call(conf, "/api/search?limit=1")  # refused when the token is wrong
    CONF.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(CONF, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(conf, f)
    os.chmod(CONF, 0o600)
    print("✓ Guardado. Ya se puede subir el panel.")


def push() -> None:
    if not CONF.exists():
        raise SystemExit("Falta la configuración: python tools/grafana-dashboard.py setup")
    conf = json.loads(CONF.read_text())
    uid = source_uid(conf)
    for name in BOARDS:
        push_one(conf, name, uid)


def push_one(conf: dict, name: str, uid: str) -> None:
    board = json.loads(json.dumps(build(name)).replace("${DS_INFINITY}", uid))
    del board["__inputs"], board["__requires"]
    r = call(conf, "/api/dashboards/db", {"dashboard": board, "overwrite": True, "message": "tools/grafana-dashboard.py"})
    print("panel:", conf["url"] + r["url"])
    for p in board["panels"]:
        if p["type"] == "row":
            continue
        got = call(conf, "/api/ds/query", {"from": "now-30d", "to": "now", "queries": [
            {**p["targets"][0], "intervalMs": 3600000, "maxDataPoints": 1000}]}).get("results", {}).get("A", {})
        filled = {}
        for fr in got.get("frames", []):
            for f, vals in zip(fr["schema"]["fields"], fr["data"]["values"]):
                filled[f"{f['name']}:{f['type']}"] = sum(v is not None for v in vals)
        print(f"  {'✗' if got.get('error') or not filled else '✓'} {p['title']}: {got.get('error') or filled}")


if __name__ == "__main__":
    if sys.argv[1:] == ["setup"]:
        setup()
    else:
        OUT.mkdir(exist_ok=True)
        for name in BOARDS:
            (OUT / f"{name}.json").write_text(json.dumps(build(name), ensure_ascii=False, indent=1) + "\n")
        if sys.argv[1:] == ["push"]:
            push()
