"""Embeddings — lazy-loaded singleton to avoid heavy startup."""

from __future__ import annotations

import asyncio
from typing import Optional

from app.core.config import settings


_model = None
_lock = asyncio.Lock()


def _ensure_model_sync():
    """Load BAAI/bge-m3 embedding model (~2GB on first download)."""
    global _model
    if _model is not None:
        return _model

    # Heavy import only when needed
    from sentence_transformers import SentenceTransformer

    print(f"[embeddings] Loading {settings.embedding_model} on {settings.embedding_device}...")
    _model = SentenceTransformer(
        settings.embedding_model,
        device=settings.embedding_device,
    )
    print("[embeddings] Loaded")
    return _model


async def embed_texts(texts: list[str], batch_size: int = 16) -> list[list[float]]:
    """Async wrapper that runs blocking encoder in a thread."""
    if not texts:
        return []

    async with _lock:
        model = _ensure_model_sync()

    loop = asyncio.get_running_loop()

    def _do_embed():
        # bge-m3 has built-in normalization
        embs = model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return embs.tolist()

    return await loop.run_in_executor(None, _do_embed)


async def embed_query(query: str) -> list[float]:
    """Embed a single query — returns 1024-dim vector."""
    embs = await embed_texts([query])
    return embs[0]
