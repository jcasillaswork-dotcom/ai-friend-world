"""Phase 0 test: one model call, nothing else."""
import time
from engine import config, llm

start = time.time()
text = llm.ask("You are a friendly test.", [{"role": "user", "content": "Say hello in one short sentence."}], max_tokens=60)
print(text.strip())
print(f"({config.PROVIDER} / {config.MODEL_MAIN}, {time.time() - start:.1f} s)")
