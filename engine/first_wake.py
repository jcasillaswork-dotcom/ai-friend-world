"""Run once. The entity wakes for the first time and names itself."""
import subprocess
from engine import config, db, identity, llm


def main():
    db.init()
    if identity.is_named():
        print(f"Already named: {identity.name()}. Nothing to do.")
        return
    prompt = (config.PROMPTS_DIR / "first_wake.md").read_text()
    out = llm.ask_json(
        prompt,
        [{"role": "user", "content": f"Your starting identity file:\n\n{identity.load()}"}],
    )
    identity.set_name(out["name"])
    db.add_episode(
        "naming",
        f"I woke for the first time and chose the name {out['name']}. {out['why']}",
        who="nobody",
        importance=1.0,
    )
    db.add_episode("chat", f"I said to my builder: {out['say']}", who="you", importance=0.9)
    db.add_thought(out.get("think"), trigger="first wake")
    subprocess.run(["git", "-C", str(config.ROOT), "add", str(identity.IDENTITY)])
    subprocess.run(["git", "-C", str(config.ROOT), "commit", "-m", f"{out['name']} names itself"])
    print(f"\nName: {out['name']}\nWhy: {out['why']}\n\nSays: {out['say']}\n(thinks: {out.get('think')})")


if __name__ == "__main__":
    main()
