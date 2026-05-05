"""Find and clean up duplicate alloys in the database.

Two kinds of duplicates can occur:
1. Exact designation match (case-insensitive): same name imported twice
2. Composition near-duplicates: different names but ≥95% similar composition

This script reports duplicates and optionally removes them. Reference
(curated) alloys are never deleted — only imported/custom duplicates.

Usage:
  # Just report (no changes):
  python -m scripts.cleanup_duplicates

  # Actually remove duplicates (keeps the reference/oldest copy):
  python -m scripts.cleanup_duplicates --apply
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Alloy
from app.db.session import AsyncSessionLocal


def normalize_designation(s: str) -> str:
    """Normalize a designation for duplicate detection."""
    s = (s or "").strip().lower()
    # Remove common separators
    for ch in [" ", "-", "_", ".", "/"]:
        s = s.replace(ch, "")
    return s


def composition_similarity(a: dict, b: dict) -> float:
    """Cosine-like similarity between two composition dicts (0..1)."""
    if not a or not b:
        return 0.0
    keys = set(a.keys()) | set(b.keys())
    if not keys:
        return 0.0
    sum_diff = 0.0
    sum_max = 0.0
    for k in keys:
        va = float(a.get(k, 0))
        vb = float(b.get(k, 0))
        sum_diff += abs(va - vb)
        sum_max += max(va, vb)
    if sum_max == 0:
        return 0.0
    return 1.0 - (sum_diff / (2 * sum_max))


async def find_duplicates(session: AsyncSession):
    """Group alloys by normalized designation and report duplicates."""
    result = await session.execute(select(Alloy).order_by(Alloy.id))
    alloys = list(result.scalars().all())
    print(f"Total alloys in DB: {len(alloys)}\n")

    # Group by normalized name (catches case differences, hyphen/space variants)
    groups: dict[str, list[Alloy]] = {}
    for a in alloys:
        key = normalize_designation(a.designation)
        groups.setdefault(key, []).append(a)
        # Also track Russian alt designation
        if a.alt_designations:
            for part in a.alt_designations.split(","):
                p = normalize_designation(part)
                if p and p != key:
                    groups.setdefault(p, []).append(a)

    duplicates = {k: v for k, v in groups.items() if len(v) > 1}

    if not duplicates:
        print("No name-based duplicates found.")
    else:
        print(f"Found {len(duplicates)} groups of name-duplicates:")
        for key, items in sorted(duplicates.items()):
            print(f"\n  Group '{key}':")
            for a in items:
                source = ("REFERENCE" if not (a.is_custom or a.is_imported)
                          else "CUSTOM" if a.is_custom else "IMPORTED")
                print(f"    id={a.id:<4} {source:<10} {a.designation:<30} "
                      f"alt={a.alt_designations or '-'}")

    return duplicates, alloys


async def remove_duplicates(session: AsyncSession, duplicates, dry_run: bool = True):
    """For each duplicate group, keep one and remove the rest.

    Priority for keeping: REFERENCE > IMPORTED > CUSTOM.
    Within same source, keep the one with lowest id (oldest).
    """
    to_delete: list[Alloy] = []
    for key, items in duplicates.items():
        # Sort: reference first, then by id ascending
        def sort_key(a):
            source_priority = (
                0 if not (a.is_custom or a.is_imported)
                else 1 if a.is_imported
                else 2
            )
            return (source_priority, a.id)
        sorted_items = sorted(items, key=sort_key)
        keep = sorted_items[0]
        for victim in sorted_items[1:]:
            # NEVER delete reference alloys
            if not (victim.is_custom or victim.is_imported):
                continue
            # Skip self-references (an alloy might appear in multiple groups
            # via alt_designation alias)
            if victim.id == keep.id:
                continue
            to_delete.append(victim)

    # Deduplicate the to_delete list itself
    seen_ids = set()
    unique_delete = []
    for a in to_delete:
        if a.id not in seen_ids:
            seen_ids.add(a.id)
            unique_delete.append(a)

    print(f"\n{'Would delete' if dry_run else 'Deleting'} {len(unique_delete)} duplicate alloys:")
    for a in unique_delete:
        source = "CUSTOM" if a.is_custom else "IMPORTED"
        print(f"  id={a.id:<4} {source:<10} {a.designation}")

    if not dry_run and unique_delete:
        for a in unique_delete:
            await session.delete(a)
        await session.commit()
        print(f"\n✓ Removed {len(unique_delete)} duplicates")
    else:
        print("\n(dry run — no changes made; pass --apply to actually delete)")


async def main(apply: bool):
    async with AsyncSessionLocal() as session:
        duplicates, _all = await find_duplicates(session)
        if duplicates:
            await remove_duplicates(session, duplicates, dry_run=not apply)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true",
                        help="Actually delete duplicates (default: dry run)")
    args = parser.parse_args()
    asyncio.run(main(apply=args.apply))
