// The public Telegram bot of agendaunderground.es (agenda/follow.py says how it all fits).
// POST /tg     Telegram's webhook (checked by its secret header): /start <code>, /lista, /dejar N, /baja.
// GET  /subs   every followed search, for the morning's send (GitHub Actions; Bearer FOLLOW_KEY).
// GET  /stats  how many chats and distinct searches (public: counts only, for Grafana), and when the clock's token expires.
// POST /hook   sets Telegram's webhook with what the bot needs (messages, buttons); Bearer FOLLOW_KEY.
// POST /done   what that send did: {done: [{chat_id, code, upto}], gone: [chat_id]}.
// Kept per search: the chat's number, the code, the last day sent. Nothing else.
const SITE = "https://agendaunderground.es/";
const REF = "ref=telegram-avisos";  // on the messages' links, the same for everybody: GoatCounter's referrer (follow.REF)
const marked = (url) => url + (url.includes("?") ? "&" : "?") + REF;
const MAX_FOLLOWS = 10;
const CODE = /^[A-Za-z0-9_-]{1,64}$/;
const PRIVACY = "Solo guardo el número de este chat y lo que sigues; /baja lo borra todo al momento.";
const HELP = "Para seguir una búsqueda, filtra la agenda en " + SITE + " (provincia, estilo o una palabra) y pulsa «Seguir esta búsqueda en Telegram».\n\n" +
  "/lista lo que sigues · /dejar N deja de seguir una · /baja lo borra todo";

let lists = null;
async function names() {
  if (!lists) lists = await (await fetch(SITE + "seguir.json", { cf: { cacheTtl: 3600 } })).json();
  return lists;
}

// Same as follow.decode / follow.label in Python: {p: province names, s: style keys, q: words, label}
async function decode(code) {
  if (!CODE.test(code)) return null;
  const L = await names(), f = { p: [], s: [], q: "" };
  if (code !== "t") for (const part of code.split("_")) {
    const k = part[0], v = part.slice(1), idx = (c) => L.a.indexOf(c);
    if (k === "p" && v && [...v].every((c) => idx(c) >= 0 && idx(c) < L.p.length)) f.p = [...v].map(idx).sort((a, b) => a - b).map((i) => L.p[i]);
    else if (k === "s" && v && [...v].every((c) => idx(c) >= 0 && idx(c) < L.s.length)) f.s = [...v].map(idx).sort((a, b) => a - b).map((i) => L.s[i][0]);
    else if (k === "q" && v) f.q = v.replace(/-/g, " ");
    else return null;
  }
  const label = (k) => L.s.find((x) => x[0] === k)[1];
  const what = [...(f.q ? [`«${f.q}»`] : []), ...f.s.map(label)].join(", ") || "todos los conciertos";
  const where = !f.p.length ? "toda España" : f.p.length === 1 ? f.p[0] : f.p.slice(0, -1).join(", ") + " y " + f.p.at(-1);
  f.label = `${what} en ${where}`;
  return f;
}
const describe = async (code) => (await decode(code))?.label ?? null;

const slug = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const DAYS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
const MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const norm = (s) => (String(s ?? "").normalize("NFD").toLowerCase().match(/[a-z0-9]+/g) || []).join(" ");
function agendaLink(f) {
  const q = new URLSearchParams();
  if (f.p.length) q.set("prov", f.p.map(slug).sort().join(","));
  if (f.s.length) q.set("estilo", [...f.s].sort().join(","));
  if (f.q) q.set("q", f.q);
  return SITE + (q.toString() ? "?" + q.toString().replace(/%2C/g, ",") : "");
}
// follow._section and follow.message in Python, line for line: both must write the same message (a test compares them)
function section(L, prov, items, k) {
  const lines = [`<b>${esc(prov.toUpperCase())}</b>`];
  let last = null;
  for (const x of items.slice(0, k)) {
    if (x.d !== last) {
      const d = new Date(x.d + "T12:00:00Z");
      const day = DAYS[d.getUTCDay()];
      lines.push(`\n<u>${day[0].toUpperCase() + day.slice(1)} ${d.getUTCDate()} de ${MONTHS[d.getUTCMonth()]}</u>`);
      last = x.d;
    }
    let place = x.v || "";
    if (x.c && norm(x.c) !== norm(prov) && !norm(place).includes(norm(x.c))) place = place ? `${place}, ${x.c}` : x.c;
    const keys = L.s.map((y) => y[0]);
    const styles = x.g.filter((g) => keys.includes(g) && g !== "otros").sort((a, b) => keys.indexOf(a) - keys.indexOf(b))
      .map((g) => L.s[keys.indexOf(g)][1]).join(", ");
    lines.push((x.t ? `${x.t} · ` : "") + `<a href="${SITE}e/${esc(x.k)}?${REF}">${esc(x.ti)}</a>`
      + (place ? ` · ${esc(place)}` : "") + (styles ? ` · <b>${esc(styles)}</b>` : ""));
  }
  if (items.length > k) lines.push(`…y ${items.length - k} más en ${esc(prov)}`);
  return lines.join("\n");
}
const visible = (s) => s.replace(/<[^>]+>/g, "").length;  // Telegram counts 4096 characters without the tags
function message(L, fs, evs, first) {
  const head = [`<b>${first ? "Para empezar: los próximos 7 días" : "Conciertos nuevos en la agenda"}</b>`,
    ...fs.map((f) => `<a href="${esc(marked(agendaLink(f)))}">${esc(f.label)}</a>`)];
  const foot = ["/lista para ver o quitar tus búsquedas · /baja para borrarlo todo"];
  if (first) foot.push("", "A partir de ahora, te mandaré las novedades una vez al día.");
  const by = new Map();
  for (const x of evs) { const p = x.p || "Sin provincia"; if (!by.has(p)) by.set(p, []); by.get(p).push(x); }
  const at = (p) => (L.p.indexOf(p) >= 0 ? L.p.indexOf(p) : L.p.length);
  const order = [...by.keys()].sort((a, b) => at(a) - at(b));
  if (!evs.length) return [...head, "", "Ninguno por ahora; te aviso en cuanto aparezca.", "", ...foot].join("\n");
  let parts, rest;
  for (const k of [12, 8, 5, 3]) {
    parts = []; rest = 0;
    let size = [...head, ...foot].reduce((n, x) => n + visible(x) + 1, 0) + 60;
    for (const p of order) {
      const sec = section(L, p, by.get(p), k);
      if (rest || size + visible(sec) + 2 > 3800) { rest += by.get(p).length; continue; }
      parts.push(sec); size += visible(sec) + 2;
    }
    if (!rest) break;
  }
  const body = parts.join("\n\n") + (rest ? `\n\n…y ${rest} más en otras provincias` : "");
  return [...head, "", body, "", ...foot].join("\n");
}
// The first message: the next 7 days of the search at once (owner, 2026-12-18), from the site's seguir-7d.json
// (written by every build; follow.week_file).
async function welcome(f, today) {
  try {
    const L = await names();
    // a province's own file (a few KB) when the search names provinces: all of Spain (~400 KB) took ~9 of the
    // free plan's 10 ms of CPU, and a Worker over it is cut and Telegram retries minutes later
    const get = async (path) => (await fetch(SITE + path, { cf: { cacheTtl: 600 } })).json();
    const week = f.p.length && f.p.length <= 12
      ? (await Promise.all(f.p.map((p) => get(`seguir-7d/${L.p.indexOf(p)}.json`)))).flat()
        .sort((a, b) => a.d < b.d ? -1 : a.d > b.d ? 1 : (a.t || "") < (b.t || "") ? -1 : (a.t || "") > (b.t || "") ? 1 : 0)
      : await get("seguir-7d.json");
    today ??= new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" });
    const evs = week.filter((e) => e.d >= today && (!f.p.length || f.p.includes(e.p)) && (!f.s.length || e.g.some((g) => f.s.includes(g)))
      && (!f.q || e.h.includes(" " + f.q)));
    return message(L, [f], evs, true);
  } catch (e) { console.log("welcome failed", String(e && e.stack || e)); return null; }
}

async function tg(env, method, body) {
  const r = await fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/${method}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) console.log("telegram refused", method, r.status, (await r.text()).slice(0, 300));
  return r;
}
const say = (env, chat, text, html = false, markup = null) => tg(env, "sendMessage", {
  chat_id: chat, text, disable_web_page_preview: true, ...(html ? { parse_mode: "HTML" } : {}), ...(markup ? { reply_markup: markup } : {}) });

const searches = async (env, chat) =>
  (await env.DB.prepare("SELECT rowid AS id, code FROM subs WHERE chat_id=? ORDER BY created, code").bind(chat).all()).results;

// /lista: each search with a button that stops following it (owner, 2026-12-18: quitar filtros "dentro del propio bot";
// the web would be "mucho follón"). The button carries the row's id; a press edits the same message.
async function listing(env, chat) {
  const have = await searches(env, chat);
  if (!have.length) return { text: "No sigues ninguna búsqueda. " + HELP, markup: { inline_keyboard: [] } };
  const names = await Promise.all(have.map((r) => describe(r.code)));
  return {
    text: "Sigues:\n" + names.map((d, i) => `${i + 1}. ${d}`).join("\n") +
      "\n\nCada mañana te llega lo nuevo de todas en un solo mensaje. Pulsa una para dejar de seguirla; /baja lo borra todo.",
    markup: { inline_keyboard: have.map((r, i) => [{ text: `✕ Quitar ${i + 1}`, callback_data: `d:${r.id}` }]) },
  };
}
async function onButton(env, q) {
  const chat = q.message?.chat?.id;
  if (!chat || q.message.chat.type !== "private") return;
  const m = /^d:(\d+)$/.exec(q.data || "");
  if (m) await env.DB.prepare("DELETE FROM subs WHERE rowid=? AND chat_id=?").bind(Number(m[1]), chat).run();
  await tg(env, "answerCallbackQuery", { callback_query_id: q.id, text: m ? "Quitada" : "" });
  const l = await listing(env, chat);
  await tg(env, "editMessageText", { chat_id: chat, message_id: q.message.message_id, text: l.text, reply_markup: l.markup });
}

async function onMessage(env, m) {
  if (!m || !m.chat || m.chat.type !== "private" || typeof m.text !== "string") return;  // groups and channels: nothing
  const chat = m.chat.id, [cmd, arg = ""] = m.text.trim().split(/\s+/, 2);
  const mine = () => searches(env, chat);
  if (cmd === "/start" && arg) {
    const f = await decode(arg);
    if (!f) return say(env, chat, "No entiendo ese enlace. " + HELP);
    const have = await mine();
    if (have.some((r) => r.code === arg)) return say(env, chat, `Ya seguías ${f.label}. /lista para ver lo que sigues.`);
    if (have.length >= MAX_FOLLOWS)
      return say(env, chat, `Ya sigues ${MAX_FOLLOWS} búsquedas, que es el máximo. /lista para ver cuáles y /dejar N para quitar una.`);
    // upto = yesterday: the morning's send starts with what came in today (a show of today may repeat; none is missed)
    await env.DB.prepare("INSERT OR IGNORE INTO subs(chat_id, code, upto) VALUES (?, ?, date('now', '-1 day'))").bind(chat, arg).run();
    const soon = "Para ir empezando, ahora te mando lo que hay en los próximos 7 días de esta búsqueda; puede tardar unos segundos.";
    if (!have.length) await say(env, chat, `Hecho: cada mañana te mandaré los conciertos nuevos de ${f.label}.\n\n${soon}\n\n${PRIVACY}`);
    else {  // another search: say it joins the others (owner, 2026-12-18: "que lo deje claro")
      const all = await Promise.all([...have.map((r) => r.code), arg].map(describe));
      await say(env, chat, `Añadida a tus búsquedas. Ahora sigues:\n${all.map((d, i) => `${i + 1}. ${d}`).join("\n")}\n\n` +
        `Cada mañana te llegará lo nuevo de todas juntas, en un solo mensaje y sin repetidos. Para quitar alguna: /lista.\n\n${soon}`);
    }
    const first = await welcome(f);
    if (first) { await say(env, chat, first, true); await counted(env, "welcome").run(); }
    else console.log("no welcome for", arg);
    return;
  }
  if (cmd === "/lista") {
    const l = await listing(env, chat);
    return say(env, chat, l.text, false, l.markup);
  }
  if (cmd === "/dejar") {
    const have = await mine(), i = parseInt(arg, 10) - 1;
    if (!(i >= 0 && i < have.length)) return say(env, chat, "Dime cuál con su número de /lista, por ejemplo /dejar 1.");
    await env.DB.prepare("DELETE FROM subs WHERE chat_id=? AND code=?").bind(chat, have[i].code).run();
    return say(env, chat, `Ya no sigues ${await describe(have[i].code)}.`);
  }
  if (cmd === "/baja" || cmd === "/stop") {
    await env.DB.prepare("DELETE FROM subs WHERE chat_id=?").bind(chat).run();
    return say(env, chat, "Borrado: no guardo nada de este chat y no te llegará nada más.");
  }
  return say(env, chat, HELP);
}

// messages sent per day, for the public metrics (counts only)
const madrid = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Madrid" });
const counted = (env, kind, n = 1) => env.DB.prepare(
  "INSERT INTO sent (day, kind, n) VALUES (?, ?, ?) ON CONFLICT (day, kind) DO UPDATE SET n = n + excluded.n").bind(madrid(), kind, n);

const authed = (req, env) => env.FOLLOW_KEY && req.headers.get("Authorization") === `Bearer ${env.FOLLOW_KEY}`;

// GitHub's own schedule comes hours late or not at all (2026-12-19: no daily run, no 9:00 send): Cloudflare's clock
// starts those workflows instead (wrangler.toml's crons, in UTC), with a token that can only start this repo's workflows
export const CRONS = { "30 4 * * *": "daily-run.yml", "0 13 * * *": "follow.yml", "7 * * * *": "telegram.yml" };

export default {
  async scheduled(ev, env) {
    const wf = CRONS[ev.cron];
    if (!wf || !env.GH_DISPATCH) return;
    const r = await fetch(`https://api.github.com/repos/MiguelSR/agenda-cultural/actions/workflows/${wf}/dispatches`, {
      method: "POST", body: JSON.stringify({ ref: "main" }),
      headers: { Authorization: `Bearer ${env.GH_DISPATCH}`, Accept: "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "agenda-seguir" } });
    if (!r.ok) console.log("dispatch", wf, r.status);  // in the dashboard's logs; never the token
    // when the token expires (GitHub says it on every answer), for the owner's notice a week before (agenda/tokens.py)
    await env.DB.prepare("INSERT OR REPLACE INTO meta (key, value) VALUES ('clock', ?)").bind(JSON.stringify({
      expires: r.headers.get("github-authentication-token-expiration"), status: r.status, at: new Date().toISOString() })).run();
  },

  async fetch(req, env) {
    const path = new URL(req.url).pathname;
    if (path === "/tg" && req.method === "POST") {
      if (!env.TG_SECRET || req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.TG_SECRET) return new Response("no", { status: 403 });
      const u = await req.json();
      if (u.my_chat_member && u.my_chat_member.new_chat_member?.status === "kicked")  // blocked the bot: forget the chat
        await env.DB.prepare("DELETE FROM subs WHERE chat_id=?").bind(u.my_chat_member.chat.id).run();
      else if (u.callback_query) await onButton(env, u.callback_query);
      else await onMessage(env, u.message);
      return new Response("ok");
    }
    if (path === "/stats" && req.method === "GET")  // counts only, for the public metrics (agenda/metrics.py)
      return Response.json({ ...(await env.DB.prepare("SELECT COUNT(DISTINCT chat_id) AS users, COUNT(DISTINCT code) AS searches FROM subs").first()),
        sent: (await env.DB.prepare("SELECT day, kind, n FROM sent WHERE day >= date('now', '-30 days')").all()).results,
        clock: JSON.parse((await env.DB.prepare("SELECT value FROM meta WHERE key='clock'").first())?.value || "null") });
    if (path === "/hook" && req.method === "POST" && authed(req, env)) {  // follow.send, each morning: the webhook as needed
      const r = await tg(env, "setWebhook", { url: new URL(req.url).origin + "/tg", secret_token: env.TG_SECRET,
        allowed_updates: ["message", "my_chat_member", "callback_query"] });
      return Response.json(await r.json());
    }
    if (path === "/subs" && req.method === "GET" && authed(req, env))
      return Response.json((await env.DB.prepare("SELECT chat_id, code, upto FROM subs").all()).results);
    if (path === "/done" && req.method === "POST" && authed(req, env)) {
      const b = await req.json(), st = [];
      for (const d of b.done || []) st.push(env.DB.prepare("UPDATE subs SET upto=? WHERE chat_id=? AND code=?").bind(d.upto, d.chat_id, d.code));
      for (const c of b.gone || []) st.push(env.DB.prepare("DELETE FROM subs WHERE chat_id=?").bind(c));
      if (b.sent) st.push(counted(env, "daily", b.sent));
      if (st.length) await env.DB.batch(st);
      return Response.json({ ok: true });
    }
    return Response.redirect(SITE, 302);
  },
};
