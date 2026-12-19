"""Talk to the entity in the terminal. Every turn is logged as memory."""
from engine import db, emotions, identity, knowledge, llm, meters

RULES = """Right now you are off the clock, in your personal time, talking with the person who built you.

Reply with only a JSON object, no other text:
{
  "say": "what you say out loud",
  "think": "a private thought, one sentence, or an empty string",
  "importance": 0.0 to 1.0, how much this exchange matters to you,
  "feelings": {"emotion name": strength 0.0 to 1.0} for 0 to 2 emotions this stirred in you,
              using only: EMOTIONS. Use {} if nothing stirred.
}""".replace("EMOTIONS", emotions.LIST)


def _num(value, default):
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def today_so_far():
    rows = db.episodes_for_day(db.get_day())
    return "\n".join(f"- [{r['kind']}] {r['content']}" for r in rows[-30:]) or "(nothing yet)"


def main():
    db.init()
    me = identity.name()
    print(f"Talking to {me} (world day {db.get_day()}). Type /quit to stop.\n")
    history = []
    while True:
        user = input("You: ").strip()
        if user in ("/quit", "/exit"):
            break
        if not user:
            continue
        history.append({"role": "user", "content": user})
        recalled = knowledge.recall_block(user)
        system = identity.system_prompt(
            f"What has happened today:\n{today_so_far()}\n\n{recalled}\n\n{RULES}"
        )
        out = llm.ask_json(system, history[-20:], required=["say"], fallback="say")
        say = str(out["say"]).strip() or "..."
        history.append({"role": "assistant", "content": say})
        print(f"{me}: {say}")
        think = out.get("think") if isinstance(out.get("think"), str) else ""
        if think:
            print(f"   (thinks: {think})")
        db.add_episode(
            "chat",
            f"You said: {user} | I said: {say}",
            who="you",
            importance=_num(out.get("importance"), 0.5),
        )
        db.add_thought(think, trigger="conversation")
        meters.apply("chat_close_friend", 0.1)  # each exchange is a few minutes of chatting
        emotions.decay(0.1)
        felt = emotions.react(out.get("feelings"), cause=f"talking with you: {user[:80]}")
        if felt:
            print(f"   (feels: {', '.join(f'{k} {float(v):.1f}' for k, v in felt.items())})")


if __name__ == "__main__":
    main()
