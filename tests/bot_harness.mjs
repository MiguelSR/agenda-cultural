// Runs bot/worker.js with Telegram, D1 and the site faked (tests/test_follow.py). argv: site dir, then messages;
// "button:N" presses the Nth button of the last message that had buttons.
import { readFileSync } from "node:fs";
const [site, ...texts] = process.argv.slice(2);
const sent = [], rows = [], counts = {};
let next = 1, buttons = [];
globalThis.fetch = async (url, opt) => {
  if (url.startsWith("https://agendaunderground.es/")) {
    const body = readFileSync(site + "/" + url.slice(29), "utf8");
    return { json: async () => JSON.parse(body) };
  }
  const body = JSON.parse(opt.body);
  sent.push({ method: url.split("/").pop(), ...body });
  if (body.reply_markup) buttons = body.reply_markup.inline_keyboard.flat();
  return { ok: true, json: async () => ({ ok: true }), text: async () => "" };
};
const stmt = (sql) => ({
  bind: (...a) => ({
    all: async () => ({ results: rows.filter((r) => r.chat_id === a[0]).map((r) => ({ id: r.id, code: r.code })) }),
    run: async () => {
      if (sql.startsWith("INSERT INTO sent")) counts[a[1]] = (counts[a[1]] || 0) + a[2];
      else if (sql.startsWith("INSERT")) rows.push({ id: next++, chat_id: a[0], code: a[1], upto: "yesterday" });
      else if (sql.includes("rowid=?")) rows.splice(0, rows.length, ...rows.filter((r) => !(r.id === a[0] && r.chat_id === a[1])));
      else if (sql.startsWith("DELETE")) rows.splice(0, rows.length, ...rows.filter((r) => r.chat_id !== a[0] || (a.length > 1 && r.code !== a[1])));
    },
  }),
});
const env = { DB: { prepare: stmt }, BOT_TOKEN: "x", TG_SECRET: "s", FOLLOW_KEY: "k" };
const { default: worker } = await import(new URL("../bot/worker.js", import.meta.url));
const chat = { id: 7, type: "private" };
for (const text of texts) {
  const update = text.startsWith("button:")
    ? { callback_query: { id: "q", data: buttons[Number(text.slice(7)) - 1].callback_data, message: { chat, message_id: 1 } } }
    : { message: { chat, text } };
  await worker.fetch(new Request("https://w.test/tg", { method: "POST", headers: { "X-Telegram-Bot-Api-Secret-Token": "s" },
    body: JSON.stringify(update) }), env);
}
console.log(JSON.stringify({ sent, rows, counts }));
