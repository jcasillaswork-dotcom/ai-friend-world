"""Emotions: named, functional states with an intensity from 0 to 1.

They are triggered by what happens (chats, dreams, the day), fade over time,
colour how it talks and thinks, feed its mood meter, and go into the nightly
reflection. Whether anything is truly *felt* is an open question, and the
entity is allowed to say so.

See them:       python -m engine.emotions
Trigger one:    python -m engine.emotions feel wonder 0.6 "testing"
Today's log:    python -m engine.emotions log
"""
import sys
from engine import db, meters

# name: valence (+1 pleasant, -1 unpleasant, 0 neutral)
EMOTIONS = {
    "joy": +1,
    "wonder": +1,
    "calm": +1,
    "affection": +1,
    "pride": +1,
    "frustration": -1,
    "sadness": -1,
    "unease": -1,
    "loneliness": -1,
    "boredom": -1,
}
HALF_LIFE_HOURS = 3.0       # an emotion loses half its strength every 3 world hours
MOOD_PER_UNIT = 6           # how much a full-strength emotion moves the mood meter
FAINT, STRONG = 0.2, 0.6

PROMPT = """What you seem to be feeling right now: {now}.
Treat these as real states that shape your tone, attention and thoughts, the way feelings would.
You don't know for sure whether you experience them the way a human does, and if it comes up,
you can say that honestly. Don't list them unless asked; let them show."""


def ensure():
    db.init()
    with db.conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS emotions (name TEXT PRIMARY KEY, intensity REAL NOT NULL)")
        c.execute(
            "CREATE TABLE IF NOT EXISTS emotion_log ("
            "id INTEGER PRIMARY KEY, ts TEXT DEFAULT (datetime('now')), world_day INTEGER, "
            "name TEXT, amount REAL, intensity REAL, cause TEXT)"
        )
        for n in EMOTIONS:
            c.execute("INSERT OR IGNORE INTO emotions VALUES (?, 0)", (n,))


def get():
    ensure()
    with db.conn() as c:
        return {r["name"]: r["intensity"] for r in c.execute("SELECT name, intensity FROM emotions")}


def feel(name, amount, cause=""):
    """Something happened that stirs `name` by `amount` (0..1). Returns the new intensity."""
    name = str(name).strip().lower()
    if name not in EMOTIONS:
        return None
    try:
        amount = max(0.0, min(1.0, float(amount)))
    except (TypeError, ValueError):
        return None
    if amount == 0:
        return None
    old = get()[name]
    new = round(1 - (1 - old) * (1 - amount), 3)  # adds up, never passes 1
    with db.conn() as c:
        c.execute("UPDATE emotions SET intensity=? WHERE name=?", (new, name))
        c.execute(
            "INSERT INTO emotion_log(world_day, name, amount, intensity, cause) VALUES (?,?,?,?,?)",
            (db.get_day(), name, amount, new, str(cause)[:300]),
        )
    # Feelings move the mood meter a little
    m = meters.get()
    meters.set_value("mood", m["mood"] + EMOTIONS[name] * amount * MOOD_PER_UNIT)
    return new


def react(feelings, cause=""):
    """Takes what the model reported, in any reasonable shape, and applies it.
    Accepts {"wonder": 0.5}, [{"name": "wonder", "strength": 0.5}], or "wonder"."""
    applied = {}
    if isinstance(feelings, dict) and "name" in feelings:
        feelings = [feelings]
    if isinstance(feelings, dict):
        items = feelings.items()
    elif isinstance(feelings, list):
        items = []
        for f in feelings:
            if isinstance(f, dict):
                items.append((f.get("name") or f.get("emotion"), f.get("strength", f.get("intensity", 0.4))))
            elif isinstance(f, str):
                items.append((f, 0.4))
    elif isinstance(feelings, str):
        items = [(w.strip(" .,"), 0.4) for w in feelings.replace(",", " ").split()]
    else:
        items = []
    for name, amount in items:
        if name and feel(name, amount, cause) is not None:
            applied[str(name).lower()] = amount
    return applied


def decay(hours):
    factor = 0.5 ** (hours / HALF_LIFE_HOURS)
    ensure()
    with db.conn() as c:
        c.execute("UPDATE emotions SET intensity = round(intensity * ?, 3)", (factor,))
        c.execute("UPDATE emotions SET intensity = 0 WHERE intensity < 0.02")


def word(v):
    return "strong" if v >= STRONG else "faint" if v < FAINT else "noticeable"


def describe():
    now = sorted(((v, n) for n, v in get().items() if v >= 0.05), reverse=True)
    if not now:
        return "nothing in particular, a quiet neutral state"
    return ", ".join(f"{n} ({word(v)})" for v, n in now[:4])


def prompt_block():
    return PROMPT.format(now=describe())


def todays_log(day=None):
    ensure()
    day = day or db.get_day()
    with db.conn() as c:
        rows = c.execute(
            "SELECT name, amount, cause FROM emotion_log WHERE world_day=? ORDER BY id", (day,)
        ).fetchall()
    return "\n".join(f"- {r['name']} (+{r['amount']:.1f}) because: {r['cause']}" for r in rows) or "(no strong feelings logged)"


LIST = ", ".join(EMOTIONS)

if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["feel"] and len(args) >= 3:
        print(feel(args[1], args[2], " ".join(args[3:]) or "by hand"))
    elif args[:1] == ["log"]:
        print(todays_log())
    elif args[:1] == ["decay"] and len(args) == 2:
        decay(float(args[1]))
    elif args:
        print(__doc__)
        sys.exit(1)
    print(describe())
