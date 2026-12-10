"""
Multi-provider LLM client for the Ani copilot.

All supported providers expose an OpenAI-compatible /chat/completions endpoint with
tool calling, so one small httpx client covers all of them:

    groq        GROQ_API_KEY                      (GROQ_MODEL, default llama-3.3-70b-versatile)
    gemini      GEMINI_API_KEY or GOOGLE_API_KEY  (GEMINI_MODEL, default gemini-flash-latest)
    openrouter  OPENROUTER_API_KEY                (OPENROUTER_MODEL, default a free Llama model)

Provider order is AI_PROVIDER_ORDER (default "groq,gemini,openrouter"). If a provider fails
(bad key, rate limit, quota, timeout, server error) the next configured one is tried
automatically; a failed provider is skipped for a short cool-down so chat stays fast.
If every provider fails, LLMUnavailable is raised and the caller uses the offline brain.

Keys are read from the environment at call time and are never logged or returned.
"""

import os
import json
import time
import uuid
import logging
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)

_PROVIDER_DEFS: Dict[str, Dict[str, Any]] = {
    "groq": {
        "base_env": "GROQ_BASE_URL",
        "base": "https://api.groq.com/openai/v1",
        "key_envs": ["GROQ_API_KEY"],
        "model_env": "GROQ_MODEL",
        "model": "llama-3.3-70b-versatile",
        "label": "Groq",
    },
    "gemini": {
        "base_env": "GEMINI_BASE_URL",
        "base": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_envs": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "model_env": "GEMINI_MODEL",
        "model": "gemini-flash-latest",
        "label": "Google Gemini",
    },
    "openrouter": {
        "base_env": "OPENROUTER_BASE_URL",
        "base": "https://openrouter.ai/api/v1",
        "key_envs": ["OPENROUTER_API_KEY"],
        "model_env": "OPENROUTER_MODEL",
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "label": "OpenRouter",
    },
}

# provider -> unix time until which it is skipped after a failure
_COOLDOWN_UNTIL: Dict[str, float] = {}
_COOLDOWN_SECONDS = {"invalid API key": 600, "quota exceeded": 300, "rate limited": 45}
_DEFAULT_COOLDOWN = 20


class LLMUnavailable(Exception):
    """No configured provider could answer. `reasons` maps provider -> short reason."""

    def __init__(self, reasons: Dict[str, str]):
        self.reasons = reasons
        super().__init__("; ".join(f"{k}: {v}" for k, v in reasons.items()) or "no provider configured")


def _clean(v: Optional[str]) -> str:
    v = (v or "").strip().strip('"').strip("'")
    # ignore obvious placeholders from .env.example
    if not v or v.lower().startswith(("your_", "your-", "paste", "xxx", "changeme", "<")):
        return ""
    return v


def _api_key(defn: Dict[str, Any]) -> str:
    for env in defn["key_envs"]:
        k = _clean(os.environ.get(env))
        if k:
            return k
    return ""


def configured_providers() -> List[Dict[str, str]]:
    """Providers that have a key, in the preferred order."""
    order = [p.strip().lower() for p in os.environ.get("AI_PROVIDER_ORDER", "groq,gemini,openrouter").split(",") if p.strip()]
    for name in _PROVIDER_DEFS:  # make sure none are silently dropped
        if name not in order:
            order.append(name)
    out = []
    for name in order:
        defn = _PROVIDER_DEFS.get(name)
        if not defn:
            continue
        key = _api_key(defn)
        if not key:
            continue
        out.append({
            "name": name,
            "label": defn["label"],
            "key": key,
            "base": _clean(os.environ.get(defn["base_env"])) or defn["base"],
            "model": _clean(os.environ.get(defn["model_env"])) or defn["model"],
        })
    return out


def has_any_provider() -> bool:
    return bool(configured_providers())


def _classify(status: Optional[int], body: str, exc: Optional[Exception]) -> str:
    text = (body or "").lower()
    if exc is not None:
        return "timeout" if isinstance(exc, httpx.TimeoutException) else "connection error"
    if status in (401, 403):
        return "invalid API key"
    if status == 404:
        return "model not found"
    if status == 429:
        return "quota exceeded" if any(k in text for k in ("quota", "billing", "credit", "per day")) else "rate limited"
    if status and status >= 500:
        return "provider error"
    if status == 400:
        return f"bad request: {body[:120]}"
    return f"http {status}"


def _normalize_message(raw: Dict[str, Any]) -> Dict[str, Any]:
    tool_calls = []
    for tc in raw.get("tool_calls") or []:
        fn = tc.get("function") or {}
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except Exception:
                args = {}
        tool_calls.append({
            "id": tc.get("id") or f"call_{uuid.uuid4().hex[:12]}",
            "name": fn.get("name", ""),
            "arguments": args or {},
        })
    return {"content": raw.get("content") or "", "tool_calls": tool_calls}


def chat(
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]] = None,
    max_tokens: int = 1200,
    temperature: float = 0.4,
    timeout: float = 30.0,
) -> Dict[str, Any]:
    """
    One chat-completion round with automatic provider failover.
    Returns {"content", "tool_calls": [{id,name,arguments}], "usage": {...}, "provider", "model"}.
    Raises LLMUnavailable if nothing answered.
    """
    providers = configured_providers()
    reasons: Dict[str, str] = {}
    if not providers:
        raise LLMUnavailable({"none": "no API key configured (set GROQ_API_KEY or GEMINI_API_KEY in .env)"})

    now = time.time()
    # skip providers in cool-down unless that would leave nothing to try
    active = [p for p in providers if _COOLDOWN_UNTIL.get(p["name"], 0) <= now] or providers

    for p in active:
        payload: Dict[str, Any] = {
            "model": p["model"],
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {"Authorization": f"Bearer {p['key']}", "Content-Type": "application/json"}
        status, body, exc = None, "", None
        try:
            r = httpx.post(f"{p['base'].rstrip('/')}/chat/completions", json=payload, headers=headers, timeout=timeout)
            status, body = r.status_code, r.text
            if r.status_code == 200:
                data = r.json()
                msg = _normalize_message((data.get("choices") or [{}])[0].get("message") or {})
                usage = data.get("usage") or {}
                _COOLDOWN_UNTIL.pop(p["name"], None)
                return {
                    **msg,
                    "usage": {
                        "prompt_tokens": usage.get("prompt_tokens", 0),
                        "completion_tokens": usage.get("completion_tokens", 0),
                        "total_tokens": usage.get("total_tokens", 0),
                    },
                    "provider": p["name"],
                    "model": p["model"],
                }
        except Exception as e:  # network / JSON problems
            exc = e
        reason = _classify(status, body, exc)
        reasons[p["name"]] = reason
        _COOLDOWN_UNTIL[p["name"]] = time.time() + _COOLDOWN_SECONDS.get(reason, _DEFAULT_COOLDOWN)
        logger.warning("[LLM] provider %s failed (%s); trying next", p["name"], reason)

    raise LLMUnavailable(reasons)


def provider_status(ping: bool = True) -> Dict[str, Any]:
    """Health summary for /api/ai/health. Never includes keys."""
    provs = configured_providers()
    if not provs:
        return {"configured": [], "working": None, "details": {}}
    details: Dict[str, str] = {}
    working = None
    for p in provs:
        if not ping:
            details[p["name"]] = "configured"
            continue
        try:
            r = httpx.post(
                f"{p['base'].rstrip('/')}/chat/completions",
                json={"model": p["model"], "messages": [{"role": "user", "content": "Ping"}], "max_tokens": 5},
                headers={"Authorization": f"Bearer {p['key']}"},
                timeout=15,
            )
            if r.status_code == 200:
                details[p["name"]] = "ok"
                working = working or p
            else:
                details[p["name"]] = _classify(r.status_code, r.text, None)
        except Exception as e:
            details[p["name"]] = _classify(None, "", e)
    return {
        "configured": [{"name": p["name"], "label": p["label"], "model": p["model"]} for p in provs],
        "working": {"name": working["name"], "label": working["label"], "model": working["model"]} if working else None,
        "details": details,
    }
