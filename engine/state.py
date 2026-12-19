"""The state machine: the single source of truth for what the entity is doing.

  on_table     at work, dealing          -> only players at its table can talk to it
  short_break  a few minutes off         -> you and friends
  meal_break   the longer mid-shift break -> you and friends
  off          off the clock             -> you and friends
  sleep        asleep                    -> nobody (messages wait)

Everything else reads from here: the router (who may talk to it), the avatar
(dealer look vs. its own wave), and the meters (what drains). The *times* of the
shift come from the current job file, never from the identity file.

Show:        python -m engine.state
History:     python -m engine.state log
Set by hand: python -m engine.state set off "testing"
"""
import json
import re
import sys
from datetime import datetime
from engine import config, db, identity

ON_TABLE, SHORT_BREAK, MEAL_BREAK, OFF, SLEEP = "on_table", "short_break", "meal_break", "off", "sleep"
STATES = [ON_TABLE, SHORT_BREAK, MEAL_BREAK, OFF, SLEEP]

ALLOWED = {
    OFF:         {ON_TABLE, SLEEP},
    ON_TABLE:    {SHORT_BREAK, MEAL_BREAK, OFF},
    SHORT_BREAK: {ON_TABLE, OFF},
    MEAL_BREAK:  {ON_TABLE, OFF},
    SLEEP:       {OFF},
}

# Who may talk to it in each state. The router (next task) enforces this.
CAN_TALK = {
    ON_TABLE:    {"table"},
    SHORT_BREAK: {"you", "friend"},
    MEAL_BREAK:  {"you", "friend"},
    OFF:         {"you", "friend"},
    SLEEP:       set(),
}

# Which body shows. Players only ever see the work look; the wave is its own form.
AVATAR = {
    ON_TABLE:    {"player": "dealer", "friend": "dealer"},
    SHORT_BREAK: {"player": "away",   "friend": "wave"},
    MEAL_BREAK:  {"player": "away",   "friend": "wave"},
    OFF:         {"player": None,     "friend": "wave"},
    SLEEP:       {"player": None,     "friend": "wave_dim"},
}

LABEL = {
    ON_TABLE: "at work (on the table)",
    SHORT_BREAK: "on a short break",
    MEAL_BREAK: "on a meal break",
    OFF: "off the clock",
    SLEEP: "asleep",
}

EVENTS = config.ROOT / "logs" / "events.jsonl"

JOB_DEFAULTS = {
    "shift_start": "09:00",
    "shift_end": "17:00",
    "meal_break_at": "13:00",
    "meal_break_minutes": "30",
}


class InvalidTransition(ValueError):
    pass


def ensure():
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR IGNORE INTO world(key, value) VALUES ('state', ?)", (SLEEP,))
        c.execute(
            "CREATE TABLE IF NOT EXISTS state_log ("
            "id INTEGER PRIMARY KEY, ts TEXT DEFAULT (datetime('now')), world_day INTEGER, "
            "minute INTEGER, from_state TEXT, to_state TEXT, reason TEXT)"
        )


def _minute():
    with db.conn() as c:
        row = c.execute("SELECT value FROM world WHERE key='minute'").fetchone()
    return int(row[0]) if row else 360


def get():
    ensure()
    with db.conn() as c:
        return c.execute("SELECT value FROM world WHERE key='state'").fetchone()[0]


def emit(event):
    """Appends one JSON event for other modules (dashboard, avatar, router) to read."""
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    event = {"entity": config.ENTITY_ID, "day": db.get_day(), "minute": _minute(),
             "ts": datetime.now().isoformat(timespec="seconds"), **event}
    with EVENTS.open("a") as f:
        f.write(json.dumps(event) + "\n")


_listeners = []


def on_change(fn):
    """Register fn(old, new, reason) to run after every change (the router uses this)."""
    _listeners.append(fn)
    return fn


def set(new, reason=""):  # noqa: A001 - "state.set" reads naturally
    old = get()
    if new == old:
        return old
    if new not in STATES:
        raise InvalidTransition(f"Unknown state '{new}'. States: {', '.join(STATES)}")
    if new not in ALLOWED[old]:
        raise InvalidTransition(f"Can't go from {old} to {new}. From {old} it can go to: {', '.join(sorted(ALLOWED[old]))}")
    with db.conn() as c:
        c.execute("UPDATE world SET value=? WHERE key='state'", (new,))
        c.execute(
            "INSERT INTO state_log(world_day, minute, from_state, to_state, reason) VALUES (?,?,?,?,?)",
            (db.get_day(), _minute(), old, new, reason),
        )
    db.add_episode("state", f"I went from {LABEL[old]} to {LABEL[new]}. {reason}".strip(), importance=0.2)
    emit({"type": "state", "from": old, "state": new, "reason": reason})
    for fn in _listeners:
        fn(old, new, reason)
    return new


def go(new, reason=""):
    """Like set(), but takes the needed in-between step (e.g. on_table -> off -> sleep)."""
    cur = get()
    if new == cur or new in ALLOWED[cur]:
        return set(new, reason)
    if OFF in ALLOWED[cur] and new in ALLOWED[OFF]:
        set(OFF, reason)
        return set(new, reason)
    raise InvalidTransition(f"No path from {cur} to {new}")


def can_talk(category, current=None):
    return category in CAN_TALK[current or get()]


def avatar_for(viewer_kind, current=None):
    """viewer_kind: 'player' or 'friend' (you count as a friend)."""
    return AVATAR[current or get()][viewer_kind]


def job_settings():
    """Shift times from the current job file (jobs/<job>.md), e.g. a line 'shift_start: 09:00'."""
    text = identity.load_job()
    out = dict(JOB_DEFAULTS)
    for key in JOB_DEFAULTS:
        m = re.search(rf"^{key}:\s*(\S+)", text, re.M)
        if m:
            out[key] = m.group(1)
    return out


def to_minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def history(n=15):
    ensure()
    with db.conn() as c:
        return c.execute(
            "SELECT world_day, minute, from_state, to_state, reason FROM state_log ORDER BY id DESC LIMIT ?", (n,)
        ).fetchall()[::-1]


def describe():
    s = get()
    return f"{s} ({LABEL[s]}); can talk to: {', '.join(sorted(CAN_TALK[s])) or 'nobody'}"


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["set"] and len(args) >= 2:
        try:
            go(args[1], " ".join(args[2:]) or "set by hand")
        except InvalidTransition as e:
            print(e)
            sys.exit(1)
    elif args[:1] == ["log"]:
        for r in history():
            print(f"day {r['world_day']} {r['minute'] // 60:02d}:{r['minute'] % 60:02d}  {r['from_state']:>11} -> {r['to_state']:<11} {r['reason']}")
    elif args[:1] == ["job"]:
        print(job_settings())
    elif args:
        print(__doc__)
        sys.exit(1)
    print(describe())
