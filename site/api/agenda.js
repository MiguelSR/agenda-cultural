/* Agenda Cultural: client for the public events API. Docs: https://miguelsr.js.org/agenda-cultural/api/
 *
 *   <script src="https://miguelsr.js.org/agenda-cultural/api/agenda.js"></script>
 *   const r = await AgendaCultural.events({ near: "Granada", km: 30, from: "2026-12-05", to: "2026-12-14" });
 *   r.events.forEach((e) => console.log(e.date, e.title, e.venue, e.distance_km));
 *
 * The site is static (GitHub Pages), so the server can't filter: this downloads events.json once
 * (cached for the page's lifetime) and filters here. No dependencies; works in browsers and Node 18+.
 */
(function (root) {
  "use strict";
  const script = typeof document !== "undefined" && document.currentScript;
  const DEFAULT_BASE = script && script.src ? script.src.replace(/[^/]*$/, "") : "https://miguelsr.js.org/agenda-cultural/api/";
  const cache = {};

  const fold = (s) => (s || "").toString().normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "");
  const list = (v) => (v == null || v === "" ? [] : Array.isArray(v) ? v : String(v).split(",")).map((x) => String(x).trim()).filter(Boolean);
  const isoDay = (d) => (d instanceof Date ? d.toISOString().slice(0, 10) : d);

  function km(lat1, lon1, lat2, lon2) {
    const r = Math.PI / 180, a = Math.sin(((lat2 - lat1) * r) / 2) ** 2 +
      Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(((lon2 - lon1) * r) / 2) ** 2;
    return 6371 * 2 * Math.asin(Math.sqrt(a));
  }

  function get(base, file) {
    const url = base + file;
    if (!cache[url]) cache[url] = fetch(url).then((r) => {
      if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
      return r.json();
    }).catch((e) => { delete cache[url]; throw e; });
    return cache[url];
  }

  /** Where `near` is: a town we have events in, else a province. {name, province, lat, lon} or null. */
  function resolve(places, near) {
    const q = fold(near);
    if (!q) return null;
    const towns = places.towns, provs = places.provinces;
    const t = towns.find((x) => fold(x.name) === q) ||
      towns.find((x) => x.name.split(/\s*[/-]\s*/).some((w) => fold(w) === q)); // "Bilbao" ↔ "Bilbao-Bilbo"
    if (t) return { name: t.name, province: t.province, lat: t.lat, lon: t.lon, kind: "town" };
    const p = provs.find((x) => fold(x.name) === q);
    if (p) return { name: p.name, province: p.name, lat: p.lat, lon: p.lon, kind: "province" };
    const s = towns.find((x) => fold(x.name).startsWith(q));
    return s ? { name: s.name, province: s.province, lat: s.lat, lon: s.lon, kind: "town" } : null;
  }

  /** Read options from a query string / URLSearchParams / location.search. */
  function params(search) {
    const p = search instanceof URLSearchParams ? search : new URLSearchParams(search || "");
    const o = {};
    for (const k of ["near", "lat", "lon", "km", "from", "to", "q", "fit", "limit", "province", "style"]) {
      if (p.has(k) && p.get(k) !== "") o[k] = p.get(k);
    }
    return o;
  }

  /** Filter already-downloaded data. Same options as events(); returns {events, center, total}. */
  function filter(data, places, opts) {
    const o = opts || {};
    let center = null;
    if (o.lat != null && o.lon != null && o.lat !== "" && o.lon !== "") {
      center = { name: null, lat: +o.lat, lon: +o.lon, kind: "point" };
      if (!isFinite(center.lat) || !isFinite(center.lon)) throw new Error("lat/lon no válidos");
    } else if (o.near) {
      center = resolve(places, o.near);
      if (!center) throw new Error(`Lugar desconocido: "${o.near}". Usa un pueblo con eventos, una provincia o lat/lon.`);
    }
    const radius = o.km != null && o.km !== "" ? +o.km : 25;
    const from = isoDay(o.from) || new Date().toISOString().slice(0, 10);
    const to = isoDay(o.to) || null;
    const provs = new Set(list(o.province || o.provinces).map(fold));
    const styles = new Set(list(o.style || o.styles));
    const minFit = o.fit != null && o.fit !== "" ? +o.fit : 1;
    const words = fold(o.q) ? (o.q + "").split(/\s+/).map(fold).filter(Boolean) : [];
    const out = [];
    for (const e of data.events) {
      if (e.date < from || (to && e.date > to)) continue;
      if ((e.fit == null ? 1 : e.fit) < minFit) continue;
      if (provs.size && !provs.has(fold(e.province))) continue;
      if (styles.size && !e.styles.some((s) => styles.has(s))) continue;
      if (words.length) {
        const hay = fold([e.title, e.venue, e.city, (e.artists || []).join(" "), e.description].join(" "));
        if (!words.every((w) => hay.includes(w))) continue;
      }
      let d = null;
      if (center) {
        if (e.lat == null) continue;
        d = km(center.lat, center.lon, e.lat, e.lon);
        if (d > radius) continue;
      }
      out.push(d == null ? e : Object.assign({}, e, { distance_km: Math.round(d * 10) / 10 }));
    }
    out.sort((a, b) => (a.date + (a.time || "99")).localeCompare(b.date + (b.time || "99")) ||
      (a.distance_km || 0) - (b.distance_km || 0));
    const limit = o.limit != null && o.limit !== "" ? +o.limit : 0;
    return { total: out.length, events: limit > 0 ? out.slice(0, limit) : out,
      center, km: center ? radius : null, from, to };
  }

  /**
   * events(opts) → Promise<{events, total, center, km, from, to, meta}>
   *   near:      town or province name ("Granada", "Órgiva", "Bizkaia"); or lat + lon
   *   km:        radius around near/lat-lon (default 25)
   *   from, to:  "YYYY-MM-DD" (from defaults to today; to open-ended)
   *   province:  name or list, style: key or list (metal, punk…), q: text, fit: minimum 0–3 (default 1)
   *   limit:     max events returned (total still counts all matches)
   *   base:      API folder URL (defaults to where agenda.js was loaded from)
   */
  async function events(opts) {
    const o = opts || {};
    const base = o.base || DEFAULT_BASE;
    const needPlaces = !!o.near && (o.lat == null || o.lat === "");
    const [data, places] = await Promise.all([get(base, "events.json"), needPlaces ? get(base, "places.json") : null]);
    const r = filter(data, places || { towns: [], provinces: [] }, o);
    r.meta = { generated: data.generated, attribution: data.attribution, version: data.version, docs: data.docs };
    return r;
  }

  const api = { events, filter, params, resolve, km, version: 1 };
  root.AgendaCultural = api;
  if (typeof module === "object" && module.exports) module.exports = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
