"""The only place that talks to the model. Swap PROVIDER in .env to change minds."""
import datetime
import json
import urllib.request
from engine import config, db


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
    req = urllib.request.Request(
        f"{config.OLLAMA_URL}/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read())["message"]["content"]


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


def ask_json(system, messages, **kwargs):
    """Asks for a JSON object and parses it, even if the model adds text around it."""
    text = ask(system, messages, want_json=True, **kwargs)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"Model did not return JSON:\n{text}")
    return json.loads(text[start : end + 1])
