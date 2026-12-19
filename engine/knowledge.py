"""Knowledge notes: what it has learned, in its own words, one file per topic
(entities/e1/knowledge/<topic>.md). curiosity.py writes them while exploring.
This module lets it *use* them: recall the relevant ones while talking, and
keep long notes short by rewriting them during sleep (git keeps the old text).

List notes:      python -m engine.knowledge
Read one:        python -m engine.knowledge show "probability"
What it'd recall for a sentence:
                 python -m engine.knowledge recall "do you think dice are fair?"
Shorten now:     python -m engine.knowledge compress
"""
import re
import sys
from engine import config, db, identity, llm

KNOWLEDGE = config.ENTITY_DIR / "knowledge"
MAX_WORDS = 1500        # a note longer than this gets rewritten shorter during sleep
RECALL_NOTES = 2        # at most this many notes come to mind per message
RECALL_WORDS = 250      # and this much of each
MIN_SCORE = 2

STOP = set("""about above after again against also because been before being below between both could
does doing down during each from further have having here hers herself himself into itself just more
most myself once only other ought ourselves over same should some such than that their theirs them
themselves then there these they this those through under until very what when where which while whom
with would your yours yourself yourselves will shall like really think know just want feel""".split())

COMPRESS = """This is your own knowledge note about "{topic}". It has grown long.
Rewrite it as a tighter note in your own voice: keep what you actually understood, the
questions still open, and anything that surprised you. Drop repetition. 300 to 600 words.
Reply with only a JSON object: {{"note": "the rewritten note"}}"""


def words(text):
    return {w for w in re.findall(r"[a-z][a-z'-]{3,}", text.lower()) if w not in STOP}


def notes():
    if not KNOWLEDGE.exists():
        return []
    out = []
    for path in sorted(KNOWLEDGE.glob("*.md")):
        text = path.read_text()
        first = text.splitlines()[0] if text else ""
        topic = first[2:].strip() if first.startswith("# ") else path.stem.replace("-", " ")
        out.append((topic, path, text))
    return out


def relevant(message, k=RECALL_NOTES):
    said = words(message)
    if not said:
        return []
    scored = []
    for topic, path, text in notes():
        score = 3 * len(said & words(topic)) + len(said & words(text))
        if score >= MIN_SCORE:
            scored.append((score, topic, text))
    scored.sort(reverse=True)
    return scored[:k]


def recall_block(message):
    hits = relevant(message)
    if not hits:
        return ""
    parts = []
    for _, topic, text in hits:
        tail = " ".join(text.split()[-RECALL_WORDS:])
        parts.append(f'From your notes on "{topic}":\n{tail}')
    return (
        "Things you've learned on your own that might be relevant (use them only if they fit, "
        "in your own words; don't recite them):\n\n" + "\n\n".join(parts)
    )


def compress(max_words=MAX_WORDS):
    """Rewrites any note longer than max_words. Returns the topics it shortened."""
    done = []
    for topic, path, text in notes():
        if len(text.split()) <= max_words:
            continue
        out = llm.ask_json(
            identity.system_prompt(COMPRESS.format(topic=topic)),
            [{"role": "user", "content": text}],
            max_tokens=1000,
            required=["note"],
            fallback="note",
        )
        note = str(out.get("note", "")).strip()
        if len(note.split()) < 50:
            continue  # the model gave too little; keep the original
        lines = text.splitlines()
        started = next((l for l in lines if l.startswith("Started:")), "")
        days = re.findall(r"^## Day \d+", text, re.M)
        last = text[text.rfind(days[-1]):].strip() if days else ""
        path.write_text(
            f"# {topic}\n{started}\n\n## Summary (rewritten on day {db.get_day()})\n{note}\n\n{last}\n"
        )
        done.append(topic)
        print(f"Shortened note: {topic} ({len(text.split())} -> {len(path.read_text().split())} words)")
    return done


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        for topic, path, text in notes():
            print(f"{len(text.split()):5} words  {topic}")
        if not notes():
            print("No notes yet. Run: python -m engine.curiosity explore")
    elif args[0] == "show" and len(args) > 1:
        hits = relevant(" ".join(args[1:]), k=1) or [(0, t, x) for t, p, x in notes() if " ".join(args[1:]).lower() in t.lower()][:1]
        print(hits[0][2] if hits else "No matching note.")
    elif args[0] == "recall" and len(args) > 1:
        print(recall_block(" ".join(args[1:])) or "(nothing comes to mind)")
    elif args[0] == "compress":
        db.init()
        print(compress() or "No notes are long enough to shorten.")
    else:
        print(__doc__)
