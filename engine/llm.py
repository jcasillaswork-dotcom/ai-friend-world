"""The only place that talks to the model. Swap PROVIDER in .env to change minds."""
import datetime
import http.client
import json
import socket
import time
import urllib.error
import urllib.request
from engine import config, db

RETRY_WAITS = [5, 15, 30, 60, 120, 300]   # seconds between attempts (about 9 minutes in total)
NETWORK_ERRORS = (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, socket.timeout)


class ModelUnavailable(RuntimeError):
    """The model didn't answer after all retries."""


def ollama_alive():
    try:
        with urllib.request.urlopen(f"{config.OLLAMA_URL}/api/tags", timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def _ollama(system, messages, model, max_tokens, want_json, temperature=None):
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}] + messages,
        "stream": False,
        "options": {"num_ctx": config.CONTEXT_TOKENS, "num_predict": max_tokens},
    }
    if temperature is not None:
        body["options"]["temperature"] = temperature
    if want_json:
        body["format"] = "json"  # Ollama guarantees valid JSON
    data = json.dumps(body).encode()
    last = None
    for attempt, wait in enumerate([0] + RETRY_WAITS):
        if wait:
            print(f"   [model] Ollama didn't answer ({last}). Waiting {wait}s, then retry {attempt}/{len(RETRY_WAITS)}...")
            time.sleep(wait)
            if not ollama_alive():
                last = "Ollama is not running or still restarting"
                continue
        req = urllib.request.Request(
            f"{config.OLLAMA_URL}/api/chat", data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                return json.loads(resp.read())["message"]["content"]
        except urllib.error.HTTPError as e:
            if e.code < 500:
                raise  # e.g. model not found: retrying won't help
            last = f"HTTP {e.code}"
        except NETWORK_ERRORS as e:
            last = type(e).__name__
    raise ModelUnavailable(
        f"Ollama didn't answer after {len(RETRY_WAITS)} retries ({last}). "
        "Check it with: systemctl status ollama"
    )


def _anthropic(system, messages, model, max_tokens, want_json, temperature=None):
    import anthropic  # only needed if you switch PROVIDER to anthropic later

    extra = {} if temperature is None else {"temperature": min(temperature, 1.0)}
    reply = anthropic.Anthropic().messages.create(
        model=model, max_tokens=max_tokens, system=system, messages=messages, **extra
    )
    return "".join(b.text for b in reply.content if b.type == "text")


PROVIDERS = {"ollama": _ollama, "anthropic": _anthropic}


def ask(system, messages, model=None, max_tokens=1000, want_json=False, temperature=None):
    db.init()
    n = db.count_and_log_call(datetime.date.today().isoformat())
    if n > config.DAILY_CALL_CAP:
        raise RuntimeError(
            f"Daily call cap of {config.DAILY_CALL_CAP} reached. "
            "Raise DAILY_CALL_CAP in .env only if you mean to."
        )
    fn = PROVIDERS[config.PROVIDER]
    return fn(system, messages, model or config.MODEL_MAIN, max_tokens, want_json, temperature)


# Small local models often rename keys. These are the names we'll accept instead.
ALIASES = {
    "say": ["response", "reply", "message", "text", "answer", "content", "speech", "output", "said", "dialogue"],
    "think": ["thought", "thoughts", "inner", "inner_thought", "private_thought", "thinking"],
    "feelings": ["feeling", "emotions", "emotion", "feels"],
    "journal": ["entry", "journal_entry", "diary", "reflection", "text", "content"],
    "reflection": ["journal", "text", "content", "summary", "patterns"],
    "dream": ["story", "dream_text", "content", "text", "narrative"],
    "title": ["name", "dream_title"],
    "feeling": ["feelings", "emotion", "mood"],
    "gist": ["summary", "text", "content", "memory"],
    "remember": ["memory", "memories", "recall", "remembered", "yesterday"],
    "intention": ["goal", "plan", "intent", "today"],
    "name": ["chosen_name", "my_name"],
    "why": ["reason", "because"],
}


def _parse(text):
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        out = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return out if isinstance(out, dict) else None


def _normalize(out, wanted):
    """Lower-case keys, unwrap {"response": {...}}, and map alias names to the ones we want."""
    out = {str(k).strip().lower().replace(" ", "_"): v for k, v in out.items()}
    if len(out) == 1:
        (only,) = out.values()
        if isinstance(only, dict) and not any(k in out for k in wanted):
            out = {str(k).strip().lower().replace(" ", "_"): v for k, v in only.items()}
    for key in list(wanted) + ["think", "feelings", "importance"]:
        if out.get(key) in (None, ""):
            for alias in ALIASES.get(key, []):
                if out.get(alias) not in (None, ""):
                    out[key] = out[alias]
                    break
    return out


def _longest_text(out, raw):
    texts = [v for v in out.values() if isinstance(v, str)] if out else []
    if texts:
        return max(texts, key=len)
    raw = raw.strip()
    return "" if raw.startswith("{") else raw


def ask_json(system, messages, required=(), fallback=None, **kwargs):
    """Asks for a JSON object and always returns a dict.

    required: keys we need. If the model leaves them out, we look for alias names,
              then ask once more, more strictly.
    fallback: one required key (e.g. "say") that gets the model's best text if it's still missing.
    Other missing required keys come back as "".
    """
    required = list(required)
    out, best, raw = None, None, ""
    for attempt in range(2):
        raw = ask(system, messages, want_json=True, **kwargs)
        out = _parse(raw)
        if out is not None:
            out = best = _normalize(out, required)
            for k in required:  # a dict where we wanted text: take its best text
                if isinstance(out.get(k), dict):
                    out[k] = _longest_text(out[k], "")
            missing = [k for k in required if out.get(k) in (None, "")]
            if not missing:
                return out
        else:
            missing = required or ["(valid JSON)"]
        if attempt == 0:
            keys = ", ".join(f'"{k}"' for k in required) or "the keys you were asked for"
            messages = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"That reply was missing {', '.join(missing)}. "
                                            f"Answer again with only a JSON object that has exactly these keys: {keys}."},
            ]
    out = out or best or {}
    if fallback and out.get(fallback) in (None, ""):
        out[fallback] = _longest_text(out, raw)
    for k in required:
        if out.get(k) is None:
            out[k] = ""
    return out
