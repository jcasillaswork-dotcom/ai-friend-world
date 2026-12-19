"""Review identity changes the entity proposed while sleeping. Nothing changes without your yes."""
import re
import subprocess
from engine import config, identity

PROPOSALS = config.ENTITY_DIR / "identity_proposals.md"
BLOCK = re.compile(
    r"^## (P-\d+) \| day (\d+) \| PENDING\nSection: ([^\n]+)\nReason: ([^\n]*)\nChange:\n(.*?)\n---\n",
    re.M | re.S,
)


def section_body(text, section):
    m = re.search(rf"^## {re.escape(section)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m


def apply(section, change, mode):
    text = identity.load()
    m = section_body(text, section)
    if not m:
        text = text.rstrip() + f"\n\n## {section}\n{change}\n"
    elif mode == "replace":
        text = text[: m.start(1)] + change.strip() + "\n\n" + text[m.end(1):]
    else:  # add
        body = m.group(1).strip()
        if body.startswith("(") and body.endswith(")") and "\n" not in body:
            body = ""  # replace the "(Starts empty...)" placeholder
        line = change.strip() if change.strip().startswith("-") else f"- {change.strip()}"
        text = text[: m.start(1)] + (body + "\n" if body else "") + line + "\n\n" + text[m.end(1):]
    identity.IDENTITY.write_text(text.rstrip() + "\n")


def main():
    if not PROPOSALS.exists():
        print("No proposals yet.")
        return
    content = PROPOSALS.read_text()
    pending = list(BLOCK.finditer(content))
    if not pending:
        print("No pending proposals.")
        return
    current = identity.load()
    for m in pending:
        pid, day, section, reason, change = m.groups()
        now = section_body(current, section)
        print("=" * 60)
        print(f"{pid} (day {day}), section: {section}\nReason: {reason}\n")
        print(f"NOW:\n{now.group(1).strip() if now else '(section missing)'}\n")
        print(f"PROPOSED:\n{change.strip()}\n")
        choice = input("[r]eplace section / [a]dd as a line / [n]o / [s]kip for now: ").strip().lower()
        if choice in ("r", "a"):
            apply(section, change, "replace" if choice == "r" else "add")
            current = identity.load()
            status = "APPLIED"
            subprocess.run(["git", "-C", str(config.ROOT), "add", str(identity.IDENTITY)])
            subprocess.run(["git", "-C", str(config.ROOT), "commit", "-q", "-m", f"Identity ({section}): {reason}"])
        elif choice == "n":
            status = "REJECTED"
        else:
            continue
        content = content.replace(f"## {pid} | day {day} | PENDING", f"## {pid} | day {day} | {status}", 1)
        PROPOSALS.write_text(content)
        print(f"-> {status}")
    subprocess.run(["git", "-C", str(config.ROOT), "add", str(PROPOSALS)])
    subprocess.run(["git", "-C", str(config.ROOT), "commit", "-q", "-m", "Reviewed identity proposals"])


if __name__ == "__main__":
    main()
