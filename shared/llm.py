"""Thin LLM client backed by OpenRouter (OpenAI-compatible API)."""
from __future__ import annotations

import json
from typing import Any

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from .config import settings


def _client() -> OpenAI:
    return OpenAI(
        api_key=settings.OPENROUTER_API_KEY,
        base_url="https://openrouter.ai/api/v1",
        default_headers={
            "HTTP-Referer": "https://github.com/imadbziz/auto-pfe",
            "X-Title": "auto-pfe",
        },
    )


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=20))
def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    quality: bool = False,
    temperature: float = 0.2,
    max_tokens: int = 4096,
    json_mode: bool = False,
) -> str:
    """Single-shot chat completion. Returns the assistant message content."""
    chosen = model or (settings.LLM_MODEL_QUALITY if quality else settings.LLM_MODEL_FAST)
    kwargs: dict[str, Any] = {
        "model": chosen,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    resp = _client().chat.completions.create(**kwargs)
    return resp.choices[0].message.content or ""


def chat_json(
    messages: list[dict[str, str]],
    *,
    quality: bool = False,
    temperature: float = 0.1,
    max_tokens: int = 4096,
) -> dict[str, Any]:
    """Chat call expecting a JSON object response. Strips ```json fences if present."""
    raw = chat(
        messages,
        quality=quality,
        temperature=temperature,
        max_tokens=max_tokens,
        json_mode=True,
    )
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    return json.loads(raw)
