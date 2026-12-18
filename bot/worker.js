// The public Telegram bot of agendaunderground.es (agenda/follow.py says how it all fits).
// POST /tg     Telegram's webhook (checked by its secret header): /start <code>, /lista, /dejar N, /baja.
// GET  /subs   every followed search, for the morning's send (GitHub Actions; Bearer FOLLOW_KEY).
// GET  /stats  how many chats and distinct searches (public: counts only, for Grafana).
// POST /done   what that send did: {done: [{chat_id, code, upto}], gone: [chat_id]}.
// Kept per search: the chat's number, the code, the last day sent. Nothing else.
const SITE = "https://agendaunderground.es/";
const MAX_FOLLOWS = 10;
const CODE = /^[A-Za-z0-9_-]{1,64}$/;
const PRIVACY = "Solo guardo el número de este chat y lo que sigues; /baja lo borra todo al momento.";
const HELP = "Para seguir una búsqueda, filtra la agenda en " + SITE + " (provincia, estilo o una palabra) y pulsa «Seguir en Telegram».\n\n" +
  "/lista lo que sigues · /dejar N deja de seguir una · /baja lo borra todo";

let lists = null;
async function names() {
  if (!lists) lists = await (await fetch(SITE + "seguir.json", { cf: { cacheTtl: 3600 } })).json();
  return lists;
}

// Same as follow.decode / follow.label in Python
async function describe(code) {
  if (!CODE.test(code)) return null;
  if (code === "t") return "todos los conciertos en toda España";
  const L = await names();
  let p = [], s = [], q = "";
  for (const part of code.split("_")) {
    const k = part[0], v = part.slice(1);
    const idx = (c) => L.a.indexOf(c);
    if (k === "p" && v && [...v].every((c) => idx(c) >= 0 && idx(c) < L.p.length)) p = [...v].map((c) => idx(c)).sort((a, b) => a - b).map((i) => L.p[i]);
    else if (k === "s" && v && [...v].every((c) => idx(c) >= 0 && idx(c) < L.s.length)) s = [...v].map((c) => idx(c)).sort((a, b) => a - b).map((i) => L.s[i][1]);
    else if (k === "q" && v) q = v.replace(/-/g, " ");
    else return null;
  }
  const what = [...(q ? [`«${q}»`] : []), ...s].join(", ") || "todos los conciertos";
  const where = !p.length ? "toda España" : p.length === 1 ? p[0] : p.slice(0, -1).join(", ") + " y " + p.at(-1);
  return `${what} en ${where}`;
}

async function say(env, chat, text) {
  await fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/sendMessage`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chat, text, disable_web_page_preview: true }),
  });
}

async function onMessage(env, m) {
  if (!m || !m.chat || m.chat.type !== "private" || typeof m.text !== "string") return;  // groups and channels: nothing
  const chat = m.chat.id, [cmd, arg = ""] = m.text.trim().split(/\s+/, 2);
  const mine = async () => (await env.DB.prepare("SELECT code FROM subs WHERE chat_id=? ORDER BY created, code").bind(chat).all()).results;
  if (cmd === "/start" && arg) {
    const what = await describe(arg);
    if (!what) return say(env, chat, "No entiendo ese enlace. " + HELP);
    const have = await mine();
    if (!have.some((r) => r.code === arg) && have.length >= MAX_FOLLOWS)
      return say(env, chat, `Ya sigues ${MAX_FOLLOWS} búsquedas, que es el máximo. /lista para ver cuáles y /dejar N para quitar una.`);
    await env.DB.prepare("INSERT OR IGNORE INTO subs(chat_id, code) VALUES (?, ?)").bind(chat, arg).run();
    return say(env, chat, `Hecho: cada mañana te mandaré los conciertos nuevos de ${what}. El primer mensaje, mañana, con lo que ya hay.\n\n${PRIVACY}`);
  }
  if (cmd === "/lista") {
    const have = await mine();
    if (!have.length) return say(env, chat, "No sigues ninguna búsqueda. " + HELP);
    const ls = await Promise.all(have.map(async (r, i) => `${i + 1}. ${await describe(r.code)}`));
    return say(env, chat, "Sigues:\n" + ls.join("\n") + "\n\n/dejar N para dejar una · /baja para borrarlo todo");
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

const authed = (req, env) => env.FOLLOW_KEY && req.headers.get("Authorization") === `Bearer ${env.FOLLOW_KEY}`;

export default {
  async fetch(req, env) {
    const path = new URL(req.url).pathname;
    if (path === "/tg" && req.method === "POST") {
      if (!env.TG_SECRET || req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.TG_SECRET) return new Response("no", { status: 403 });
      const u = await req.json();
      if (u.my_chat_member && u.my_chat_member.new_chat_member?.status === "kicked")  // blocked the bot: forget the chat
        await env.DB.prepare("DELETE FROM subs WHERE chat_id=?").bind(u.my_chat_member.chat.id).run();
      else await onMessage(env, u.message);
      return new Response("ok");
    }
    if (path === "/stats" && req.method === "GET")  // counts only, for the public metrics (agenda/metrics.py)
      return Response.json(await env.DB.prepare("SELECT COUNT(DISTINCT chat_id) AS users, COUNT(DISTINCT code) AS searches FROM subs").first());
    if (path === "/subs" && req.method === "GET" && authed(req, env))
      return Response.json((await env.DB.prepare("SELECT chat_id, code, upto FROM subs").all()).results);
    if (path === "/done" && req.method === "POST" && authed(req, env)) {
      const b = await req.json(), st = [];
      for (const d of b.done || []) st.push(env.DB.prepare("UPDATE subs SET upto=? WHERE chat_id=? AND code=?").bind(d.upto, d.chat_id, d.code));
      for (const c of b.gone || []) st.push(env.DB.prepare("DELETE FROM subs WHERE chat_id=?").bind(c));
      if (st.length) await env.DB.batch(st);
      return Response.json({ ok: true });
    }
    return Response.redirect(SITE, 302);
  },
};
