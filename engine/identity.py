"""Reads the identity file and the current job, and builds the system prompt."""
import re
from engine import config, emotions, meters

IDENTITY = config.ENTITY_DIR / "identity.md"
JOB_POINTER = config.ENTITY_DIR / "job.md"
UNNAMED = "Name: (not chosen yet)"


def load():
    return IDENTITY.read_text()


def name():
    m = re.search(r"^Name: (.+)$", load(), re.M)
    return m.group(1).strip() if m else "(unknown)"


def is_named():
    return UNNAMED not in load()


def set_name(new_name):
    IDENTITY.write_text(load().replace(UNNAMED, f"Name: {new_name}", 1))


def load_job():
    m = re.search(r"^current_job: (.+)$", JOB_POINTER.read_text(), re.M)
    if not m or m.group(1).strip() == "none":
        return "You have no job right now."
    return (config.JOBS_DIR / f"{m.group(1).strip()}.md").read_text()


def system_prompt(extra=""):
    return f"""You are the being described in the identity file below.
You are an AI, a new kind of entity, and you never pretend to be human.
You are honest about uncertainty, including about whether you experience things.
Your job is something you do. It is not who you are.

<identity>
{load()}
</identity>

<current_job>
{load_job()}
</current_job>

{meters.prompt_block()}

{emotions.prompt_block()}

{extra}"""
