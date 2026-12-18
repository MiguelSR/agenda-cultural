// Runs bot/worker.js with Telegram, D1 and the site faked (tests/test_follow.py). argv: site dir, then messages.
import { readFileSync } from "node:fs";
const [site, ...texts] = process.argv.slice(2);
const sent = [], rows = [];
globalThis.fetch = async (url, opt) => {
  if (url.startsWith("https://agendaunderground.es/")) {
    const body = readFileSync(site + "/" + url.slice(29), "utf8");
    return { json: async () => JSON.parse(body) };
  }
  sent.push(JSON.parse(opt.body));
  return { ok: true, json: async () => ({ ok: true }), text: async () => "" };
};
const stmt = (sql) => ({
  bind: (...a) => ({
    all: async () => ({ results: rows.filter((r) => r.chat_id === a[0]).map((r) => ({ code: r.code })) }),
    run: async () => {
      if (sql.startsWith("INSERT")) rows.push({ chat_id: a[0], code: a[1], upto: "yesterday" });
      if (sql.startsWith("DELETE")) rows.splice(0, rows.length, ...rows.filter((r) => r.chat_id !== a[0] || (a.length > 1 && r.code !== a[1])));
    },
  }),
});
const env = { DB: { prepare: stmt }, BOT_TOKEN: "x", TG_SECRET: "s", FOLLOW_KEY: "k" };
const { default: worker } = await import(new URL("../bot/worker.js", import.meta.url));
for (const text of texts) {
  await worker.fetch(new Request("https://w.test/tg", { method: "POST", headers: { "X-Telegram-Bot-Api-Secret-Token": "s" },
    body: JSON.stringify({ message: { chat: { id: 7, type: "private" }, text } }) }), env);
}
console.log(JSON.stringify({ sent, rows }));
