"""Writes grafana/dashboard.json, the owner's dashboard (Grafana > Dashboards > New > Import), from the list of
panels below. It reads metrics.json (agenda/metrics.py) through the Infinity data source.
    python tools/grafana-dashboard.py"""
import json
from pathlib import Path

URL = "https://raw.githubusercontent.com/MiguelSR/agenda-cultural/metrics/metrics.json"
DS = {"type": "yesoreyeram-infinity-datasource", "uid": "${DS_INFINITY}"}
OUT = Path(__file__).resolve().parent.parent / "grafana" / "dashboard.json"

STEPS = {"instagram": "Instagram", "descubrimiento": "Descubrimiento", "extraccion": "Extracción", "red": "Red",
         "webs": "Webs", "union25": "union25", "agendas_de_prensa": "Prensa", "entradas": "Entradas",
         "conciertos_club": "conciertos.club", "duplicados": "Duplicados", "revision": "Revisión",
         "carteles": "Carteles", "clasificacion": "Clasificación", "web": "Generar la web"}
SOURCES = {"ig": "Instagram", "web": "Webs, prensa y union25", "cc": "conciertos.club", "radar": "Radar",
           "aviso": "Tus avisos"}

# row title, or (title, {column: name}, options)
PANELS = [
    "Ahora mismo",
    ("Conciertos próximos", {"upcoming": "Conciertos"}, {"kind": "stat"}),
    ("Nuevos el último día", {"new_events": "Nuevos"}, {"kind": "stat"}),
    ("En el directorio", {"directory": "Organizaciones"}, {"kind": "stat"}),
    ("Último despliegue", {"minutes": "Minutos"}, {"kind": "stat", "root": "deploys", "unit": "m"}),
    "Conciertos",
    ("Conciertos nuevos cada día, por fuente", {f"new_{k}": v for k, v in SOURCES.items()}, {"stack": True}),
    ("Conciertos próximos en la web", {"upcoming": "Todos", "with_image": "Con cartel", "core": "De la escena"},
     {"kind": "line"}),
    ("Conciertos próximos por fuente", {f"upcoming_{k}": v for k, v in SOURCES.items()}, {"kind": "line",
     "help": "Un concierto que está en varias fuentes cuenta en cada una."}),
    ("Conciertos de conciertos.club que también tenemos por otra fuente", {"cc_coverage": "Cubiertos"},
     {"kind": "line", "unit": "percent", "help": "El objetivo es un 85 %."}),
    "Instagram",
    ("Peticiones a Instagram", {"ig_api": "Por la API", "ig_anon": "Sin cuenta"}, {"stack": True,
     "help": "Hasta el 16 de diciembre, estimadas con los registros: solo cuentan las que salieron bien."}),
    ("Problemas con Instagram", {"ig_walls": "Muros de login", "ig_api_errors": "Errores de la API"}, {"stack": True}),
    ("Cuentas leídas por primera vez", {"new_accounts": "Cuentas"}, {}),
    ("Cuentas en cola que parecen salas o promotoras", {"queue": "En cola"}, {"kind": "line"}),
    "La red",
    ("Organizaciones en el directorio", {"directory": "Directorio", "sites_read": "Webs que leemos"}, {"kind": "line"}),
    ("Organizaciones nuevas en el directorio", {"new_directory": "Nuevas"}, {}),
    "Tiempos",
    ("Actualización diaria, de principio a publicada", {"run_hours": "Horas"}, {"unit": "h"}),
    ("En qué se va el tiempo", {f"step_{k}": v for k, v in STEPS.items()}, {"stack": True, "unit": "m",
     "help": "Minutos de cada paso. Desde el 17 de diciembre."}),
    ("Despliegue en GitHub", {"min_workflow_dispatch": "Datos", "min_push": "Código", "min_schedule": "Madrugada"},
     {"kind": "points", "root": "deploys", "unit": "m"}),
    ("Pasos que fallaron", {"step_errors": "Fallos"}, {}),
    "Claude y calidad",
    ("Llamadas a Claude", {"claude_calls": "Llamadas"}, {}),
    ("Tokens de Claude", {"claude_in": "Entrada", "claude_out": "Salida"}, {"stack": True, "unit": "short"}),
    ("Correcciones antes de publicar", {"corrections": "Revisión", "dupes": "Duplicados juntados"}, {"stack": True}),
    ("Tamaño de la base de datos", {"db_mb": "MB"}, {"kind": "line", "unit": "decmbytes"}),
]


def target(cols: dict, root: str) -> dict:
    time = {"selector": "at" if root == "deploys" else "day", "text": "Fecha", "type": "timestamp"}
    return {"refId": "A", "datasource": DS, "type": "json", "source": "url", "format": "table", "parser": "backend",
            "url": URL, "url_options": {"method": "GET", "data": ""}, "root_selector": root, "filters": [],
            "columns": [time] + [{"selector": k, "text": v, "type": "number"} for k, v in cols.items()]}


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
    p["fieldConfig"] = {"defaults": field, "overrides": []}
    return p


def build() -> dict:
    out, x, y, h = [], 0, 0, 0
    for i, it in enumerate(PANELS, 1):
        if isinstance(it, str):
            y, x, h = y + h, 0, 0
            out.append({"id": i, "type": "row", "title": it, "collapsed": False, "panels": [],
                        "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}})
            y += 1
            continue
        title, cols, o = it
        w, ph = (6, 4) if o.get("kind") == "stat" else (12, 8)
        if x + w > 24:
            x, y = 0, y + h
        h = ph
        out.append(panel(i, title, cols, o, {"x": x, "y": y, "w": w, "h": h}))
        x += w
    return {
        "__inputs": [{"name": "DS_INFINITY", "label": "Infinity", "type": "datasource",
                      "pluginId": DS["type"], "pluginName": "Infinity"}],
        "__requires": [{"type": "datasource", "id": DS["type"], "name": "Infinity", "version": "2.0.0"}],
        "uid": "agenda-underground", "title": "Agenda underground", "tags": ["agenda"], "timezone": "utc",
        "schemaVersion": 39, "version": 1, "editable": True, "refresh": "", "time": {"from": "now-30d", "to": "now"},
        "templating": {"list": []}, "annotations": {"list": []}, "panels": out}


if __name__ == "__main__":
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n")
    print(OUT)
