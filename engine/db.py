"""SQLite state: world clock, episodic log, thoughts, API call counter."""
import sqlite3
from engine import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS world (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS episodes (
  id INTEGER PRIMARY KEY,
  ts TEXT DEFAULT (datetime('now')),
  world_day INTEGER NOT NULL,
  kind TEXT NOT NULL,
  who TEXT,
  content TEXT NOT NULL,
  importance REAL DEFAULT 0.5
);
CREATE TABLE IF NOT EXISTS thoughts (
  id INTEGER PRIMARY KEY,
  ts TEXT DEFAULT (datetime('now')),
  world_day INTEGER NOT NULL,
  trigger TEXT,
  content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_calls (day TEXT PRIMARY KEY, n INTEGER NOT NULL);
"""


def conn():
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with conn() as c:
        c.executescript(SCHEMA)
        c.execute("INSERT OR IGNORE INTO world(key, value) VALUES ('day', '1')")


def get_day():
    with conn() as c:
        return int(c.execute("SELECT value FROM world WHERE key='day'").fetchone()[0])


def set_day(day):
    with conn() as c:
        c.execute("UPDATE world SET value=? WHERE key='day'", (str(day),))


def add_episode(kind, content, who=None, importance=0.5):
    with conn() as c:
        c.execute(
            "INSERT INTO episodes(world_day, kind, who, content, importance) VALUES (?,?,?,?,?)",
            (get_day(), kind, who, content, importance),
        )


def episodes_for_day(day):
    with conn() as c:
        return c.execute(
            "SELECT * FROM episodes WHERE world_day=? ORDER BY id", (day,)
        ).fetchall()


def add_thought(content, trigger=None):
    if not content:
        return
    if not isinstance(content, str):
        content = str(content)
    with conn() as c:
        c.execute(
            "INSERT INTO thoughts(world_day, trigger, content) VALUES (?,?,?)",
            (get_day(), trigger, content),
        )


def thoughts_for_day(day):
    with conn() as c:
        return c.execute(
            "SELECT * FROM thoughts WHERE world_day=? ORDER BY id", (day,)
        ).fetchall()


def count_and_log_call(real_day):
    """Adds one to today's call counter and returns the new total."""
    with conn() as c:
        c.execute(
            "INSERT INTO api_calls(day, n) VALUES (?, 1) "
            "ON CONFLICT(day) DO UPDATE SET n = n + 1",
            (real_day,),
        )
        return c.execute("SELECT n FROM api_calls WHERE day=?", (real_day,)).fetchone()[0]
