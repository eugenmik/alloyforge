"""DeepSeek LLM client (OpenAI-compatible API)."""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Optional

import httpx

from app.core.config import settings


logger = logging.getLogger("alloyforge.llm")


def _resolve_api_key() -> str:
    """Resolve DeepSeek API key from settings OR direct environment.

    Tries multiple sources because pydantic-settings file path resolution
    can be fragile inside containers. Always reads fresh — no caching.
    """
    # 1. Try pydantic settings (reads .env + environment via SettingsConfigDict)
    if settings.deepseek_api_key:
        return settings.deepseek_api_key
    # 2. Fallback: direct os.environ
    direct = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if direct:
        return direct
    # 3. Last resort: empty
    return ""


def _resolve_base_url() -> str:
    return (
        settings.deepseek_base_url
        or os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
    ).rstrip("/")


def _resolve_model() -> str:
    return settings.deepseek_model or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")


class DeepSeekClient:
    """Stateless wrapper — re-reads credentials at every call.

    Avoids the bug where a singleton instance caches an empty key from app
    startup and never updates even after .env changes.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ):
        # Allow explicit override but don't cache — credentials are
        # re-resolved at each chat() call.
        self._override_key = api_key
        self._override_base = base_url
        self._override_model = model

    @property
    def api_key(self) -> str:
        return self._override_key or _resolve_api_key()

    @property
    def base_url(self) -> str:
        return (self._override_base or _resolve_base_url()).rstrip("/")

    @property
    def model(self) -> str:
        return self._override_model or _resolve_model()

    async def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 1500,
        timeout: float = 60.0,
    ) -> str:
        """Send a chat completion request and return the assistant's text."""
        api_key = self.api_key
        if not api_key:
            logger.warning(
                "LLM call skipped: DEEPSEEK_API_KEY not found in settings or env"
            )
            return (
                "(LLM unavailable: DEEPSEEK_API_KEY is not configured. "
                "If you set it in .env, run `docker compose down && docker compose up -d` "
                "from the docker/ folder to reload environment variables.)"
            )

        base_url = self.base_url
        model = self.model

        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                r = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                        "stream": False,
                    },
                )
                r.raise_for_status()
                data = r.json()
                return data["choices"][0]["message"]["content"]
            except httpx.HTTPStatusError as e:
                logger.error(
                    "LLM HTTP %s: %s",
                    e.response.status_code,
                    e.response.text[:200],
                )
                return (
                    f"(LLM error: HTTP {e.response.status_code}. "
                    f"Details: {e.response.text[:200]})"
                )
            except (httpx.TimeoutException, asyncio.TimeoutError):
                logger.error("LLM timeout")
                return "(LLM timeout: request took too long)"
            except Exception as e:
                logger.exception("LLM call failed")
                return f"(LLM error: {type(e).__name__}: {e})"


def get_client() -> DeepSeekClient:
    """Return a fresh client. The client itself reads credentials at call time."""
    return DeepSeekClient()
