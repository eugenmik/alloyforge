"""DeepSeek LLM client (OpenAI-compatible API)."""

from __future__ import annotations

import asyncio
from typing import Optional

import httpx

from app.core.config import settings


class DeepSeekClient:
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
    ):
        self.api_key = api_key or settings.deepseek_api_key
        self.base_url = (base_url or settings.deepseek_base_url).rstrip("/")
        self.model = model or settings.deepseek_model

    async def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 1500,
        timeout: float = 60.0,
    ) -> str:
        """Send a chat completion request and return the assistant's text."""
        if not self.api_key:
            return "(LLM disabled: DEEPSEEK_API_KEY not configured)"

        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                r = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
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
                return f"(LLM error: HTTP {e.response.status_code} — {e.response.text[:200]})"
            except (httpx.TimeoutException, asyncio.TimeoutError):
                return "(LLM timeout: request took too long)"
            except Exception as e:
                return f"(LLM error: {type(e).__name__}: {e})"


_client: Optional[DeepSeekClient] = None


def get_client() -> DeepSeekClient:
    global _client
    if _client is None:
        _client = DeepSeekClient()
    return _client
