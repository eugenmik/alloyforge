"""HTTP helper for UI pages — attaches auth token to backend requests.

Usage in UI pages:
    from ui_pages._http import authed_client

    async with authed_client(timeout=30) as client:
        r = await client.get(f"{backend_url}/api/alloys")
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import httpx
from nicegui import app


def _auth_headers() -> dict:
    """Return headers with Authorization Bearer if token in storage."""
    token = app.storage.user.get("auth_token") if app.storage.user else None
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


@asynccontextmanager
async def authed_client(timeout: float = 30):
    """Async context manager yielding an httpx client with auth headers set."""
    headers = _auth_headers()
    async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
        yield client
