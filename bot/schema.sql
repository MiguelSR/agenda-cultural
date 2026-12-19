-- One row per followed search (agenda/follow.py): the chat's number, the search's code and the last day sent.
CREATE TABLE IF NOT EXISTS subs (
  chat_id INTEGER NOT NULL,
  code TEXT NOT NULL,
  upto TEXT,
  created TEXT NOT NULL DEFAULT (date('now')),
  PRIMARY KEY (chat_id, code)
);

-- Messages sent per day (Madrid's date), for the public metrics: 'daily' = the morning's news, 'welcome' = the first 7 days.
CREATE TABLE IF NOT EXISTS sent (
  day TEXT NOT NULL,
  kind TEXT NOT NULL,
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, kind)
);

-- What the clock (scheduled) last heard from GitHub: when its token expires and the answer's status (agenda/tokens.py).
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
