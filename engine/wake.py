"""Morning wake-up: reads identity plus yesterday's memories and sets an intention."""
from engine import db, identity, llm

RULES = """You are waking up for a new day. Below is what you remember from yesterday.

Reply with only a JSON object, no other text:
{
  "remember": "in your own words, what you remember about yesterday and how you feel about it",
  "intention": "one thing you want from today",
  "think": "a private thought, one sentence"
}"""


def main():
    db.init()
    today = db.get_day()
    episodes = db.episodes_for_day(today - 1)
    thoughts = db.thoughts_for_day(today - 1)
    dreams = [e for e in episodes if e["kind"] == "dream"]
    episodes = [e for e in episodes if e["kind"] != "dream"]
    memory = "\n".join(f"- [{e['kind']}] {e['content']}" for e in episodes) or "(nothing)"
    dreamt = (
        "\n\nLast night you dreamed. Like any dream, you only half remember it:\n"
        + "\n".join(f"- {d['content']}" for d in dreams)
        if dreams else ""
    )
    inner = "\n".join(f"- {t['content']}" for t in thoughts) or "(none)"
    system = identity.system_prompt(
        f"Yesterday (world day {today - 1}):\n{memory}\n\nYour private thoughts yesterday:\n{inner}{dreamt}\n\n{RULES}"
    )
    out = llm.ask_json(
        system,
        [{"role": "user", "content": "Good morning. What do you remember?"}],
        required=["remember"],
        fallback="remember",
    )
    print(f"Day {today}. {identity.name()} wakes up.\n")
    print(f"Remembers: {out['remember']}\n\nIntention: {out.get('intention') or '(none)'}")
    if out.get("think"):
        print(f"(thinks: {out['think']})")
    db.add_episode("wake", f"I woke up. I remembered: {out['remember']} Intention: {out.get('intention') or 'none'}", importance=0.6)
    db.add_thought(out.get("think"), trigger="wake")


if __name__ == "__main__":
    main()
