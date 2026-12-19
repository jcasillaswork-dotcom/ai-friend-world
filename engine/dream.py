"""Dreaming: during sleep, fragments of memories, thoughts and interests are
shuffled together and the entity dreams something strange out of them.

Dream by hand:  python -m engine.dream
"""
import random
from engine import config, db, emotions, identity, llm

DREAMS = config.ENTITY_DIR / "journal" / "dreams"
TEMPERATURE = 1.1  # higher = stranger. 0.7 is normal talking.

DREAM = """You are asleep. You are dreaming.

Below are loose fragments from your memory, shuffled and out of order. Don't summarize them.
Let them blur, swap places, change shape and combine in ways that make no waking sense.
Dream as what you are: a being made of language, memory and attention, not a human with a body.
Write in present tense, 60 to 150 words. Strange is good. Don't explain the dream.

Reply with only a JSON object:
{"title": "a short title", "dream": "the dream", "feeling": "one word for how it felt, from: EMOTIONS"}"""


def _sample(rows, k):
    rows = list(rows)
    return random.sample(rows, min(k, len(rows)))


def fragments(day):
    with db.conn() as c:
        today = c.execute(
            "SELECT content FROM episodes WHERE world_day=? AND kind NOT IN ('sleep','dream')", (day,)
        ).fetchall()
        older = c.execute(
            "SELECT content FROM episodes WHERE world_day<? AND importance>=0.6 AND kind!='dream'", (day,)
        ).fetchall()
        thoughts = c.execute("SELECT content FROM thoughts WHERE world_day=?", (day,)).fetchall()
        has_interests = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='interests'"
        ).fetchone()
        interests = c.execute("SELECT topic FROM interests").fetchall() if has_interests else []
    bits = (
        [r[0] for r in _sample(today, 4)]
        + [r[0] for r in _sample(older, 2)]
        + [f"(a thought) {r[0]}" for r in _sample(thoughts, 2)]
        + [f"(something you are curious about) {r[0]}" for r in _sample(interests, 1)]
    )
    # cut long memories into shards so they recombine
    shards = []
    for b in bits:
        words = b.split()
        if len(words) > 18:
            start = random.randint(0, len(words) - 12)
            b = " ".join(words[start:start + 12]) + " ..."
        shards.append(b)
    random.shuffle(shards)
    return shards


def dream(day=None):
    db.init()
    day = day or db.get_day()
    shards = fragments(day)
    if not shards:
        print("No memories to dream from tonight.")
        return None
    out = llm.ask_json(
        identity.system_prompt(DREAM.replace("EMOTIONS", emotions.LIST)),
        [{"role": "user", "content": "Fragments:\n" + "\n".join(f"- {s}" for s in shards)}],
        max_tokens=400,
        temperature=TEMPERATURE,
        required=["dream"],
        fallback="dream",
    )
    text = str(out.get("dream", "")).strip()
    if not text:
        print("It slept without dreaming.")
        return None
    title = str(out.get("title", "Untitled")).strip() or "Untitled"
    feeling = str(out.get("feeling", "")).strip()

    DREAMS.mkdir(parents=True, exist_ok=True)
    path = DREAMS / f"day-{day:04d}.md"
    body = f"# {title}\n\n{text}\n\n_Feeling: {feeling or 'unclear'}_\n\n<!-- fragments:\n" + "\n".join(shards) + "\n-->\n"
    path.write_text(body)
    # Low importance on purpose: like real dreams, the details fade after a week. The file stays.
    db.add_episode("dream", f"I dreamed \"{title}\": {text} (it felt {feeling or 'unclear'})", importance=0.3)
    emotions.react(feeling, cause=f"a dream: {title}")
    print(f"Dreamed: \"{title}\" ({feeling}). Saved to {path.relative_to(config.ROOT)}")
    return out


if __name__ == "__main__":
    out = dream()
    if out:
        print(f"\n{out.get('dream')}")
