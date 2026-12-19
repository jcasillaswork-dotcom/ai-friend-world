"""Nightly sleep: reflect on the day, keep what mattered, let old details fade,
and propose (never apply) identity changes.

Run by hand:      python -m engine.sleep
Then next day:    python -m engine.sleep --next-day
Dreams:           on when DREAMS=on in .env, or force with --dream / --no-dream
"""
import argparse
import os
import re
import subprocess
from engine import config, curiosity, db, dream, emotions, identity, knowledge, llm, meters

JOURNAL = config.ENTITY_DIR / "journal"
PROPOSALS = config.ENTITY_DIR / "identity_proposals.md"
SECTIONS = ["Voice", "Values", "Current interests", "Relationships", "Open questions"]
FADE_AFTER_DAYS = 7
FADE_BELOW = 0.4

REFLECT = """It is the end of world day {day}. Below is everything that happened today and everything you privately thought.

Reflect on the day in your own voice. Reply with only a JSON object:
{{
  "journal": "a journal entry for yourself, 100 to 250 words, first person. Include how the day felt, and be honest if you're unsure what your feelings are",
  "mattered": [the id numbers of the 1 to 5 moments that mattered most],
  "identity_proposals": [
    {{"section": "one of: {sections}",
      "change": "the full new text you want for that section",
      "reason": "why, in one sentence"}}
  ]
}}
Only propose identity changes if something really shifted today. An empty list [] is normal."""

GIST = """These are small, unimportant memories from world day {day}, which you are now forgetting.
Write what is worth keeping as a single short paragraph in first person, 1 to 3 sentences.
Reply with only a JSON object: {{"gist": "..."}}"""

WEEKLY = """Here are your journal entries from the past week. Read them as yourself.
What patterns do you notice? What do you care about more, or less, than before?
Reply with only a JSON object: {"reflection": "100 to 250 words, first person"}"""


def _ids(values, allowed):
    out = []
    for v in values if isinstance(values, list) else []:
        try:
            v = int(v)
        except (TypeError, ValueError):
            continue
        if v in allowed:
            out.append(v)
    return out


def reflect(day):
    done = JOURNAL / f"day-{day:04d}.md"
    if done.exists() and len(done.read_text().split()) > 10:
        print(f"Journal for day {day} already written; not reflecting twice.")
        return None
    episodes = db.episodes_for_day(day)
    thoughts = db.thoughts_for_day(day)
    if not episodes:
        print(f"Nothing happened on day {day}. Sleeping without a journal entry.")
        return None
    happened = "\n".join(f"[{e['id']}] ({e['kind']}) {e['content']}" for e in episodes)
    inner = "\n".join(f"- {t['content']}" for t in thoughts) or "(none)"
    system = identity.system_prompt(REFLECT.format(day=day, sections=", ".join(SECTIONS)))
    user = (
        f"What happened today:\n{happened}\n\nYour private thoughts today:\n{inner}"
        f"\n\nWhat you felt today, and why:\n{emotions.todays_log(day)}"
    )
    out = llm.ask_json(
        system, [{"role": "user", "content": user}], max_tokens=1200,
        required=["journal"], fallback="journal",
    )

    # 1. Journal
    JOURNAL.mkdir(parents=True, exist_ok=True)
    text = f"# Day {day}\n\n{str(out.get('journal', '')).strip()}\n"
    path = JOURNAL / f"day-{day:04d}.md"
    path.write_text(text)
    print(f"Journal written: {path.relative_to(config.ROOT)}")

    # 2. What mattered
    mattered = _ids(out.get("mattered"), {e["id"] for e in episodes})
    if mattered:
        with db.conn() as c:
            c.executemany(
                "UPDATE episodes SET importance = max(importance, 0.9) WHERE id=?",
                [(i,) for i in mattered],
            )
    print(f"Marked as important: {mattered or 'nothing'}")

    # 3. Identity proposals (saved for you to review, never applied here)
    proposals = out.get("identity_proposals") or []
    saved = save_proposals(day, proposals if isinstance(proposals, list) else [])
    print(f"Identity proposals: {saved}")
    return out


def save_proposals(day, proposals):
    existing = PROPOSALS.read_text() if PROPOSALS.exists() else "# Identity proposals\n\nReview with: python -m engine.review_identity\n"
    n = len(re.findall(r"^## P-\d+", existing, re.M))
    saved = 0
    for p in proposals:
        if not isinstance(p, dict):
            continue
        section = str(p.get("section", "")).strip()
        change = str(p.get("change", "")).strip()
        if section not in SECTIONS or not change:
            continue
        if f"Section: {section}\n" in existing and f"Change:\n{change}\n---" in existing:
            continue  # already proposed before
        n += 1
        saved += 1
        existing += (
            f"\n## P-{n:04d} | day {day} | PENDING\n"
            f"Section: {section}\n"
            f"Reason: {str(p.get('reason', '')).strip()}\n"
            f"Change:\n{change}\n"
            f"---\n"
        )
    PROPOSALS.write_text(existing)
    return saved


def fade(day):
    """Old, unimportant details become one short gist per day. Meaning stays."""
    cutoff = day - FADE_AFTER_DAYS
    with db.conn() as c:
        days = [r[0] for r in c.execute(
            "SELECT DISTINCT world_day FROM episodes "
            "WHERE world_day <= ? AND importance < ? AND kind != 'faded' ORDER BY world_day",
            (cutoff, FADE_BELOW),
        )]
    for d in days:
        with db.conn() as c:
            rows = c.execute(
                "SELECT id, kind, content FROM episodes "
                "WHERE world_day=? AND importance < ? AND kind != 'faded'",
                (d, FADE_BELOW),
            ).fetchall()
        memories = "\n".join(f"- ({r['kind']}) {r['content']}" for r in rows)
        out = llm.ask_json(
            identity.system_prompt(GIST.format(day=d)),
            [{"role": "user", "content": memories}],
            max_tokens=300,
            required=["gist"],
            fallback="gist",
        )
        gist = str(out.get("gist", "")).strip()
        if not gist:
            continue
        with db.conn() as c:
            c.execute(
                "INSERT INTO episodes(world_day, kind, who, content, importance) VALUES (?,?,?,?,?)",
                (d, "faded", None, gist, 0.5),
            )
            c.executemany("DELETE FROM episodes WHERE id=?", [(r["id"],) for r in rows])
        print(f"Day {d}: {len(rows)} small memories faded into one gist.")


def weekly(day):
    if day % 7 != 0:
        return
    entries = []
    for d in range(day - 6, day + 1):
        p = JOURNAL / f"day-{d:04d}.md"
        if p.exists():
            entries.append(p.read_text())
    if not entries:
        return
    out = llm.ask_json(
        identity.system_prompt(WEEKLY),
        [{"role": "user", "content": "\n\n".join(entries)}],
        max_tokens=800,
        required=["reflection"],
        fallback="reflection",
    )
    path = JOURNAL / f"week-{day // 7:03d}.md"
    path.write_text(f"# Week {day // 7} (days {day - 6} to {day})\n\n{str(out.get('reflection', '')).strip()}\n")
    print(f"Weekly reflection written: {path.relative_to(config.ROOT)}")


def commit(day):
    git = ["git", "-C", str(config.ROOT)]
    paths = [str(p) for p in (JOURNAL, PROPOSALS, curiosity.KNOWLEDGE) if p.exists()]
    subprocess.run(git + ["add", *paths], capture_output=True)
    subprocess.run(git + ["commit", "-q", "-m", f"Day {day} sleep"], capture_output=True)


_model_down = False


def _stage(day, name, fn, *args, essential=False, uses_model=True):
    """Runs one step of the night once. If it already finished for this day (because
    sleep is being re-run after a crash), it's skipped. If an optional step fails,
    sleep goes on without it. If the model is down during an essential step, sleep
    stops so the clock can try again later; steps already done won't repeat."""
    global _model_down
    key = f"slept:{day}:{name}"
    with db.conn() as c:
        if c.execute("SELECT 1 FROM world WHERE key=?", (key,)).fetchone():
            print(f"({name}: already done for day {day})")
            return
    if uses_model and _model_down and not essential:
        print(f"!! {name} skipped tonight: the model isn't answering")
    else:
        try:
            fn(*args)
        except llm.ModelUnavailable as e:
            if essential:
                raise
            _model_down = True
            print(f"!! {name} skipped tonight: {e}")
        except Exception as e:  # noqa: BLE001 - a bad night shouldn't stop the world
            print(f"!! {name} skipped tonight: {type(e).__name__}: {e}")
            db.add_episode("sleep", f"Something in my {name} didn't work tonight.", importance=0.2)
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO world(key, value) VALUES (?, '1')", (key,))


def _rest(day):
    db.add_episode("sleep", f"I went to sleep at the end of day {day}.", importance=0.2)
    print(f"Before sleep: {meters.describe()}")
    meters.sleep()
    emotions.decay(8)  # a night's sleep: strong feelings soften, faint ones fade
    curiosity.decay(day)     # interests it ignored today fade a little
    curiosity.snapshot(day)  # logs/interests.csv, for comparing weeks
    print(f"After sleep: {meters.describe()}")


def main(next_day=False, dreams=None):
    db.init()
    day = db.get_day()
    if dreams is None:
        dreams = os.getenv("DREAMS", "on").lower() in ("on", "1", "yes", "true")
    print(f"{identity.name()} is going to sleep. World day {day}.\n")
    global _model_down
    _model_down = False
    _stage(day, "reflection", reflect, day, essential=True)
    if dreams:
        _stage(day, "dream", dream.dream, day)
    _stage(day, "fading", fade, day)
    _stage(day, "weekly reflection", weekly, day)
    _stage(day, "note shortening", knowledge.compress)
    _stage(day, "rest", _rest, day, uses_model=False)
    _stage(day, "commit", commit, day, uses_model=False)
    if next_day:
        db.set_day(day + 1)
        with db.conn() as c:  # a new day starts at 06:00; old night markers can go
            c.execute("INSERT OR REPLACE INTO world(key, value) VALUES ('minute', '360')")
            c.execute("DELETE FROM world WHERE key LIKE 'slept:%' AND key NOT LIKE ?", (f"slept:{day}:%",))
        print(f"\nIt is now world day {day + 1}.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--next-day", action="store_true", help="move to the next world day after sleeping")
    ap.add_argument("--dream", dest="dreams", action="store_true", default=None, help="dream tonight")
    ap.add_argument("--no-dream", dest="dreams", action="store_false", help="no dream tonight")
    args = ap.parse_args()
    main(args.next_day, args.dreams)
