"""Every LLM call goes through here: raw httpx, multi-provider, circuit breaker. Never logs keys or prompts."""
from __future__ import annotations

import asyncio
import logging
import os
import time

import httpx

log = logging.getLogger("nightwatch.llm")
logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx logs full URLs at INFO

# provider -> (key env, OpenAI-compatible base URL or None for native API)
PROVIDERS = {
    "anthropic": ("ANTHROPIC_API_KEY", None),
    "openai": ("OPENAI_API_KEY", "https://api.openai.com/v1"),
    "gemini": ("GEMINI_API_KEY", None),
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1"),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
    "deepseek": ("DEEPSEEK_API_KEY", "https://api.deepseek.com/v1"),
    "nvidia": ("NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1"),
    "xpl": ("XPL_API_KEY", "https://api.experientiallabs.ai/v1"),
}
FREE_ONLY = {"xpl"}  # ":free" suffix: the gateway refuses (403/429) rather than ever charging
ANTHROPIC_URL = "https://api.anthropic.com/v1"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
JSON_MODE = {"openai", "groq", "deepseek"}  # response_format json_object is supported
MAX_TOKENS = 1500
FAILS_TO_OPEN, OPEN_S = 3, 60.0

_client: httpx.AsyncClient | None = None
_sem: asyncio.Semaphore | None = None
_fails: dict[tuple, int] = {}
_open_until: dict[tuple, float] = {}


def _key(p):
    return os.getenv(PROVIDERS[p][0], "").strip()


def models(p) -> list[str]:
    raw = os.getenv(f"{p.upper()}_MODELS", "")
    if not raw and p == "anthropic":
        raw = os.getenv("LLM_MODEL", "")  # back-compat with the old single-model env var
    return [m.strip() for m in raw.split(",") if m.strip()]


def enabled() -> list[str]:
    return [p for p in PROVIDERS if _key(p) and models(p)]


def available(p, m) -> bool:
    return _open_until.get((p, m), 0) <= time.monotonic()


def voters(n: int) -> list[tuple[str, str]]:
    """Round-robin over providers (first model of each first), skipping open breakers."""
    per = [[(p, m) for m in models(p) if available(p, m)] for p in enabled()]
    if not any(per):  # every breaker open: try them anyway (half-open) rather than fail every compile
        per = [[(p, m) for m in models(p)] for p in enabled()]
    flat = []
    for r in range(max((len(x) for x in per), default=0)):
        flat += [x[r] for x in per if r < len(x)]
    return [flat[i % len(flat)] for i in range(n)] if flat else []


def _http():
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=float(os.getenv("LLM_TIMEOUT_S", "6")))
    return _client


def _semaphore():
    global _sem
    if _sem is None:
        _sem = asyncio.Semaphore(int(os.getenv("LLM_MAX_CONCURRENCY", "16")))
    return _sem


async def _call(p, model, system, user) -> str:
    key = _key(p)
    if p == "anthropic":
        r = await _http().post(f"{ANTHROPIC_URL}/messages", headers={
            "x-api-key": key, "anthropic-version": "2023-06-01"}, json={
            "model": model, "max_tokens": MAX_TOKENS, "temperature": 0,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
    if p == "gemini":
        r = await _http().post(f"{GEMINI_URL}/models/{model}:generateContent",
                               headers={"x-goog-api-key": key}, json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": MAX_TOKENS,
                                 "responseMimeType": "application/json"}})
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        return "".join(x.get("text", "") for x in parts)
    if p in FREE_ONLY and not model.endswith(":free"):
        model += ":free"
    body = {"model": model, "temperature": 0, "max_tokens": MAX_TOKENS,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if p in JSON_MODE:
        body["response_format"] = {"type": "json_object"}
    r = await _http().post(f"{PROVIDERS[p][1]}/chat/completions", json=body,
                           headers={"Authorization": f"Bearer {key}"})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"] or ""


async def complete(provider: str, model: str, system: str, user: str) -> str:
    t0 = time.monotonic()
    k = (provider, model)
    try:
        async with _semaphore():
            # total-time cap, so a hung call raises TimeoutError and counts against the breaker
            out = await asyncio.wait_for(_call(provider, model, system, user),
                                         float(os.getenv("LLM_TIMEOUT_S", "6")))
    except asyncio.CancelledError:
        raise
    except Exception as e:
        _fails[k] = _fails.get(k, 0) + 1
        if _fails[k] >= FAILS_TO_OPEN:
            _open_until[k] = time.monotonic() + OPEN_S
            _fails[k] = 0
        status = getattr(getattr(e, "response", None), "status_code", type(e).__name__)
        log.warning("llm %s %s %.0fms error %s", provider, model, (time.monotonic() - t0) * 1000, status)
        raise
    _fails[k] = 0
    log.info("llm %s %s %.0fms ok", provider, model, (time.monotonic() - t0) * 1000)
    return out


async def list_models(p: str) -> list[dict]:
    """Raw model list for a provider (used by tools/check_models.py)."""
    key = _key(p)
    if p == "anthropic":
        r = await _http().get(f"{ANTHROPIC_URL}/models?limit=1000",
                              headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
        r.raise_for_status()
        return r.json().get("data", [])
    if p == "gemini":
        r = await _http().get(f"{GEMINI_URL}/models?pageSize=1000", headers={"x-goog-api-key": key})
        r.raise_for_status()
        return r.json().get("models", [])
    r = await _http().get(f"{PROVIDERS[p][1]}/models", headers={"Authorization": f"Bearer {key}"})
    r.raise_for_status()
    return r.json().get("data", [])
