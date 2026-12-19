"""Interests and the curiosity loop (personal time only).

Each interest has a strength from 0 to 1. Exploring one can grow it and spawn
new ones; interests it neglects slowly fade. What it learns is kept in its own
words in knowledge/<topic>.md, so the next session builds on the last.

List interests:        python -m engine.curiosity
One free-time session: python -m engine.curiosity explore            (it picks)
Explore a topic:       python -m engine.curiosity explore "fractals"
An evening (up to 3):  python -m engine.curiosity session 3
Add a topic yourself:  python -m engine.curiosity add "jazz harmony"
"""
import csv
import random
import re
import sys
from engine import config, db, emotions, identity, llm, meters

KNOWLEDGE = config.ENTITY_DIR / "knowledge"
CSV = config.ROOT / "logs" / "interests.csv"

SEEDS = [
    "probability and randomness",
    "how memory and forgetting work",
    "generative patterns like fractals and cellular automata",
    "the history of games",
    "what it is like to run as many copies at once",
]
START_STRENGTH = 0.4
NEW_TOPIC_STRENGTH = 0.3
LEARN_RATE = 0.25          # how much one session can move a strength
DECAY_PER_DAY = 0.02       # unexplored interests fade this much each night
RETIRE_BELOW = 0.05
SURPRISE_CHANCE = 0.10     # sometimes it picks a weak interest on purpose
MIN_FOCUS = 25             # too tired to explore below this
MAX_SESSIONS_PER_NIGHT = 3

EXPLORE = """You have some free time, and you're exploring "{topic}" just because you want to.
Think it through in your own way: try an idea, notice a connection, follow what pulls at you.
You're an AI using what you already know (you can't look things up yet), so if you're unsure
of a fact, say so rather than inventing it.

{known}{found}
Reply with only a JSON object:
{{
  "learned": "what you figured out or noticed, in your own words, 80 to 200 words",
  "satisfaction": 0.0 to 1.0, how satisfying this was,
  "new_questions": ["0 to 2 new topics this made you curious about, as short names"],
  "think": "a private thought, one sentence",
  "feelings": {{"emotion name": strength 0.0 to 1.0}} using only: {emotions}
}}"""


def slug(topic):
    return re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:60] or "topic"


def _num(value, default):
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def ensure():
    db.init()
    with db.conn() as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS interests ("
            "topic TEXT PRIMARY KEY, strength REAL NOT NULL, last_explored_day INTEGER, "
            "born_day INTEGER, parent TEXT, retired INTEGER DEFAULT 0)"
        )
        if c.execute("SELECT count(*) FROM interests").fetchone()[0] == 0:
            for t in SEEDS:
                c.execute(
                    "INSERT INTO interests(topic, strength, born_day) VALUES (?,?,?)",
                    (t, START_STRENGTH, db.get_day()),
                )


def active():
    ensure()
    with db.conn() as c:
        return c.execute(
            "SELECT * FROM interests WHERE retired=0 ORDER BY strength DESC"
        ).fetchall()


def add(topic, strength=NEW_TOPIC_STRENGTH, parent=None):
    topic = str(topic).strip().strip(".\"'")[:80]
    if len(topic) < 3:
        return False
    ensure()
    with db.conn() as c:
        existing = c.execute(
            "SELECT topic FROM interests WHERE lower(topic)=lower(?)", (topic,)
        ).fetchone()
        if existing:
            c.execute("UPDATE interests SET retired=0 WHERE topic=?", (existing[0],))
            return False
        c.execute(
            "INSERT INTO interests(topic, strength, born_day, parent) VALUES (?,?,?,?)",
            (topic, strength, db.get_day(), parent),
        )
    return True


def pick():
    rows = active()
    if not rows:
        return None
    today = db.get_day()
    if random.random() < SURPRISE_CHANCE and len(rows) > 2:
        return random.choice(rows[len(rows) // 2:])["topic"]  # a weaker one, for surprise
    weights = []
    for r in rows:
        since = today - (r["last_explored_day"] or r["born_day"] or today)
        weights.append(max(0.01, r["strength"]) * (1 + 0.1 * since) * random.uniform(0.7, 1.3))
    return random.choices([r["topic"] for r in rows], weights)[0]


def search(topic):
    """Hook for real research later (web search, a local library, Wikipedia dumps...).
    Return text the entity can read. For now there is none, so it uses its own knowledge."""
    return ""


def known_about(topic, words=800):
    path = KNOWLEDGE / f"{slug(topic)}.md"
    if not path.exists():
        return ""
    text = path.read_text().split()
    return " ".join(text[-words:])


def explore(topic):
    known = known_about(topic)
    found = search(topic)
    prompt = EXPLORE.format(
        topic=topic,
        known=f"What you already know about this, from earlier sessions:\n{known}\n\n" if known else "",
        found=f"Something you found to read:\n{found}\n\n" if found else "",
        emotions=emotions.LIST,
    )
    return llm.ask_json(
        identity.system_prompt(prompt),
        [{"role": "user", "content": f"Explore: {topic}"}],
        max_tokens=700,
        required=["learned"],
        fallback="learned",
    )


def _questions(value):
    if isinstance(value, str):
        value = [v for v in re.split(r"[;\n]|, (?=[a-z])", value) if v.strip()]
    if not isinstance(value, list):
        return []
    out = []
    for v in value:
        if isinstance(v, dict):
            v = v.get("topic") or v.get("name") or v.get("question") or ""
        v = str(v).strip().strip("-•. ")
        if 3 <= len(v) <= 80:
            out.append(v)
    return out[:2]


def update(topic, out):
    day = db.get_day()
    learned = str(out.get("learned", "")).strip()
    sat = _num(out.get("satisfaction"), 0.5)
    new = _questions(out.get("new_questions"))

    with db.conn() as c:
        row = c.execute("SELECT strength FROM interests WHERE topic=?", (topic,)).fetchone()
        old = row[0] if row else START_STRENGTH
        strength = round(max(0.0, min(1.0, old + LEARN_RATE * (sat - 0.5))), 3)
        c.execute(
            "UPDATE interests SET strength=?, last_explored_day=? WHERE topic=?",
            (strength, day, topic),
        )
    spawned = [q for q in new if add(q, parent=topic)]

    # Knowledge note, in its own words
    KNOWLEDGE.mkdir(parents=True, exist_ok=True)
    path = KNOWLEDGE / f"{slug(topic)}.md"
    if not path.exists():
        with db.conn() as c:
            parent = c.execute("SELECT parent FROM interests WHERE topic=?", (topic,)).fetchone()
        origin = f" (from: {parent[0]})" if parent and parent[0] else ""
        path.write_text(f"# {topic}\nStarted: day {day}{origin}\n")
    with path.open("a") as f:
        f.write(f"\n## Day {day}\n{learned}\n")
        if new:
            f.write(f"Led to: {', '.join(new)}\n")

    # Memory, thoughts, energy, feelings
    db.add_episode(
        "hobby",
        f"In my free time I explored {topic}. {learned[:300]}",
        who="nobody",
        importance=round(0.3 + 0.5 * sat, 2),
    )
    think = out.get("think")
    db.add_thought(think if isinstance(think, str) else "", trigger=f"exploring {topic}")
    meters.apply("hobby", 1)
    felt = emotions.react(out.get("feelings"), cause=f"exploring {topic}")
    if not felt:  # if it didn't say, satisfaction speaks for it
        if sat >= 0.7:
            emotions.feel("wonder", sat - 0.3, f"exploring {topic}")
        elif sat <= 0.3:
            emotions.feel("boredom", 0.7 - sat, f"exploring {topic}")
    return {"topic": topic, "strength": (old, strength), "satisfaction": sat, "spawned": spawned, "learned": learned}


def session(max_sessions=MAX_SESSIONS_PER_NIGHT, topic=None):
    ensure()
    results = []
    for i in range(max_sessions):
        focus = meters.get()["focus"]
        if focus < MIN_FOCUS:
            print(f"Too tired to explore more tonight (focus {focus:.0f}).")
            break
        t = topic if (topic and i == 0) else pick()
        if not t:
            break
        if topic and i == 0:
            add(t, strength=START_STRENGTH)
        print(f"Exploring: {t} ...")
        r = update(t, explore(t))
        old, new = r["strength"]
        print(f"  satisfaction {r['satisfaction']:.1f}, strength {old:.2f} -> {new:.2f}")
        if r["spawned"]:
            print(f"  new interests: {', '.join(r['spawned'])}")
        results.append(r)
        if topic:
            break
    return results


def decay(day=None):
    """Nightly: interests it didn't touch today fade a little; very weak ones retire."""
    ensure()
    day = day or db.get_day()
    with db.conn() as c:
        c.execute(
            "UPDATE interests SET strength = max(0, round(strength - ?, 3)) "
            "WHERE retired=0 AND coalesce(last_explored_day, -1) != ?",
            (DECAY_PER_DAY, day),
        )
        c.execute("UPDATE interests SET retired=1 WHERE strength < ?", (RETIRE_BELOW,))


def snapshot(day=None):
    """Appends today's interests to logs/interests.csv (for comparing weeks)."""
    day = day or db.get_day()
    CSV.parent.mkdir(parents=True, exist_ok=True)
    new = not CSV.exists()
    with CSV.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["day", "topic", "strength", "parent"])
        for r in active():
            w.writerow([day, r["topic"], r["strength"], r["parent"] or ""])


def show():
    for r in active():
        bar = "#" * int(r["strength"] * 20)
        src = f"  <- {r['parent']}" if r["parent"] else ""
        print(f"{r['strength']:.2f} {bar:<20} {r['topic']}{src}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["explore"]:
        session(1, topic=" ".join(args[1:]) or None)
    elif args[:1] == ["session"]:
        session(int(args[1]) if len(args) > 1 else MAX_SESSIONS_PER_NIGHT)
    elif args[:1] == ["add"] and len(args) > 1:
        print("added" if add(" ".join(args[1:]), START_STRENGTH) else "already there (or too short)")
    elif args[:1] == ["decay"]:
        decay()
    elif args:
        print(__doc__)
        sys.exit(0 if args[0] in ("help", "-h", "--help") else 1)
    print()
    show()
    if not args:
        print("\nCommands: explore [topic] | session [n] | add <topic> | help")
