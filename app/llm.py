"""LLM provider abstraction, selected by LLM_PROVIDER in .env.

Providers: mock (default, no network), anthropic (official SDK), openai, groq
(OpenAI-compatible chat API), gemini, ollama (local). Every caller treats a
None return as "no LLM available" and falls back to deterministic code, so the
app is fully usable in mock mode.

The LLM is only ever used for *extraction / rephrasing of text the user gave*;
prompts tell it never to add facts.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from . import config

log = logging.getLogger("jobpilot.llm")

DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-4o-mini",
    "groq": "llama-3.1-8b-instant",
    "gemini": "gemini-1.5-flash",
    "ollama": "llama3.1",
}
# Anthropic models that accept the server-side refusal fallback parameter
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}

GUARD = (
    "You are a careful extraction assistant inside a job-search app. "
    "Use ONLY information present in the user's text. Never invent names, dates, "
    "numbers, companies, skills or experience. If something is not stated, use an empty string."
)


def provider() -> str:
    s = config.settings
    p = s.llm_provider
    # anthropic may run without a key in .env: the SDK also picks up an `ant auth login` profile
    keys = {"openai": s.openai_key, "groq": s.groq_key, "gemini": s.gemini_key}
    if p in keys and not keys[p]:
        return "mock"  # configured but no key -> mock
    if p not in DEFAULT_MODELS:
        return "mock"
    return p


def model() -> str:
    return config.settings.llm_model or DEFAULT_MODELS.get(provider(), "")


def status() -> dict[str, str]:
    return {"provider": provider(), "model": model() if provider() != "mock" else "rule-based"}


def complete(prompt: str, system: str = GUARD, max_tokens: int = 2000) -> str | None:
    p = provider()
    if p == "mock":
        return None
    try:
        if p == "anthropic":
            return _anthropic(prompt, system, max_tokens)
        if p in ("openai", "groq"):
            return _openai_compat(p, prompt, system, max_tokens)
        if p == "gemini":
            return _gemini(prompt, system, max_tokens)
        if p == "ollama":
            return _ollama(prompt, system)
    except Exception as e:  # network errors, bad keys, rate limits...
        log.warning("LLM call failed (%s): %s", p, e)
    return None


def extract_json(prompt: str, system: str = GUARD) -> dict[str, Any] | None:
    out = complete(prompt + "\n\nReply with a single JSON object and nothing else.", system)
    if not out:
        return None
    m = re.search(r"\{.*\}", out, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


# --- providers -------------------------------------------------------------

def _anthropic(prompt: str, system: str, max_tokens: int) -> str | None:
    import anthropic

    key = config.settings.anthropic_key
    client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()  # zero-arg: env var or `ant auth login`
    m = model()
    kwargs: dict[str, Any] = dict(
        model=m,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "low"},  # short extraction tasks
    )
    if m in _FALLBACK_MODELS:
        resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
    else:
        resp = client.messages.create(**kwargs)
    if resp.stop_reason == "refusal":
        return None
    return "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")


def _openai_compat(p: str, prompt: str, system: str, max_tokens: int) -> str | None:
    s = config.settings
    base = "https://api.openai.com/v1" if p == "openai" else "https://api.groq.com/openai/v1"
    key = s.openai_key if p == "openai" else s.groq_key
    r = httpx.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": model(),
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _gemini(prompt: str, system: str, max_tokens: int) -> str | None:
    r = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model()}:generateContent",
        headers={"x-goog-api-key": config.settings.gemini_key},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens},
        },
        timeout=60,
    )
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def _ollama(prompt: str, system: str) -> str | None:
    r = httpx.post(
        f"{config.settings.ollama_url.rstrip('/')}/api/chat",
        json={"model": model(), "stream": False,
              "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]},
        timeout=120,
    )
    r.raise_for_status()
    return r.json()["message"]["content"]
