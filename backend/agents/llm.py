"""LLM client. Provider: Typhoon (OpenAI-compatible chat completions), ADR-014.

The key is read from the ``TYPHOON_API_KEY`` environment variable only; it is
never logged, stored in the database or returned by the API. Other
OpenAI-compatible servers work too by changing ``TYPHOON_BASE_URL`` and
``TYPHOON_MODEL``.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

DEFAULT_BASE_URL = "https://api.opentyphoon.ai/v1"
DEFAULT_MODEL = "typhoon-v2.5-30b-a3b-instruct"


class LLMError(Exception):
    """The LLM could not be reached or answered with something unusable."""


class LLMClient(Protocol):
    def chat(self, messages: list[dict[str, str]], *, temperature: float = 0.0) -> str:
        """Send chat messages; return the assistant's text."""
        ...


@dataclass(frozen=True)
class LLMSettings:
    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    timeout_s: float = 60.0
    max_tokens: int = 2048

    @classmethod
    def from_env(cls) -> LLMSettings | None:
        """None when ``TYPHOON_API_KEY`` is not set (the agent is then disabled)."""
        key = os.environ.get("TYPHOON_API_KEY", "").strip()
        if not key:
            return None
        return cls(
            api_key=key,
            base_url=os.environ.get("TYPHOON_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            model=os.environ.get("TYPHOON_MODEL", DEFAULT_MODEL),
            timeout_s=float(os.environ.get("TYPHOON_TIMEOUT_S", "60")),
            max_tokens=int(os.environ.get("TYPHOON_MAX_TOKENS", "2048")),
        )

    @classmethod
    def for_key(cls, api_key: str, model: str | None = None) -> LLMSettings:
        """Settings for a key entered in the web app; endpoint stays server config."""
        return cls(
            api_key=api_key,
            base_url=os.environ.get("TYPHOON_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            model=model or os.environ.get("TYPHOON_MODEL", DEFAULT_MODEL),
            timeout_s=float(os.environ.get("TYPHOON_TIMEOUT_S", "60")),
            max_tokens=int(os.environ.get("TYPHOON_MAX_TOKENS", "2048")),
        )

    def __repr__(self) -> str:  # never print the key
        return f"LLMSettings(base_url={self.base_url!r}, model={self.model!r})"


class TyphoonClient:
    """Minimal OpenAI-compatible ``/chat/completions`` client over httpx."""

    def __init__(self, settings: LLMSettings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self._http = httpx.Client(
            base_url=settings.base_url,
            timeout=settings.timeout_s,
            headers={"Authorization": f"Bearer {settings.api_key}"},
            transport=transport,
        )

    def chat(self, messages: list[dict[str, str]], *, temperature: float = 0.0) -> str:
        body = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": self.settings.max_tokens,
        }
        try:
            response = self._http.post("/chat/completions", json=body)
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {type(exc).__name__}") from exc
        if response.status_code != 200:
            # The body may echo the request; keep only the status in the message.
            raise LLMError(f"LLM answered HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("LLM answer has no message content") from exc
        return strip_thinking(content or "")


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def strip_thinking(text: str) -> str:
    """Drop ``<think>...</think>`` blocks that reasoning models may emit."""
    return _THINK.sub("", text).strip()


def parse_json_object(text: str) -> dict[str, Any]:
    """Read the first JSON object in an LLM answer (fenced or bare)."""
    text = strip_thinking(text)
    fenced = _FENCE.search(text)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("LLM answer is not JSON")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError("LLM answer is not valid JSON") from exc
    if not isinstance(value, dict):
        raise LLMError("LLM answer is not a JSON object")
    return value
