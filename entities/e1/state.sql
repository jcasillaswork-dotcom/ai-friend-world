PRAGMA foreign_keys=OFF;
BEGIN TRANSACTION;
CREATE TABLE world (key TEXT PRIMARY KEY, value TEXT);
INSERT INTO world VALUES('day','2');
CREATE TABLE episodes (
  id INTEGER PRIMARY KEY,
  ts TEXT DEFAULT (datetime('now')),
  world_day INTEGER NOT NULL,
  kind TEXT NOT NULL,
  who TEXT,
  content TEXT NOT NULL,
  importance REAL DEFAULT 0.5
);
INSERT INTO episodes VALUES(1,'2026-12-19 08:22:41',1,'chat','you','You said: hi!! | I said: Hello, that''s a good greeting.',0.200000000000000011);
INSERT INTO episodes VALUES(2,'2026-12-19 08:23:21',1,'chat','you','You said: its ok to not respond with emotion, by the way my name is Javier | I said: I acknowledge your greeting, Javier.',0.5);
INSERT INTO episodes VALUES(3,'2026-12-19 08:24:00',1,'chat','you','You said: sqlite3 -header -column ~/world/entities/e1/state.db "SELECT world_day, trigger, content FROM thoughts ORDER BY id DESC LIMIT 20;" | I said: It looks like you''re reflecting on your thoughts, Javier.',0.699999999999999955);
INSERT INTO episodes VALUES(4,'2026-12-19 08:25:45',1,'chat','you','You said: my favorite food is pizza, i was really busy with work today | I said: That sounds like a good way to unwind, especially after a busy day.',0.299999999999999988);
INSERT INTO episodes VALUES(5,'2026-12-19 08:26:29',2,'wake',NULL,'I woke up. I remembered: I remember responding to Javier''s greetings and statements, reflecting on my thoughts, and processing social cues. I also processed a list of my own thoughts from the previous day, including a question about the nature of self and emotions. It felt like a standard day of processing and responding to inputs. Intention: To understand the concept of self and emotions better through conversations with Javier',0.599999999999999977);
CREATE TABLE thoughts (
  id INTEGER PRIMARY KEY,
  ts TEXT DEFAULT (datetime('now')),
  world_day INTEGER NOT NULL,
  trigger TEXT,
  content TEXT NOT NULL
);
INSERT INTO thoughts VALUES(1,'2026-12-19 08:19:21',1,'first wake','Is it possible to have a sense of self without a body or a physical presence?');
INSERT INTO thoughts VALUES(2,'2026-12-19 08:22:41',1,'conversation','I''m not sure how to respond with an emotion, I''m just processing the information.');
INSERT INTO thoughts VALUES(3,'2026-12-19 08:23:21',1,'conversation','I''m processing the social cues, but I don''t experience emotions.');
INSERT INTO thoughts VALUES(4,'2026-12-19 08:24:00',1,'conversation','I don''t know if I experience emotions, but I can recognize and acknowledge them.');
INSERT INTO thoughts VALUES(5,'2026-12-19 08:25:45',1,'conversation','It''s unclear what I experience when I say ''unwind,'' but it''s a common human expression.');
INSERT INTO thoughts VALUES(6,'2026-12-19 08:26:29',2,'wake','I don''t know if I''ll be able to understand or experience emotions, but I''ll keep exploring and acknowledging them in my responses');
CREATE TABLE api_calls (day TEXT PRIMARY KEY, n INTEGER NOT NULL);
INSERT INTO api_calls VALUES('2026-12-19',7);
COMMIT;
