-- One row per followed search (agenda/follow.py): the chat's number, the search's code and the last day sent.
CREATE TABLE IF NOT EXISTS subs (
  chat_id INTEGER NOT NULL,
  code TEXT NOT NULL,
  upto TEXT,
  created TEXT NOT NULL DEFAULT (date('now')),
  PRIMARY KEY (chat_id, code)
);
