"""Paths and settings in one place. Everything is relative to the world/ folder."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

ENTITY_ID = os.getenv("ENTITY_ID", "e1")
ENTITY_DIR = ROOT / "entities" / ENTITY_ID
DB_PATH = ENTITY_DIR / "state.db"
JOBS_DIR = ROOT / "jobs"
PROMPTS_DIR = ROOT / "engine" / "prompts"

# Which "mind" to use. ollama = free, runs inside the VM. anthropic = paid API (later, optional).
PROVIDER = os.getenv("PROVIDER", "ollama")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL_MAIN = os.getenv("MODEL_MAIN", "llama3.2:3b")
MODEL_FAST = os.getenv("MODEL_FAST", "llama3.2:3b")
CONTEXT_TOKENS = int(os.getenv("CONTEXT_TOKENS", "8192"))
DAILY_CALL_CAP = int(os.getenv("DAILY_CALL_CAP", "500"))
