"""Energy meters: social, focus, curiosity, mood (0 to 100).
They drain and recover with activity and shape how the entity behaves.

See them:        python -m engine.meters
Apply activity:  python -m engine.meters apply dealing 4
Set by hand:     python -m engine.meters set social 15
"""
import csv
import sys
from engine import config, db

NAMES = ["social", "focus", "curiosity", "mood"]
START = {"social": 80, "focus": 80, "curiosity": 70, "mood": 60}

# Change per world hour (or per event, for the "event" ones). Tune freely.
EFFECTS = {
    "dealing":           {"social": -10, "focus": -6, "curiosity": -4},
    "busy_table":        {"social": -15, "focus": -8, "curiosity": -2},
    "break":             {"social": +8,  "focus": +10, "mood": +2},
    "chat_close_friend": {"social": +5,  "focus": -2, "curiosity": +2, "mood": +5},
    "hobby":             {"social": -1,  "focus": -5, "curiosity": +12, "mood": +3},
    "conflict":          {"social": -10, "mood": -8},   # per event
    "praise":            {"mood": +6},                  # per event
    "win":               {"mood": +6},                  # per event
}

# A whole night of sleep: restore up to these levels, nudge curiosity, settle mood.
SLEEP_FLOOR = {"social": 85, "focus": 90}
SLEEP_CURIOSITY = +5
MOOD_HOME = 60

LOW, HIGH = 30, 70

PROMPT = """Your energy right now: {levels}.
Let these shape you naturally, without announcing numbers: when social is low you are
quieter and shorter and want space; when focus is low you avoid heavy thinking; when
curiosity is high your attention wanders toward interesting things; your mood colors your tone."""

CSV = config.ROOT / "logs" / "meters.csv"


def ensure():
    db.init()
    with db.conn() as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS meters ("
            "name TEXT PRIMARY KEY, value REAL NOT NULL, updated_day INTEGER)"
        )
        for name, v in START.items():
            c.execute("INSERT OR IGNORE INTO meters VALUES (?,?,1)", (name, v))


def get():
    ensure()
    with db.conn() as c:
        rows = c.execute("SELECT name, value FROM meters").fetchall()
    values = {r["name"]: r["value"] for r in rows}
    return {n: values[n] for n in NAMES}


def _save(values, why):
    day = db.get_day()
    with db.conn() as c:
        for n, v in values.items():
            c.execute(
                "UPDATE meters SET value=?, updated_day=? WHERE name=?",
                (round(max(0.0, min(100.0, v)), 1), day, n),
            )
    _log(why)


def _log(why):
    CSV.parent.mkdir(parents=True, exist_ok=True)
    new = not CSV.exists()
    m = get()
    with CSV.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["day", "why"] + NAMES)
        w.writerow([db.get_day(), why] + [m[n] for n in NAMES])


def apply(activity, hours=1.0):
    if activity not in EFFECTS:
        raise ValueError(f"Unknown activity '{activity}'. Known: {', '.join(EFFECTS)}")
    values = get()
    for n, change in EFFECTS[activity].items():
        values[n] += change * hours
    _save(values, f"{activity} x{hours:g}")
    return get()


def sleep():
    values = get()
    for n, floor in SLEEP_FLOOR.items():
        values[n] = max(values[n], floor)
    values["curiosity"] += SLEEP_CURIOSITY
    values["mood"] += (MOOD_HOME - values["mood"]) * 0.5
    _save(values, "sleep")
    return get()


def set_value(name, value):
    values = get()
    values[name] = float(value)
    _save(values, f"set {name}")


def level(v):
    return "low" if v < LOW else "high" if v > HIGH else "ok"


def describe():
    return ", ".join(f"{n}: {level(v)} ({v:.0f})" for n, v in get().items())


def prompt_block():
    return PROMPT.format(levels=describe())


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["apply"] and len(args) >= 2:
        apply(args[1], float(args[2]) if len(args) > 2 else 1.0)
    elif args[:1] == ["set"] and len(args) == 3:
        set_value(args[1], args[2])
    elif args[:1] == ["sleep"]:
        sleep()
    elif args:
        print(__doc__)
        sys.exit(1)
    print(describe())
