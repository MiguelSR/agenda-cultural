"""Writes grafana/*.json, the owner's two dashboards (product and technical) in Spanish and English, from the
lists of panels below. They read metrics.json (agenda/metrics.py) through the Infinity data source.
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
LIVE = URL.replace("metrics/metrics.json", "live/live.json")  # today's run (agenda/live.py)
DS = {"type": "yesoreyeram-infinity-datasource", "uid": "${DS_INFINITY}"}
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "grafana"  # a file per dashboard
CONF = ROOT / "data" / "grafana" / "config.json"

STEPS = {"instagram": "Instagram", "descubrimiento": "Descubrimiento", "extraccion": "Extracción", "red": "Red",
         "webs": "Webs", "union25": "union25", "agendas_de_prensa": "Prensa", "entradas": "Entradas",
         "conciertos_club": "conciertos.club", "estilos": "Estilos", "duplicados": "Duplicados", "revision": "Revisión",
         "carteles": "Carteles", "clasificacion": "Clasificación", "web": "Generar la web"}
SOURCES = {"ig": "Instagram", "web": "Webs y prensa", "radar": "Radar",
           "aviso": "Avisos directos"}

# What brought each new show (db.born_by): Instagram apart, by how it was read (owner, 2026-12-16)
BORN = {"ig_api": "Instagram (API)", "web": "Webs y prensa", "radar": "Radar", "aviso": "Avisos directos",
        "ig_anon": "Instagram (sin cuenta)"}

# as metrics.DAY_STYLES and DAY_PROVINCES
DAY_STYLES = {"metal": "Metal", "punk": "Punk / Hardcore", "rock": "Rock", "indie": "Indie",
              "electronica": "Electrónica", "jazz": "Jazz / Blues", "folk": "Folk", "hiphop": "Hip-hop",
              "flamenco": "Flamenco", "clasica": "Clásica", "rest": "Los demás estilos", "none": "Sin estilo"}
DAY_PROVINCES = {"madrid": "Madrid", "barcelona": "Barcelona", "zaragoza": "Zaragoza", "valencia": "Valencia",
                 "bizkaia": "Bizkaia", "granada": "Granada", "malaga": "Málaga", "sevilla": "Sevilla",
                 "a_coruna": "A Coruña", "asturias": "Asturias", "rest": "Las demás provincias"}

# A fixed colour per series: Grafana's own palette gave the first two the same green.
COLORS = ["#ff4aa5", "#5b9bff", "#ffc233", "#3ecf8e", "#ff7a45", "#b48cff", "#35c9d6", "#f25f5c", "#c6d84a", "#f7b7d8",
          "#d98cd9", "#4f7cac", "#e0a96d", "#7fd1ae", "#f4f4f0"]
GREY = {"rest": "#7a84a8", "none": "#454d70", "ig_anon": "#ffb0d8"}  # what says least stays in the background; Instagram, both pink

# Two dashboards (owner, 2026-12-16): what the site offers, and how the machinery runs.
# row title, or (title, {column: name}, options)
PRODUCT = [
    "Ahora mismo",
    ("Conciertos próximos", {"upcoming": "Conciertos"}, {"kind": "stat"}),
    ("Nuevos el último día", {"new_events": "Nuevos"}, {"kind": "stat"}),
    ("En el directorio", {"directory": "Organizaciones"}, {"kind": "stat"}),
    "Conciertos",
    ("Conciertos nuevos cada día, por fuente", {f"new_{k}": v for k, v in BORN.items()}, {"stack": True, "w": 24,
     "help": "Cada concierto cuenta una vez, en la fuente que lo trajo primero. Los repetidos, los ya pasados y los tributos no "
             "cuentan. Hasta el 16 de diciembre, el reparto entre la API y sin cuenta es una estimación."}),
    ("Conciertos próximos en la web", {"upcoming": "Todos", "with_image": "Con cartel", "core": "De la escena"},
     {"kind": "line"}),
    ("Conciertos próximos por fuente", {f"upcoming_{k}": v for k, v in SOURCES.items()}, {"kind": "line", "w": 24,
     "help": "Un concierto que está en varias fuentes cuenta en cada una."}),
    "Por estilo",
    ("Nuevos cada día, por estilo", {f"style_{k}": v for k, v in DAY_STYLES.items()}, {"kind": "stacked", "h": 12,
     "root": "new_by_day", "help": "Últimos 7 días. Un concierto de dos estilos cuenta en los dos."}),
    ("Todos los próximos, por estilo", {"shows": "Conciertos"}, {"kind": "ranking", "root": "styles", "h": 12,
     "help": "Un concierto de dos estilos cuenta en los dos."}),
    "Por provincia",
    ("Nuevos cada día, por provincia", {f"prov_{k}": v for k, v in DAY_PROVINCES.items()}, {"kind": "stacked",
     "w": 24, "h": 11, "root": "new_by_day", "help": "Últimos 7 días."}),
    ("Todos los próximos, por provincia", {"shows": "Conciertos"}, {"kind": "ranking", "root": "provinces", "w": 24,
     "h": 30}),
    "La red",
    ("Organizaciones en el directorio", {"directory": "Directorio", "sites_read": "Webs que leemos"}, {"kind": "line"}),
    ("Organizaciones nuevas en el directorio", {"new_directory": "Nuevas"}, {}),
    "Recomendados en Instagram",
    ("Conciertos recomendados", {"ig_recommended": "Conciertos"}, {"kind": "stat", "w": 6,
     "help": "Publicados o programados en @agendaunderground_es, cada concierto una vez. Desde el 19 de diciembre."}),
    ("Publicado cada día en Instagram", {"ig_posts": "Publicaciones", "ig_stories": "Stories"}, {"stack": True, "w": 18}),
    ("Seguidores en Instagram", {"ig_followers": "Seguidores"}, {"kind": "stat", "w": 6, "help": "Desde el 24 de diciembre."}),
    ("Cómo va cada publicación y cada story", {"day": "Día", "title": "Concierto", "kind": "Qué es", "style": "Estilo",
     "province": "Provincia", "reach": "Alcance", "likes": "Me gusta",
     "shares": "Compartidos", "saved": "Guardados", "invited": "Invitadas", "accepted": "Aceptaron"},
     {"kind": "table", "root": "ig_media", "w": 24, "h": 12,
     "widths": {"day": 110, "title": 225, "kind": 105, "style": 190, "province": 105, "rest": 115}, "help": "Alcance: cuentas distintas que lo vieron. Las cuentas "
      "invitadas que aceptan lo muestran también en su perfil. Las stories, con las últimas cifras antes de caducar; en blanco si las "
      "vio muy poca gente (Meta no da los datos). Cada publicación se lee una vez al día durante 30 días."}),
    ("Recomendados, por estilo", {"shows": "Conciertos"}, {"kind": "ranking", "root": "ig_styles", "w": 8, "h": 10,
     "help": "Un concierto de dos estilos cuenta en los dos."}),
    ("Recomendados, por provincia", {"shows": "Conciertos"}, {"kind": "ranking", "root": "ig_provinces", "w": 8, "h": 10}),
    ("Recomendados, por ciudad", {"shows": "Conciertos"}, {"kind": "ranking", "root": "ig_cities", "w": 8, "h": 10}),
    "Avisos por Telegram",
    ("Quién sigue búsquedas en Telegram", {"tg_users": "Personas suscritas", "tg_searches": "Búsquedas distintas"},
     {"kind": "line", "w": 24, "help": "Personas: chats que siguen al menos una búsqueda. Búsquedas distintas: cada combinación "
      "de provincias, estilos y palabras cuenta una vez, la siga quien la siga. Desde el 18 de diciembre."}),
    ("Mensajes de Telegram enviados cada día", {"tg_sent_daily": "Novedades de la mañana", "tg_sent_welcome": "Bienvenidas"},
     {"stack": True, "w": 24, "help": "Novedades: un mensaje por persona cada mañana, con lo nuevo de todas sus búsquedas (si no "
      "hay nada nuevo, no se manda). Bienvenidas: los próximos 7 días que recibe quien añade una búsqueda. Desde el 19 de "
      "diciembre."}),
]
TECHNICAL = [
    "La actualización de hoy",
    ("Ahora", {"now": "Paso"}, {"kind": "text", "root": "now", "w": 8,
     "help": "La actualización diaria empieza a las 5:30. Se publica cada 5 minutos y puede tardar otros 5 en verse."}),
    ("Hecho", {"percent": "Hecho"}, {"kind": "gauge", "root": "now", "w": 4, "unit": "percent",
     "help": "Según lo que tarda cada paso otros días."}),
    ("Acabará hacia las", {"end": "Hora"}, {"kind": "text", "root": "now", "w": 4,
     "help": "Estimada con lo que tarda cada paso otros días y lo que falta del paso actual."}),
    ("Conciertos nuevos en este proceso", {"new_events": "Nuevos"}, {"kind": "stat", "root": "now", "w": 4}),
    ("Datos del", {"updated": "Hora"}, {"kind": "text", "root": "now", "w": 4}),
    ("Pasos", {"step": "Paso", "state": "Estado", "part": "Va por", "minutes": "Minutos", "usual": "Lo habitual"},
     {"kind": "table", "root": "steps", "w": 24, "h": 25,
      "help": "Lo habitual es la mediana de los últimos 7 días."}),
    "Ahora mismo",
    ("Última actualización diaria", {"run_hours": "Horas"}, {"kind": "stat", "unit": "h"}),
    ("Último despliegue", {"minutes": "Minutos"}, {"kind": "stat", "root": "deploys", "unit": "m"}),
    ("Cuentas en cola", {"queue": "En cola"}, {"kind": "stat", "help": "Las que parecen organizadores y puede leer la API."}),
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
    ("Conciertos nuevos que trae Instagram", {"new_ig_api": "Por la API", "new_ig_anon": "Sin cuenta"}, {"stack": True,
     "help": "Los que Instagram trajo primero. Hasta el 16 de diciembre, el reparto es una estimación."}),
    ("Problemas con Instagram", {"ig_walls": "Muros de login", "ig_api_errors": "Errores de la API"}, {"stack": True}),
    ("Cuentas leídas por primera vez", {"new_accounts": "Cuentas"}, {}),
    ("Instagram: cuentas personales", {"home_due": "Tocaba leer", "home_read": "Leídas"}, {
     "help": "Cuentas personales de Instagram, que la API oficial no puede leer: se leen sin cuenta, despacio. "
             "Las profesionales van por la API (panel de peticiones). Desde el 18 de diciembre."}),
    ("Instagram: minutos leyendo cuentas personales", {"home_minutes": "Minutos"}, {"unit": "m"}),
    ("Cuentas de Instagram sin leer todavía", {"queue": "Parecen organizadores", "queue_personal": "Personales",
     "queue_rest": "Dudosas y medios"}, {"kind": "line", "help": "Cada día se leen unas 300 nuevas, primero las que parecen salas, "
     "promotoras, colectivos o festivales; las dudosas y los medios, al final. Las personales no se pueden leer por la API: van "
     "aparte y despacio."}),
    "Claude y calidad",
    ("Llamadas a Claude", {"claude_calls": "Llamadas"}, {}),
    ("Tokens de Claude", {"claude_in": "Entrada", "claude_out": "Salida"}, {"stack": True, "unit": "short"}),
    ("Correcciones antes de publicar", {"corrections": "Revisión", "dupes": "Duplicados juntados"}, {"stack": True}),
    ("Tamaño de la base de datos", {"db_mb": "MB"}, {"kind": "line", "unit": "decmbytes"}),
]
BOARDS = {  # file: (uid, title, panels, language); the English ones are translated with EN
    "producto": ("agenda-underground", "Agenda underground · producto", PRODUCT, "es"),
    "tecnico": ("agenda-tecnico", "Agenda underground · técnico", TECHNICAL, "es"),
    "product-en": ("agenda-product-en", "Agenda underground · product", PRODUCT, "en"),
    "technical-en": ("agenda-technical-en", "Agenda underground · technical", TECHNICAL, "en")}
EN = {
    "Instagram: cuentas personales": "Instagram: personal accounts", "Tocaba leer": "Due", "Leídas": "Read",
    "Cuentas personales de Instagram, que la API oficial no puede leer: se leen sin cuenta, despacio. "
    "Las profesionales van por la API (panel de peticiones). Desde el 18 de diciembre.":
        "Personal Instagram accounts, which the official API can't read: read without an account, slowly. "
        "Professional ones go through the API (requests panel). Since 18 December.",
    "Instagram: minutos leyendo cuentas personales": "Instagram: minutes reading personal accounts",
    "La actualización de hoy": "Today's update", "Ahora": "Now", "Paso": "Step", "Hecho": "Done",
    "La actualización diaria empieza a las 5:30. Se publica cada 5 minutos y puede tardar otros 5 en verse.":
        "The daily update starts at 5:30 (Madrid). Published every 5 minutes; it can take another 5 to show.",
    "Según lo que tarda cada paso otros días.": "From what each step takes on other days.",
    "Acabará hacia las": "Expected to end at", "Hora": "Time",
    "Estimada con lo que tarda cada paso otros días y lo que falta del paso actual.":
        "Estimated from what each step takes on other days and what is left of the current one.",
    "Conciertos nuevos en este proceso": "New shows in this run", "Datos del": "As of", "Pasos": "Steps", "Estado": "State",
    "Va por": "At", "Lo habitual": "Usual", "Lo habitual es la mediana de los últimos 7 días.":
        "Usual is the median of the last 7 days.",
    "Avisos por Telegram": "Telegram alerts", "Quién sigue búsquedas en Telegram": "Who follows searches on Telegram",
    "Personas suscritas": "Subscribers", "Búsquedas distintas": "Distinct searches",
    "Mensajes de Telegram enviados cada día": "Telegram messages sent each day", "Novedades de la mañana": "Morning news",
    "Bienvenidas": "Welcomes", "Recomendados en Instagram": "Recommended on Instagram",
    "Seguidores en Instagram": "Followers on Instagram", "Seguidores": "Followers", "Desde el 24 de diciembre.": "Since 24 December.",
    "Cómo va cada publicación y cada story": "How each post and story does", "Día": "Day", "Concierto": "Show", "Qué es": "What",
    "Estilo": "Style", "Provincia": "Province", "Alcance": "Reach", "Me gusta": "Likes",
    "Compartidos": "Shares", "Guardados": "Saves", "Invitadas": "Invited",
    "Aceptaron": "Accepted",
    "Alcance: cuentas distintas que lo vieron. Las cuentas invitadas que aceptan lo muestran también en su perfil. Las stories, con "
    "las últimas cifras antes de caducar; en blanco si las vio muy poca gente (Meta no da los datos). Cada publicación se lee una vez "
    "al día durante 30 días.":
        "Reach: different accounts that saw it. Invited accounts that accept show it on their profile too. Stories with their last "
        "figures before they expired; blank when very few people saw them (Meta gives no data). Each post is read once a day for 30 days.",
    "Conciertos recomendados": "Shows recommended", "Publicado cada día en Instagram": "Published on Instagram each day",
    "Publicaciones": "Posts", "Recomendados, por estilo": "Recommended, by style",
    "Recomendados, por provincia": "Recommended, by province", "Recomendados, por ciudad": "Recommended, by town",
    "Publicados o programados en @agendaunderground_es, cada concierto una vez. Desde el 19 de diciembre.":
        "Published or scheduled on @agendaunderground_es, each show once. Since 19 December.",
    "Novedades: un mensaje por persona cada mañana, con lo nuevo de todas sus búsquedas (si no hay nada nuevo, no se manda). "
    "Bienvenidas: los próximos 7 días que recibe quien añade una búsqueda. Desde el 19 de diciembre.":
        "Morning news: one message per person each morning, with what's new in all their searches (nothing new, nothing "
        "sent). Welcomes: the next 7 days someone gets on adding a search. Since 19 December.",
    "Personas: chats que siguen al menos una búsqueda. Búsquedas distintas: cada combinación de provincias, estilos y "
    "palabras cuenta una vez, la siga quien la siga. Desde el 18 de diciembre.":
        "Subscribers: chats following at least one search. Distinct searches: each combination of provinces, styles and "
        "words counts once, whoever follows it. Since 18 December.",
    "Ahora mismo": "Right now", "Conciertos próximos": "Upcoming shows", "Conciertos": "Shows",
    "Nuevos el último día": "New on the last day", "Nuevos": "New", "En el directorio": "In the directory",
    "Organizaciones": "Organisations", "Conciertos nuevos cada día, por fuente": "New shows each day, by source",
    "Webs y prensa": "Websites and press", "Avisos directos": "Tips",
    "Instagram (API)": "Instagram (API)", "Instagram (sin cuenta)": "Instagram (no account)",
    "Cada concierto cuenta una vez, en la fuente que lo trajo primero. Los repetidos, los ya pasados y los tributos no "
    "cuentan. Hasta el 16 de diciembre, el reparto entre la API y sin cuenta es una estimación.":
        "Each show counts once, for the source that brought it first. Duplicates, past shows and tributes don't count. "
        "Until 16 December, the split between the API and no account is an estimate.",
    "Conciertos próximos en la web": "Upcoming shows on the site", "Todos": "All", "Con cartel": "With a poster",
    "De la escena": "Core scene", "Conciertos próximos por fuente": "Upcoming shows by source",
    "Un concierto que está en varias fuentes cuenta en cada una.": "A show found in several sources counts in each.",
    "Por estilo": "By style", "Todos los próximos, por estilo": "All upcoming shows, by style",
    "Un concierto de dos estilos cuenta en los dos.": "A show of two styles counts in both.",
    "Nuevos cada día, por estilo": "New each day, by style", "Por provincia": "By province",
    "Todos los próximos, por provincia": "All upcoming shows, by province",
    "Nuevos cada día, por provincia": "New each day, by province", "Últimos 7 días.": "Last 7 days.",
    "Últimos 7 días. Un concierto de dos estilos cuenta en los dos.": "Last 7 days. A show of two styles counts in both.",
    "Electrónica": "Electronic", "Clásica": "Classical", "Los demás estilos": "Other styles", "Sin estilo": "No style",
    "Las demás provincias": "Other provinces", "La red": "The network",
    "Organizaciones en el directorio": "Organisations in the directory", "Directorio": "Directory",
    "Webs que leemos": "Websites we read", "Organizaciones nuevas en el directorio": "New organisations in the directory",
    "Nuevas": "New", "Última actualización diaria": "Last daily update", "Horas": "Hours",
    "Último despliegue": "Last deploy", "Minutos": "Minutes", "Cuentas en cola": "Accounts waiting",
    "En cola": "Waiting", "Tiempos": "Times",
    "Actualización diaria, de principio a publicada": "Daily update, from start to published",
    "En qué se va el tiempo": "Where the time goes",
    "Minutos de cada paso. Desde el 17 de diciembre.": "Minutes of each step. Since 17 December.",
    "Despliegue en GitHub": "Deploy on GitHub", "Datos": "Data", "Código": "Code", "Madrugada": "Nightly",
    "Pasos que fallaron": "Steps that failed", "Fallos": "Failures", "Peticiones a Instagram": "Requests to Instagram",
    "Por la API": "Through the API", "Sin cuenta": "Without an account",
    "Hasta el 16 de diciembre, estimadas con los registros: solo cuentan las que salieron bien.":
        "Until 16 December, estimated from the logs: only the ones that worked count.",
    "Conciertos nuevos que trae Instagram": "New shows Instagram brings",
    "Los que Instagram trajo primero. Hasta el 16 de diciembre, el reparto es una estimación.":
        "Those Instagram brought first. Until 16 December, the split is an estimate.",
    "Problemas con Instagram": "Trouble with Instagram", "Muros de login": "Login walls",
    "Errores de la API": "API errors", "Cuentas leídas por primera vez": "Accounts read for the first time",
    "Cuentas": "Accounts", "Cuentas de Instagram sin leer todavía": "Instagram accounts not read yet",
    "Las que parecen organizadores y puede leer la API.": "Those that look like organisers and the API can read.", "Parecen organizadores": "Look like organisers",
    "Personales": "Personal", "Dudosas y medios": "Doubtful ones and media",
    "Cada día se leen unas 300 nuevas, primero las que parecen salas, promotoras, colectivos o festivales; las dudosas y los medios, al "
    "final. Las personales no se pueden leer por la API: van aparte y despacio.": "About 300 new ones are read each day, first those "
    "that look like venues, promoters, collectives or festivals; the doubtful ones and media, last. Personal accounts can't be read "
    "through the API: they go apart, slowly.",
    "Claude y calidad": "Claude and quality", "Llamadas a Claude": "Calls to Claude", "Llamadas": "Calls",
    "Tokens de Claude": "Claude tokens", "Entrada": "Input", "Salida": "Output",
    "Correcciones antes de publicar": "Corrections before publishing", "Revisión": "Review",
    "Duplicados juntados": "Duplicates joined", "Tamaño de la base de datos": "Size of the database",
    "Descubrimiento": "Discovery", "Extracción": "Extraction", "Red": "Network", "Webs": "Websites", "Prensa": "Press",
    "Entradas": "Tickets", "Estilos": "Styles", "Duplicados": "Duplicates", "Carteles": "Posters", "Clasificación": "Classification",
    "Generar la web": "Building the site"}
SAME = {"Instagram", "Stories", "Radar", "conciertos.club", "union25", "MB", "Metal", "Punk / Hardcore", "Rock", "Indie",
        "Jazz / Blues", "Folk", "Hip-hop", "Flamenco", *list(DAY_PROVINCES.values())[:-1]}


TEXT = {"now", "end", "updated", "step", "state", "part"}  # live.json's columns that aren't numbers
TEXT |= {"day", "title", "kind", "style", "province"}  # and ig_media's
TEXT_EN = {"now", "end", "step", "state", "kind", "style"}  # and have their English version beside
STATES = {"hecho": "#3ecf8e", "done": "#3ecf8e", "en marcha": "#ff4aa5", "running": "#ff4aa5", "falló": "#f25f5c",
          "failed": "#f25f5c", "a medias": "#ffc233", "cut short": "#ffc233", "pendiente": "#7a84a8", "waiting": "#7a84a8"}


def english(panels: list) -> list:
    tr = lambda t: t if t in SAME else EN[t]  # a text without translation stops here
    return [tr(it) if isinstance(it, str) else
            (tr(it[0]), {k: tr(v) for k, v in it[1].items()},
             {k: tr(v) if k == "help" else v for k, v in it[2].items()}) for it in panels]


def target(cols: dict, root: str, lang: str) -> dict:
    live = root in ("now", "steps")
    listed = live or root == "ig_media"  # its own columns, no name or date before them
    first = ({} if listed else {"selector": "day", "text": "Nombre", "type": "string"} if root == "new_by_day" else
             {"selector": "name_en" if lang == "en" else "name", "text": "Nombre", "type": "string"} if root not in ("days", "deploys") else
             {"selector": "at" if root == "deploys" else "day", "text": "Fecha", "type": "timestamp"})
    return {"refId": "A", "datasource": DS, "type": "json", "source": "url", "format": "table", "parser": "backend",
            "url": LIVE if live else URL, "url_options": {"method": "GET", "data": ""}, "root_selector": root, "filters": [],
            "columns": ([] if listed else [first]) + [
                {"selector": k + "_en" if listed and lang == "en" and k in TEXT_EN else k, "text": v,
                 "type": "string" if listed and k in TEXT else "number"} for k, v in cols.items()]}


def panel(i: int, title: str, cols: dict, o: dict, pos: dict, lang: str) -> dict:
    kind = o.get("kind", "bars")
    p = {"id": i, "title": title, "datasource": DS, "gridPos": pos, "targets": [target(cols, o.get("root", "days"), lang)]}
    if o.get("help"):
        p["description"] = o["help"]
    field = {"unit": o.get("unit", "none"), "color": {"mode": "palette-classic"}}
    if kind == "stat":
        field["color"] = {"mode": "fixed", "fixedColor": "#ff4aa5"}
        p |= {"type": "stat", "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                                          "graphMode": "area", "colorMode": "value"}}
    elif kind == "text":
        field["color"] = {"mode": "fixed", "fixedColor": "#ff4aa5"}
        p |= {"type": "stat", "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "/.*/", "values": False},
                                          "graphMode": "none", "colorMode": "value", "textMode": "value"}}
    elif kind == "gauge":
        field |= {"color": {"mode": "fixed", "fixedColor": "#ff4aa5"}, "min": 0, "max": 100}
        p |= {"type": "gauge", "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                                           "showThresholdLabels": False, "showThresholdMarkers": False}}
    elif kind == "table":
        field = {"custom": {"align": "left"}, "decimals": 0}
        p |= {"type": "table", "options": {"showHeader": True, "cellHeight": "sm", "footer": {"show": False}},
              # Infinity gives the columns in alphabetical order
              "transformations": [{"id": "organize", "options": {"excludeByName": {}, "renameByName": {}, "indexByName": {
                  name: i for i, name in enumerate(cols.values())}}}]}
    elif kind == "ranking":  # horizontal bars, the most first
        field |= {"color": {"mode": "fixed", "fixedColor": COLORS[0]}, "min": 0,
                  "custom": {"fillOpacity": 80, "lineWidth": 0}}
        p |= {"type": "barchart", "options": {"orientation": "horizontal", "xField": "Nombre", "showValue": "always",
                                              "barWidth": 0.8, "legend": {"showLegend": False},
                                              "tooltip": {"mode": "single", "sort": "none"}}}
    elif kind == "stacked":  # a bar per day
        field |= {"min": 0, "custom": {"fillOpacity": 85, "lineWidth": 0}}
        p |= {"type": "barchart", "options": {
            "orientation": "vertical", "xField": "Nombre", "stacking": "normal", "showValue": "never", "barWidth": 0.8,
            "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "desc"}}}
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
    p["fieldConfig"] = {"defaults": field, "overrides": [
        {"matcher": {"id": "byName", "options": cols["state"]}, "properties": [
            {"id": "custom.cellOptions", "value": {"type": "color-text"}},
            {"id": "mappings", "value": [{"type": "value", "options": {
                s: {"color": c, "index": i} for i, (s, c) in enumerate(STATES.items())}}]}]}] if kind == "table" and "state" in cols else
        [{"matcher": {"id": "byName", "options": name}, "properties": [
            {"id": "custom.width", "value": o["widths"].get(k, o["widths"]["rest"])}]} for k, name in cols.items()]
        if "widths" in o else [] if kind in ("stat", "ranking", "text", "gauge", "table") else [
        {"matcher": {"id": "byName", "options": name},
         "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": c}}]}
        for (key, name), c in zip(cols.items(), COLORS)
        for c in [GREY.get(key.split("_", 1)[-1], c)]]}
    return p


def build(name: str, public: dict | None = None) -> dict:
    """`public`: the address of each dashboard anyone can open; the button to the other one goes there."""
    uid, title_, panels, lang = BOARDS[name]
    if lang == "en":
        panels = english(panels)
    out, x, y, h = [], 0, 0, 0
    for i, it in enumerate(panels, 1):
        if isinstance(it, str):
            y, x, h = y + h, 0, 0
            out.append({"id": i, "type": "row", "title": it, "collapsed": False, "panels": [],
                        "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}})
            y += 1
            continue
        title, cols, o = it
        w, ph = (o.get("w", 8), 4) if o.get("kind") in ("stat", "text", "gauge") else (o.get("w", 12), o.get("h", 8))
        if x + w > 24:
            x, y = 0, y + h
        h = ph
        out.append(panel(i, title, cols, o, {"x": x, "y": y, "w": w, "h": h}, lang))
        x += w
    return {
        "__inputs": [{"name": "DS_INFINITY", "label": "Infinity", "type": "datasource",
                      "pluginId": DS["type"], "pluginName": "Infinity"}],
        "__requires": [{"type": "datasource", "id": DS["type"], "name": "Infinity", "version": "2.0.0"}],
        "uid": uid, "title": title_, "tags": ["agenda"], "timezone": "utc",
        "schemaVersion": 39, "version": 1, "editable": True, "refresh": "5m" if panels[0] in ("La actualización de hoy", "Today's update") else "", "time": {"from": "now-30d", "to": "now"},
        # a button to the other one
        "links": [{"type": "link", "title": BOARDS[k][1].split(" · ")[1].capitalize(), "url": (public or {}).get(k) or f"/d/{BOARDS[k][0]}",
                   "icon": "dashboard", "targetBlank": False, "keepTime": True, "tags": [], "asDropdown": False,
                   "includeVars": False, "tooltip": ""} for k in BOARDS if k != name and BOARDS[k][3] == lang],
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
    uid, public = source_uid(conf), public_urls(conf)
    for name in BOARDS:
        push_one(conf, name, uid, public)
        print("  para todo el mundo:", public.get(name) or "no (Share → Share externally, en Grafana)")


def public_urls(conf: dict) -> dict[str, str]:
    """The dashboards the owner has shared with everybody (only an admin can share them: the token can't)."""
    by_uid = {v[0]: k for k, v in BOARDS.items()}
    return {by_uid[d["dashboardUid"]]: f"{conf['url']}/public-dashboards/{d['accessToken']}"
            for d in call(conf, "/api/dashboards/public-dashboards?perpage=100").get("publicDashboards") or []
            if d.get("isEnabled") and d.get("dashboardUid") in by_uid}


def push_one(conf: dict, name: str, uid: str, public: dict) -> None:
    board = json.loads(json.dumps(build(name, public)).replace("${DS_INFINITY}", uid))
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
