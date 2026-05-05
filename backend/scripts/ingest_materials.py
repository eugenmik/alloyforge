"""Ingest a text-format materials database (e.g. parsed from marka-met.ru).

Format expected:

    Steel and Alloy -> <category>
    Characteristics for grade <Eng Name> (<Russian Name>)
    ...
    Chemical composition in % for grade ...
    ...
    ---END_OF_MATERIAL---

This script:
  Stage A: parses each material into a clean text chunk, embeds it, and
           inserts into pgvector for RAG search by grade name.
  Stage B: extracts key fields (designation, classification, composition)
           and uses an LLM filter to detect heat-resistant alloys, which
           are inserted into the structured `alloys` table with
           `is_imported=true, is_heat_resistant=true`.

Usage:
    cd backend
    python -m scripts.ingest_materials --file ../data/markdown/materials.txt --skip-llm
    python -m scripts.ingest_materials --file ../data/markdown/materials.txt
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

from app.api.schemas import MaterialImportStatus
from app.core.config import settings
from app.db.models import Alloy, Book, DocumentChunk
from app.db.session import AsyncSessionLocal
from app.phacomp import Composition, calculate_phacomp, default_elements
from app.rag.embeddings import embed_texts
from app.rag.llm import get_client


# ─── Parser ──────────────────────────────────────────────────────────────

# Regex to extract designation: "Characteristics for grade NK0.2 ( НК0.2 )"
# We want the LAST pair of parentheses (the alternative designation in the
# other script/language) — earlier parens may appear inside the main name
# like "CuAg0.10(OF) ( CW019A )".
DESIGNATION_RE = re.compile(
    r"Characteristics\s+for\s+grade\s+(.+?)\s*\(\s*([^()]+?)\s*\)\s*(?:\n|$)",
    re.IGNORECASE,
)

# Classification: "Classification : Nickel alloys"
CLASSIFICATION_RE = re.compile(r"Classification\s*:\s*(.+?)(?:\n|$)", re.IGNORECASE)

# Category (the "Steel and Alloy -> X" header)
CATEGORY_RE = re.compile(r"Steel\s+and\s+Alloy\s*->\s*(.+?)(?:\n|Characteristics)", re.IGNORECASE)


# Element parser: extracts single-element columns from chemistry tables
# Looks for patterns like "max 0.1", "0.5 - 0.8", etc. paired with element symbols.
# We simplify: just look for known element symbols followed by numbers.
ELEMENT_NUMBERS_RE = re.compile(
    r"\b([A-Z][a-z]?)\s+(?:max\s+)?([\d.]+)(?:\s*-\s*([\d.]+))?",
)

# Maximum operating temperature (sometimes listed as "Working temperature: ... °C"
# or "Применяется при температурах до...")
TEMP_HINT_RE = re.compile(
    r"(?:working|operating|applied|service)\s+temperature[^\d]+(\d{3,4})",
    re.IGNORECASE,
)

# Heat-resistant keywords for fast filter (saves LLM calls on 99% of materials)
HEAT_RESISTANT_KEYWORDS = [
    # English
    "heat-resistant", "heat resistant", "high temperature",
    "high-temperature", "creep-resistant", "creep resistant",
    "superalloy", "super alloy", "refractory", "turbine",
    "thermal", "oxidation-resistant",
    # Russian (transliterated and original)
    "жаропрочн", "жаростойк", "теплостойк",
    "zharoprochn", "zharostoiк", "teplostoik",
]

# Keywords that indicate the material is NOT heat-resistant (for fast rejection)
NON_HEAT_RESISTANT_HARD_REJECT = [
    "tool steel", "spring steel", "bearing steel",
    "structural steel", "carbon steel", "construction steel",
    "low-alloy", "weldable structural",
]


def parse_materials_file(file_path: Path) -> list[dict]:
    """Split file by separator and parse each material."""
    text_data = file_path.read_text(encoding="utf-8", errors="replace")
    chunks = text_data.split("---END_OF_MATERIAL---")
    materials = []
    for i, raw in enumerate(chunks):
        raw = raw.strip()
        if not raw:
            continue
        m = parse_material_block(raw, index=i)
        if m:
            materials.append(m)
    return materials


def parse_material_block(text_block: str, index: int) -> Optional[dict]:
    """Parse a single material block into a dict."""
    # Designation
    desig_match = DESIGNATION_RE.search(text_block)
    if not desig_match:
        return None  # skip blocks without proper grade header
    designation_en = desig_match.group(1).strip()
    designation_ru = desig_match.group(2).strip()

    # Classification
    classification = None
    cm = CLASSIFICATION_RE.search(text_block)
    if cm:
        classification = cm.group(1).strip()

    # Category
    category = None
    catm = CATEGORY_RE.search(text_block)
    if catm:
        category = catm.group(1).strip()

    return {
        "index": index,
        "designation_en": designation_en,
        "designation_ru": designation_ru,
        "classification": classification or "",
        "category": category or "",
        "raw_text": text_block,
    }


def is_likely_heat_resistant(material: dict) -> Optional[bool]:
    """Fast keyword-based filter. Returns True/False/None (uncertain)."""
    haystack = (
        material.get("classification", "") + " " +
        material.get("category", "") + " " +
        material.get("raw_text", "")[:600]
    ).lower()

    # Hard reject
    for kw in NON_HEAT_RESISTANT_HARD_REJECT:
        if kw in haystack:
            return False

    # Strong positive
    for kw in HEAT_RESISTANT_KEYWORDS:
        if kw in haystack:
            return True

    return None  # uncertain — let LLM decide if asked


def extract_composition_from_text(text_block: str) -> dict[str, float]:
    """Best-effort composition extraction.

    This is heuristic — text DBs vary widely. We extract maximum percentages
    when ranges are given (the "max" or upper bound).

    Returns empty dict if extraction is too unreliable.
    """
    # Find the "Chemical composition" section
    m = re.search(
        r"Chemical\s+composition.*?(?=Mechanical|Physical|Types\s+of|---|\Z)",
        text_block,
        re.DOTALL | re.IGNORECASE,
    )
    if not m:
        return {}

    chem_section = m.group(0)

    # Known elements we care about (extended to cover copper alloys,
    # brazing alloys, precision alloys etc., not just superalloys)
    target_elements = {
        "C", "Si", "Mn", "P", "S",
        "Cr", "Ni", "Mo", "W", "Co", "V", "Nb", "Ti", "Al",
        "Cu", "Fe", "Re", "Ta", "Hf", "B", "Zr", "Ru",
        "Sn", "Pb", "Zn", "Sb", "Bi", "Ag", "Au", "Pt", "Pd",
        "Mg", "Cd", "As", "Y", "La", "Ce", "Be",
    }

    found: dict[str, float] = {}

    # Pattern: "<Element>\s+max\s+(\d+\.?\d*)" or "<Element>\s+(\d+\.?\d*)\s*-\s*(\d+\.?\d*)"
    # We'll extract the upper bound (or max value).
    for sym in target_elements:
        # max X
        max_m = re.search(rf"\b{sym}\b\s+max\s+([\d.]+)", chem_section)
        if max_m:
            try:
                found[sym] = float(max_m.group(1))
                continue
            except ValueError:
                pass
        # X - Y (range)
        range_m = re.search(rf"\b{sym}\b\s+([\d.]+)\s*-\s*([\d.]+)", chem_section)
        if range_m:
            try:
                lower = float(range_m.group(1))
                upper = float(range_m.group(2))
                # Use midpoint
                found[sym] = round((lower + upper) / 2, 3)
                continue
            except ValueError:
                pass

    return found


# ─── LLM filter ──────────────────────────────────────────────────────────

async def llm_classify_heat_resistant(material: dict) -> tuple[bool, str]:
    """Ask DeepSeek whether this material is a heat-resistant alloy.

    Returns: (is_heat_resistant, reason)
    """
    classification = material.get("classification", "")
    designation = material.get("designation_en", "")
    raw_excerpt = material["raw_text"][:1500]

    prompt = f"""You are a metallurgical materials classifier. Determine whether the
following material is a HEAT-RESISTANT alloy (an alloy designed for use at
elevated temperatures, typically >500°C, including superalloys, heat-resistant
steels, and high-temperature corrosion-resistant alloys).

Heat-resistant materials typically include:
  - Ni-base superalloys (Inconel, Hastelloy, Rene, CMSX, ЖС series)
  - Co-base superalloys (Haynes 188, MAR-M509, FSX-414)
  - Heat-resistant steels (austenitic stainless 304/316/321 are NOT)
  - Refractory alloys
  - Alloys with high Cr (>15%), Mo, W, Re, Ta for high-T service

NOT heat-resistant:
  - Tool steels, spring steels, structural steels
  - Carbon steels
  - Standard stainless (304, 316, 321 used at ambient T)
  - Cast iron
  - Low-alloy structural materials

MATERIAL DATA:
Designation: {designation}
Classification: {classification}
First 1500 chars of datasheet:
{raw_excerpt}

Respond with EXACTLY this JSON format (no other text):
{{"is_heat_resistant": true|false, "reason": "<one sentence>"}}"""

    client = get_client()
    response = await client.chat(
        [{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=200,
    )

    # Parse JSON response
    try:
        # Find JSON in response (LLM may add explanation around it)
        json_match = re.search(r"\{.*\}", response, re.DOTALL)
        if json_match:
            data = json.loads(json_match.group(0))
            return bool(data.get("is_heat_resistant", False)), data.get("reason", "")
    except (json.JSONDecodeError, ValueError):
        pass
    return False, f"could not parse LLM response: {response[:100]}"


# ─── Stage A: RAG ingestion ──────────────────────────────────────────────

async def ingest_to_rag(
    session: AsyncSession,
    materials: list[dict],
    batch_size: int = 16,
    book_title: str = "Materials Database (text)",
) -> tuple[int, int]:
    """Stage A: insert each material as a single chunk into pgvector.

    De-duplication: uses a deterministic hash of the EN designation as
    chunk_index, so re-running across multiple files does not create
    duplicates and does NOT skip materials with the same file-local index.

    Returns: (chunks_added, skipped_existing)
    """
    import hashlib

    def _designation_hash(designation_en: str) -> int:
        """Stable 32-bit positive hash for a material designation."""
        h = hashlib.sha1(designation_en.strip().encode("utf-8")).digest()
        return int.from_bytes(h[:4], "big") & 0x7FFFFFFF

    # Find or create the special "book" for this DB
    existing = await session.execute(
        select(Book).where(Book.title_en == book_title)
    )
    book = existing.scalar_one_or_none()
    if not book:
        book = Book(
            file_path=f"<materials_db:{book_title}>",
            title_en=book_title,
            authors="Various (text database import)",
            language="en",
            topic_tags={"source": "marka-met-style text DB"},
        )
        session.add(book)
        await session.flush()

    # Compute the hash for each material; use this as chunk_index.
    # Skip materials whose hash is already present in the DB.
    hashed_materials = []
    for m in materials:
        h = _designation_hash(m["designation_en"])
        m["_hash"] = h
        hashed_materials.append(m)

    # Get existing hashes from DB
    existing_chunks = await session.execute(
        select(DocumentChunk.chunk_index).where(DocumentChunk.book_id == book.id)
    )
    existing_hashes = {row[0] for row in existing_chunks.all()}

    to_insert = [m for m in hashed_materials if m["_hash"] not in existing_hashes]
    skipped = len(hashed_materials) - len(to_insert)
    if not to_insert:
        return 0, skipped

    print(f"  RAG ingest: {len(to_insert)} materials to embed (skipping {skipped})")

    added = 0
    for batch_start in range(0, len(to_insert), batch_size):
        batch = to_insert[batch_start:batch_start + batch_size]
        chunk_texts = [
            f"Material: {m['designation_en']} ({m['designation_ru']})\n"
            f"Classification: {m['classification']}\n"
            f"Category: {m['category']}\n\n"
            f"{m['raw_text']}"
            for m in batch
        ]
        embeddings = await embed_texts(chunk_texts, batch_size=batch_size)
        for m, ct, emb in zip(batch, chunk_texts, embeddings):
            session.add(DocumentChunk(
                book_id=book.id,
                page_num=None,
                chunk_index=m["_hash"],
                chunk_text=ct,
                embedding=emb,
                chunk_metadata={
                    "designation_en": m["designation_en"],
                    "designation_ru": m["designation_ru"],
                    "classification": m["classification"],
                },
            ))
            added += 1
        await session.flush()
        print(f"    Embedded {batch_start + len(batch)}/{len(to_insert)}")

    await session.commit()
    return added, skipped


# ─── Stage B: structured DB ingestion ─────────────────────────────────────

async def ingest_to_structured(
    session: AsyncSession,
    materials: list[dict],
    use_llm: bool = True,
    llm_concurrency: int = 4,
    debug: bool = False,
) -> tuple[int, int, list[str]]:
    """Stage B: detect heat-resistant alloys and insert into `alloys` table.

    Returns: (added, llm_calls_made, errors)
    """
    elements = default_elements()

    # Existing imported alloys — skip duplicates by designation
    existing = await session.execute(
        select(Alloy.designation).where(Alloy.is_imported == True)  # noqa: E712
    )
    existing_designations = {row[0] for row in existing.all()}

    # Stage 1: keyword filter
    candidates = []  # (material, fast_filter_result)
    for m in materials:
        if m["designation_en"] in existing_designations:
            continue
        kf = is_likely_heat_resistant(m)
        if kf is False:
            continue  # hard reject
        candidates.append((m, kf))

    print(f"  After keyword filter: {len(candidates)} candidates "
          f"({sum(1 for _, kf in candidates if kf is True)} clear positives, "
          f"{sum(1 for _, kf in candidates if kf is None)} uncertain)")

    # Stage 2: LLM classification for uncertain ones
    confirmed_hr: list[dict] = []
    llm_calls = 0
    errors = []
    rejected_by_llm: list[str] = []

    if use_llm:
        sem = asyncio.Semaphore(llm_concurrency)

        async def classify_one(material):
            nonlocal llm_calls
            async with sem:
                try:
                    is_hr, reason = await llm_classify_heat_resistant(material)
                    llm_calls += 1
                    return material, is_hr, reason
                except Exception as e:
                    return material, False, f"LLM error: {e}"

        uncertain = [m for m, kf in candidates if kf is None]
        clear = [m for m, kf in candidates if kf is True]

        if uncertain:
            print(f"  Calling LLM for {len(uncertain)} uncertain materials "
                  f"(this may take {len(uncertain) * 2}s with concurrency={llm_concurrency})")
            tasks = [classify_one(m) for m in uncertain]
            results = await asyncio.gather(*tasks)
            confirmed_hr.extend(clear)
            for m, is_hr, reason in results:
                if is_hr:
                    confirmed_hr.append(m)
                else:
                    rejected_by_llm.append(f"{m['designation_en']}: {reason[:80]}")
        else:
            confirmed_hr = clear
    else:
        confirmed_hr = [m for m, kf in candidates if kf is True]
        print(f"  LLM disabled — using only {len(confirmed_hr)} keyword-positive materials")

    print(f"  After LLM filter: {len(confirmed_hr)} heat-resistant candidates "
          f"({len(rejected_by_llm)} rejected by LLM)")

    # Stage 3: extract composition + insert
    added = 0
    skipped_no_composition = 0
    skipped_examples: list[str] = []

    for m in confirmed_hr:
        try:
            comp = extract_composition_from_text(m["raw_text"])
            if not comp or len(comp) < 3:
                skipped_no_composition += 1
                if len(skipped_examples) < 20:
                    skipped_examples.append(
                        f"{m['designation_en']} ({m['designation_ru']}) — "
                        f"only {len(comp)} elements found: {list(comp.keys())}"
                    )
                continue

            # Determine base
            ni_pct = comp.get("Ni", 0)
            fe_pct = comp.get("Fe", 0)
            co_pct = comp.get("Co", 0)
            if co_pct > max(ni_pct, fe_pct):
                base = "Co"
                alloy_class = "Co-base"
            elif ni_pct > fe_pct:
                base = "Ni"
                alloy_class = "Ni-base"
            else:
                base = "Fe"
                alloy_class = "Fe-Ni-base"

            md, bo, nv, fgp = None, None, None, None
            density = None
            try:
                composition_obj = Composition.from_wt_dict(comp, base=base)
                phr = calculate_phacomp(composition_obj, elements)
                md = phr.Md_gamma
                bo = phr.Bo_gamma
                nv = phr.Nv_gamma
                fgp = phr.gamma_prime_volume_fraction
                density = phr.estimated_density_g_cm3
            except Exception:
                pass

            t_max = None
            tm = TEMP_HINT_RE.search(m["raw_text"])
            if tm:
                try:
                    t_max = float(tm.group(1))
                except ValueError:
                    pass

            alloy = Alloy(
                designation=m["designation_en"][:60],
                alt_designations=m["designation_ru"][:200],
                alloy_class=alloy_class,
                manufacturing_method="Wrought",
                composition_wt=comp,
                service_temp_max_c=t_max,
                density_g_cm3=density,
                notes=(
                    f"Imported from text database. Classification: {m['classification']}. "
                    "Composition extracted heuristically; verify before use."
                )[:500],
                reference_source=m.get("category", "Text database"),
                md_gamma=md,
                bo_gamma=bo,
                nv_gamma=nv,
                gamma_prime_volume_fraction=fgp,
                is_custom=False,
                is_imported=True,
                is_heat_resistant=True,
                created_by_user="text_db_import",
            )
            session.add(alloy)
            added += 1

            if added % 50 == 0:
                await session.flush()
                print(f"    Inserted {added} alloys...")
        except Exception as e:
            errors.append(f"{m['designation_en']}: {type(e).__name__}: {e}")

    await session.commit()

    # Diagnostics output
    if skipped_no_composition > 0:
        print(f"\n  WARNING: {skipped_no_composition} heat-resistant materials were "
              f"REJECTED because composition extraction failed (need ≥3 elements).")
        if debug:
            print("  First examples of rejected materials:")
            for ex in skipped_examples:
                print(f"    - {ex}")
            print("  Hint: re-run with --debug to see why parsing failed for specific materials.")

    if debug and rejected_by_llm:
        print(f"\n  First 10 examples rejected by LLM as not-heat-resistant:")
        for ex in rejected_by_llm[:10]:
            print(f"    - {ex}")

    return added, llm_calls, errors


# ─── Main ─────────────────────────────────────────────────────────────────

async def main(
    file_path: Path,
    skip_rag: bool = False,
    skip_structured: bool = False,
    use_llm: bool = True,
    debug: bool = False,
    book_title: str = "Materials Database (text)",
):
    if not file_path.exists():
        print(f"Error: file not found: {file_path}")
        sys.exit(1)

    print(f"Parsing {file_path}...")
    materials = parse_materials_file(file_path)
    print(f"Found {len(materials)} materials")

    if not materials:
        print("Nothing to ingest")
        return

    rag_added, rag_skipped, struct_added, llm_calls, errors = 0, 0, 0, 0, []

    async with AsyncSessionLocal() as session:
        if not skip_rag:
            print("\n=== Stage A: RAG ingestion ===")
            rag_added, rag_skipped = await ingest_to_rag(
                session, materials, book_title=book_title
            )
            print(f"  RAG chunks added: {rag_added}, skipped: {rag_skipped}")

        if not skip_structured:
            print("\n=== Stage B: Structured DB ingestion ===")
            struct_added, llm_calls, errors = await ingest_to_structured(
                session, materials, use_llm=use_llm, debug=debug
            )
            print(f"  Structured alloys added: {struct_added}")
            print(f"  LLM calls made: {llm_calls}")
            if errors:
                print(f"  Errors ({len(errors)}):")
                for err in errors[:10]:
                    print(f"    - {err}")

    print("\n=== Summary ===")
    print(f"  Total materials parsed: {len(materials)}")
    print(f"  RAG chunks added: {rag_added}")
    print(f"  Structured alloys added: {struct_added}")
    print(f"  LLM classifier calls: {llm_calls}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, required=True,
                        help="Path to text database file")
    parser.add_argument("--skip-rag", action="store_true",
                        help="Skip Stage A (RAG indexing)")
    parser.add_argument("--skip-structured", action="store_true",
                        help="Skip Stage B (structured alloy import)")
    parser.add_argument("--skip-llm", action="store_true",
                        help="Skip LLM classification (only use keyword filter)")
    parser.add_argument("--debug", action="store_true",
                        help="Print extra diagnostics: which materials were "
                             "rejected and why")
    parser.add_argument("--book-title", default="Materials Database (text)",
                        help="Title to use for the RAG book entry")
    args = parser.parse_args()
    asyncio.run(main(
        file_path=args.file,
        skip_rag=args.skip_rag,
        skip_structured=args.skip_structured,
        use_llm=not args.skip_llm,
        debug=args.debug,
        book_title=args.book_title,
    ))
