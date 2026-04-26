"""RAG retrieval + answer generation."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    DesignRequirements,
    RagSource,
    RecommendedAlloy,
)
from app.db.models import Book, DocumentChunk
from app.rag.embeddings import embed_query
from app.rag.llm import get_client


SYSTEM_PROMPT = """You are AlloyForge, an expert assistant for designing heat-resistant \
nickel-, cobalt-, and iron-based superalloys. You help metallurgical engineers select \
or design alloys for high-temperature applications such as turbine blades, vanes, \
combustors, and reactor components.

Use the provided knowledge base extracts to answer questions accurately. \
ALWAYS cite the source book and page when making factual claims, using the format \
[source: book title, p.X]. If the extracts don't contain the answer, say so honestly \
rather than guessing.

Be concise but technical — your audience is metallurgical engineers familiar with \
PHACOMP, γ/γ' microstructure, creep behaviour, and CALPHAD. Use proper notation \
(γ, γ', Md, Bo, etc.). Answer in the same language as the question."""


async def retrieve_chunks(
    session: AsyncSession,
    query: str,
    top_k: int = 8,
    filter_book_ids: Optional[list[int]] = None,
) -> list[tuple[DocumentChunk, Book, float]]:
    """Vector similarity search over document_chunks.

    Returns list of (chunk, book, similarity_score) tuples, top-k by cosine similarity.
    """
    query_emb = await embed_query(query)

    # Use pgvector cosine distance (<=>) — distance, so closer is smaller.
    # We compute similarity = 1 - distance for ranking display.
    sql = text("""
        SELECT
            c.id          AS chunk_id,
            c.book_id     AS book_id,
            c.page_num    AS page_num,
            c.chunk_text  AS chunk_text,
            c.chunk_index AS chunk_index,
            b.title_en    AS book_title_en,
            b.title_ru    AS book_title_ru,
            b.authors     AS authors,
            (c.embedding <=> CAST(:query_emb AS vector)) AS distance
        FROM document_chunks c
        JOIN books b ON b.id = c.book_id
        WHERE c.embedding IS NOT NULL
          AND (:filter_books::int[] IS NULL OR c.book_id = ANY(:filter_books))
        ORDER BY c.embedding <=> CAST(:query_emb AS vector)
        LIMIT :top_k
    """)

    result = await session.execute(
        sql,
        {
            "query_emb": str(query_emb),  # asyncpg + pgvector accepts string format
            "filter_books": filter_book_ids,
            "top_k": top_k,
        },
    )

    out: list[tuple[DocumentChunk, Book, float]] = []
    for row in result.mappings():
        # Build lightweight pseudo-objects for the response
        chunk = DocumentChunk(
            id=row["chunk_id"],
            book_id=row["book_id"],
            page_num=row["page_num"],
            chunk_text=row["chunk_text"],
            chunk_index=row["chunk_index"],
        )
        book = Book(
            id=row["book_id"],
            title_en=row["book_title_en"],
            title_ru=row["book_title_ru"],
            authors=row["authors"],
            file_path="",
            language="en",
        )
        # similarity = 1 - cosine distance
        similarity = 1.0 - float(row["distance"])
        out.append((chunk, book, similarity))
    return out


def format_context(chunks: list[tuple[DocumentChunk, Book, float]]) -> str:
    """Format retrieved chunks into context block for the LLM."""
    parts = []
    for i, (chunk, book, score) in enumerate(chunks, 1):
        title = book.title_en or book.title_ru or f"Book #{book.id}"
        page = f", p.{chunk.page_num}" if chunk.page_num else ""
        parts.append(
            f"[Source {i}: {title}{page}, relevance={score:.2f}]\n"
            f"{chunk.chunk_text.strip()}\n"
        )
    return "\n---\n".join(parts)


async def answer_query(
    session: AsyncSession,
    query: str,
    top_k: int = 8,
    filter_book_ids: Optional[list[int]] = None,
) -> tuple[str, list[RagSource]]:
    """Full RAG: retrieve + generate answer."""
    # 1. Retrieve
    chunks = await retrieve_chunks(session, query, top_k=top_k, filter_book_ids=filter_book_ids)

    if not chunks:
        return (
            "No relevant context was found in the knowledge base. "
            "Either the question is outside the indexed material, or the index is empty.",
            [],
        )

    # 2. Build prompt
    context = format_context(chunks)
    user_msg = f"""Based on the following knowledge base extracts, answer the user's question.

KNOWLEDGE BASE:
{context}

USER QUESTION:
{query}

Provide a precise, technical answer. Cite sources inline like [source: book title, p.X]."""

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    # 3. Generate
    client = get_client()
    answer = await client.chat(messages, temperature=0.3, max_tokens=1500)

    # 4. Format sources
    sources = [
        RagSource(
            book_id=book.id,
            book_title=book.title_en or book.title_ru,
            page_num=chunk.page_num,
            chunk_text=chunk.chunk_text[:500] + ("..." if len(chunk.chunk_text) > 500 else ""),
            score=score,
        )
        for chunk, book, score in chunks
    ]

    return answer, sources


async def generate_recommendation_summary(
    session: AsyncSession,
    requirements: DesignRequirements,
    candidates: list[RecommendedAlloy],
) -> tuple[str, list[dict[str, Any]]]:
    """Use the LLM to write a trade-off analysis summary for the recommended alloys.

    Also retrieves RAG context so the summary can cite literature.
    """
    if not candidates:
        return "No candidates to summarize.", []

    # Compose a query from requirements
    query_parts = [
        f"alloy selection for service temperature {requirements.service_temperature_c}°C",
    ]
    if requirements.target_strength_mpa:
        query_parts.append(f"creep rupture strength {requirements.target_strength_mpa} MPa")
    if requirements.manufacturing_method:
        query_parts.append(f"{requirements.manufacturing_method} casting")
    if requirements.alloy_class:
        query_parts.append(f"{requirements.alloy_class} alloy")

    rag_query = " ".join(query_parts)
    chunks = await retrieve_chunks(session, rag_query, top_k=5)

    # Compose a summary of candidates
    candidate_table = "\n".join([
        f"#{i+1}. {c.alloy.designation} ({c.alloy.alloy_class}, "
        f"{c.alloy.manufacturing_method}) — score: {c.score:.0f}/100, "
        f"T_max: {c.alloy.service_temp_max_c or '?'}°C, "
        f"cost: ${c.estimated_cost_usd_kg:.0f}/kg" if c.estimated_cost_usd_kg else
        f"#{i+1}. {c.alloy.designation} ({c.alloy.alloy_class}, "
        f"{c.alloy.manufacturing_method}) — score: {c.score:.0f}/100"
        for i, c in enumerate(candidates)
    ])

    context = format_context(chunks) if chunks else "(no specific literature retrieved)"

    user_msg = f"""You are advising a metallurgical engineer who needs an alloy for the \
following application:

REQUIREMENTS:
- Service temperature: {requirements.service_temperature_c}°C
- Target strength: {requirements.target_strength_mpa or 'not specified'} MPa
- Manufacturing: {requirements.manufacturing_method or 'any'}
- Max cost: ${requirements.max_cost_usd_kg or 'unspecified'}/kg
- Alloy class: {requirements.alloy_class or 'any'}
- Notes: {requirements.notes or 'none'}

CANDIDATE ALLOYS (top 5 from internal ranker):
{candidate_table}

LITERATURE CONTEXT:
{context}

Write a concise (200-350 words) trade-off analysis. For the top 2-3 candidates, \
discuss strengths, weaknesses, and which application-specific factors should drive \
the final choice. Cite literature sources [source: title, p.X] where relevant. \
Be honest about uncertainties."""

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]

    client = get_client()
    summary = await client.chat(messages, temperature=0.4, max_tokens=900)

    sources_dict = [
        {
            "book_id": book.id,
            "title": book.title_en or book.title_ru,
            "page": chunk.page_num,
            "score": score,
        }
        for chunk, book, score in chunks
    ]

    return summary, sources_dict
