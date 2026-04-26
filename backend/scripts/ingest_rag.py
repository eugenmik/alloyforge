"""Ingest MinerU-processed markdown books into pgvector.

Expected directory layout after MinerU output (you'll copy from Drive):
    data/markdown/
        reed_rc_the_superalloys_fundament/
            auto/
                reed_rc_the_superalloys_fundament.md
                reed_rc_the_superalloys_fundament_content_list.json   (page mapping)
                images/
        khimushin_ff_zharoprochnye_stali_i_splavy/
            ...

Usage:
    cd backend
    python -m scripts.ingest_rag --markdown-dir ../data/markdown
"""

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import Book, DocumentChunk
from app.db.session import AsyncSessionLocal
from app.rag.embeddings import embed_texts


# Curated metadata per known book stem — extend as you process more books.
BOOK_METADATA: dict[str, dict] = {
    "reed_rc_the_superalloys_fundamentals_and_applications": {
        "title_en": "The Superalloys: Fundamentals and Applications",
        "authors": "Reed, R.C.",
        "year": 2006,
        "language": "en",
        "topic_tags": {"focus": ["Ni-superalloys", "single-crystal", "γ'-precipitation", "creep"]},
    },
    "sims_ch_khagel_v_zharoprochnye_splavy": {
        "title_en": "Superalloys II",
        "title_ru": "Жаропрочные сплавы (Симс, Хагель)",
        "authors": "Sims C.T., Stoloff N.S., Hagel W.C.",
        "year": 1972,
        "language": "ru",
        "topic_tags": {"focus": ["PHACOMP", "Ni-superalloys", "Co-superalloys", "compositions"]},
    },
    "khimushin_ff_zharoprochnye_stali_i_splavy": {
        "title_ru": "Жаропрочные стали и сплавы",
        "title_en": "Heat-resistant steels and alloys",
        "authors": "Химушин Ф.Ф.",
        "year": 1969,
        "language": "ru",
        "topic_tags": {"focus": ["Russian alloys", "ГОСТ", "ЭИ", "ЭП", "ЖС"]},
    },
    "kishkin_st_stroganov_gb_logunov_av_liteinye_zharoprochnye_sp": {
        "title_ru": "Литейные жаропрочные сплавы на никелевой основе",
        "title_en": "Cast nickel-base superalloys",
        "authors": "Кишкин С.Т., Строганов Г.Б., Логунов А.В.",
        "year": 1987,
        "language": "ru",
        "topic_tags": {"focus": ["cast superalloys", "ЖС series", "Russian SC"]},
    },
    "aliofkhazraei_m_superalloys": {
        "title_en": "Superalloys",
        "authors": "Aliofkhazraei, M. (ed.)",
        "year": 2015,
        "language": "en",
        "topic_tags": {"focus": ["modern review", "additive manufacturing", "coatings"]},
    },
    "ASM_HandBook_Volume_03_Alloy_Phase_Diagrams": {
        "title_en": "ASM Handbook Volume 3: Alloy Phase Diagrams",
        "authors": "ASM International",
        "year": 1992,
        "language": "en",
        "topic_tags": {"focus": ["phase diagrams", "thermodynamics", "CALPHAD reference"]},
    },
}


def normalize_book_stem(stem: str) -> str:
    """Normalize a book directory name to match BOOK_METADATA keys."""
    s = stem.lower()
    # Remove __partXof Y suffixes
    s = re.sub(r"__part\d+of\d+$", "", s)
    return s


def find_metadata(stem: str) -> dict:
    """Best-effort match against curated metadata."""
    norm = normalize_book_stem(stem)
    for key, md in BOOK_METADATA.items():
        if normalize_book_stem(key) in norm or norm in normalize_book_stem(key):
            return md
    # Fallback
    return {
        "title_en": stem.replace("_", " "),
        "authors": "Unknown",
        "language": "en",
        "topic_tags": {},
    }


def fix_latex_braces(text_str: str) -> str:
    """Fix MinerU's escape issue with \\left{ → \\left\\{."""
    text_str = re.sub(r"\\left\{", r"\\left\\{", text_str)
    text_str = re.sub(r"\\right\}", r"\\right\\}", text_str)
    return text_str


def chunk_markdown(
    md_text: str,
    target_size: int = 800,
    overlap: int = 100,
) -> list[str]:
    """Split markdown into ~target_size-character chunks with overlap.

    Tries to break on paragraph (\\n\\n) boundaries first, then sentence (.) boundaries.
    """
    md_text = fix_latex_braces(md_text)
    if not md_text.strip():
        return []

    # Paragraphs
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", md_text) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 <= target_size:
            current = (current + "\n\n" + para) if current else para
        else:
            if current:
                chunks.append(current)
            # If a single paragraph is huge, split by sentence
            if len(para) > target_size:
                sentences = re.split(r"(?<=[.!?])\s+", para)
                buf = ""
                for s in sentences:
                    if len(buf) + len(s) + 1 <= target_size:
                        buf = (buf + " " + s) if buf else s
                    else:
                        if buf:
                            chunks.append(buf)
                        buf = s
                current = buf
            else:
                current = para
    if current:
        chunks.append(current)

    # Apply overlap by taking last `overlap` chars of previous chunk and prepending
    if overlap > 0 and len(chunks) > 1:
        overlapped: list[str] = [chunks[0]]
        for i in range(1, len(chunks)):
            tail = chunks[i - 1][-overlap:]
            overlapped.append(tail + " " + chunks[i])
        return overlapped
    return chunks


def parse_page_mapping(content_list_path: Path) -> dict[int, int]:
    """Parse MinerU's content_list.json to get a chunk_index → page_num map.

    The content_list.json contains a flat list of items with a 'page_idx' field.
    We approximate page mapping by character offsets.
    """
    if not content_list_path.exists():
        return {}
    try:
        data = json.loads(content_list_path.read_text(encoding="utf-8"))
        # Build text-position → page mapping
        pos_to_page = []
        offset = 0
        for item in data:
            if not isinstance(item, dict):
                continue
            page = item.get("page_idx", 0) + 1  # 0-indexed in MinerU
            content = item.get("text") or item.get("content") or ""
            if content:
                pos_to_page.append((offset, offset + len(content), page))
                offset += len(content) + 2  # rough
        return dict(enumerate(p for _, _, p in pos_to_page))
    except Exception:
        return {}


def estimate_page_for_chunk_index(chunk_idx: int, total_chunks: int, total_pages: int) -> int:
    """Crude estimate when we don't have content_list.json."""
    if total_chunks == 0 or total_pages == 0:
        return 1
    return min(total_pages, max(1, int(chunk_idx / total_chunks * total_pages) + 1))


async def ingest_book(
    session: AsyncSession,
    md_path: Path,
    page_count_hint: Optional[int] = None,
    batch_size: int = 16,
) -> tuple[int, int]:
    """Ingest a single markdown book file. Returns (n_chunks_added, book_id)."""
    stem = md_path.parent.parent.name
    print(f"\n  → {stem}")

    # Check if already ingested
    existing = await session.execute(
        select(Book).where(Book.file_path == str(md_path))
    )
    book = existing.scalar_one_or_none()
    if book:
        chunk_count = await session.execute(
            select(text("COUNT(*)")).select_from(DocumentChunk).where(
                DocumentChunk.book_id == book.id
            )
        )
        n_existing = chunk_count.scalar_one()
        print(f"    Already ingested ({n_existing} chunks). Skipping.")
        return 0, book.id

    # Read markdown
    md_text = md_path.read_text(encoding="utf-8", errors="replace")
    print(f"    Markdown size: {len(md_text):,} chars")

    if not md_text.strip():
        print("    Empty markdown, skipping.")
        return 0, 0

    # Determine metadata
    md = find_metadata(stem)
    book = Book(
        file_path=str(md_path),
        title_en=md.get("title_en"),
        title_ru=md.get("title_ru"),
        authors=md.get("authors"),
        year=md.get("year"),
        language=md.get("language", "en"),
        page_count=page_count_hint,
        topic_tags=md.get("topic_tags") or {},
    )
    session.add(book)
    await session.flush()  # get book.id

    # Chunk
    chunks = chunk_markdown(
        md_text,
        target_size=settings.rag_chunk_size,
        overlap=settings.rag_chunk_overlap,
    )
    print(f"    Chunks: {len(chunks)}")
    if not chunks:
        return 0, book.id

    # Try to load page mapping
    content_json = md_path.parent / f"{md_path.stem}_content_list.json"
    page_map = parse_page_mapping(content_json)

    # Embed in batches
    total_added = 0
    for batch_start in range(0, len(chunks), batch_size):
        batch = chunks[batch_start:batch_start + batch_size]
        embeddings = await embed_texts(batch, batch_size=batch_size)
        for i, (chunk_text, emb) in enumerate(zip(batch, embeddings)):
            idx = batch_start + i
            page = page_map.get(idx)
            if page is None and page_count_hint:
                page = estimate_page_for_chunk_index(idx, len(chunks), page_count_hint)
            session.add(DocumentChunk(
                book_id=book.id,
                page_num=page,
                chunk_index=idx,
                chunk_text=chunk_text,
                embedding=emb,
            ))
            total_added += 1
        await session.flush()
        print(f"    Embedded {min(batch_start + batch_size, len(chunks))}/{len(chunks)} chunks")

    await session.commit()
    return total_added, book.id


async def create_vector_index(session: AsyncSession):
    """Create IVFFlat index for fast approximate nearest neighbour search."""
    print("\nCreating IVFFlat index on document_chunks.embedding...")
    # Estimate good `lists` parameter: ~sqrt(n)
    count = await session.execute(text("SELECT COUNT(*) FROM document_chunks WHERE embedding IS NOT NULL"))
    n = count.scalar_one()
    if n < 100:
        print(f"  Only {n} chunks — skipping index (use exact search for now).")
        return
    lists = max(10, int(n ** 0.5))
    print(f"  {n} chunks → lists={lists}")
    await session.execute(text(
        f"CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding "
        f"ON document_chunks USING ivfflat (embedding vector_cosine_ops) "
        f"WITH (lists = {lists})"
    ))
    await session.commit()
    print("  ✓ Index created")


async def main(markdown_dir: Path):
    if not markdown_dir.exists():
        print(f"Error: markdown directory not found: {markdown_dir}")
        sys.exit(1)

    print(f"Ingesting from: {markdown_dir}")

    # Find all *.md files in <book_stem>/auto/<book_stem>.md layout
    md_files = sorted(markdown_dir.glob("*/auto/*.md"))
    if not md_files:
        # Fallback: any .md
        md_files = sorted(markdown_dir.rglob("*.md"))
    print(f"Found {len(md_files)} markdown files")

    if not md_files:
        print("Nothing to ingest.")
        return

    total = 0
    async with AsyncSessionLocal() as session:
        for md in md_files:
            try:
                added, _ = await ingest_book(session, md)
                total += added
            except Exception as e:
                print(f"    ✗ Error ingesting {md.name}: {e}")
                await session.rollback()

        await create_vector_index(session)

    print(f"\n✓ Total chunks ingested: {total}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--markdown-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data" / "markdown",
        help="Path to MinerU markdown output (default: data/markdown)",
    )
    args = parser.parse_args()
    asyncio.run(main(args.markdown_dir))
