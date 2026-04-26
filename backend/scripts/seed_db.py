"""Seed the database with elements and reference alloys.

Run after `alembic upgrade head` to populate initial data.

Usage:
    cd backend
    python -m scripts.seed_db
"""

import asyncio
import csv
import sys
from pathlib import Path

# Make backend importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import PROJECT_ROOT
from app.db.models import Alloy, Element
from app.db.session import AsyncSessionLocal
from app.phacomp import Composition, calculate_phacomp, default_elements


# Snapshot LME prices (Apr 2026 approx) — admin can update via API
DEFAULT_PRICES_USD_KG: dict[str, float] = {
    "Ni": 17.0,
    "Co": 28.0,
    "Cr": 9.0,
    "Mo": 60.0,
    "W": 45.0,
    "Re": 1800.0,
    "Ru": 480.0,
    "Ta": 250.0,
    "Nb": 50.0,
    "Ti": 13.0,
    "Al": 2.5,
    "Hf": 1100.0,
    "Zr": 35.0,
    "B": 6.0,
    "C": 0.5,
    "V": 35.0,
    "Mn": 2.5,
    "Si": 2.0,
    "Cu": 9.5,
    "Fe": 0.6,
    "Y": 80.0,
    "La": 6.0,
    "Ce": 5.0,
    "Ir": 4500.0,
    "Rh": 6000.0,
    "Pt": 32000.0,
    "Pd": 35000.0,
}


def _parse_bool(s: str) -> bool:
    return str(s).strip() in ("1", "true", "True", "yes")


def _parse_alloy_row(row: dict) -> dict:
    """Convert CSV row to Alloy fields."""
    composition: dict[str, float] = {}
    elements_in_csv = [
        "Ni", "Co", "Cr", "Mo", "W", "Re", "Ru", "Ta", "Nb", "Ti",
        "Al", "Hf", "Zr", "B", "C", "V", "Mn", "Si", "Fe",
    ]
    for sym in elements_in_csv:
        v = (row.get(sym) or "").strip()
        if v == "bal" or v == "":
            continue
        try:
            f = float(v)
            if f > 0:
                composition[sym] = f
        except ValueError:
            pass

    return {
        "designation": row["designation"].strip(),
        "alt_designations": (row.get("alt_designations") or "").strip() or None,
        "alloy_class": row["alloy_class"].strip(),
        "manufacturing_method": row["manufacturing_method"].strip(),
        "generation": (row.get("generation") or "").strip() or None,
        "composition_wt": composition,
        "service_temp_max_c": float(row["service_temp_max_c"]) if row.get("service_temp_max_c") else None,
        "density_g_cm3": float(row["density_g_cm3"]) if row.get("density_g_cm3") else None,
        "reference_source": (row.get("reference") or "").strip() or None,
        "notes": (row.get("notes") or "").strip() or None,
    }


async def seed_elements(session: AsyncSession) -> int:
    """Load elements from data/elements/elements_phacomp.csv."""
    csv_path = PROJECT_ROOT / "data" / "elements" / "elements_phacomp.csv"
    n = 0

    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sym = row["symbol"].strip()
            existing = await session.execute(select(Element).where(Element.symbol == sym))
            if existing.scalar_one_or_none():
                continue

            el = Element(
                symbol=sym,
                name_en=row["name_en"],
                name_ru=row["name_ru"],
                atomic_number=int(row["atomic_number"]),
                atomic_mass=float(row["atomic_mass"]),
                density_g_cm3=float(row["density_g_cm3"]),
                melting_point_c=float(row["melting_point_c"]),
                md_ni=float(row["Md_Ni"] or 0),
                bo_ni=float(row["Bo_Ni"] or 0),
                nv=float(row["Nv"] or 0),
                md_fe=float(row["Md_Fe"] or 0),
                bo_fe=float(row["Bo_Fe"] or 0),
                is_gamma_former=_parse_bool(row["is_gamma_former"]),
                is_gamma_prime_former=_parse_bool(row["is_gamma_prime_former"]),
                is_carbide_former=_parse_bool(row["is_carbide_former"]),
                role=row["role"],
                notes=row["notes"],
                current_price_usd_kg=DEFAULT_PRICES_USD_KG.get(sym),
                price_source="seed_default" if sym in DEFAULT_PRICES_USD_KG else None,
            )
            session.add(el)
            n += 1

    await session.commit()
    print(f"  Inserted {n} elements")
    return n


async def seed_alloys(session: AsyncSession) -> int:
    """Load alloys from data/seeds/reference_alloys.csv and pre-compute PHACOMP."""
    csv_path = PROJECT_ROOT / "data" / "seeds" / "reference_alloys.csv"
    elements = default_elements()
    n = 0

    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            data = _parse_alloy_row(row)
            existing = await session.execute(
                select(Alloy).where(Alloy.designation == data["designation"])
            )
            if existing.scalar_one_or_none():
                continue

            alloy = Alloy(**data)

            # Pre-compute PHACOMP
            try:
                base = "Ni"
                if data["alloy_class"].startswith("Co"):
                    base = "Co"
                elif data["alloy_class"].startswith("Fe"):
                    base = "Fe"
                comp = Composition.from_wt_dict(data["composition_wt"], base=base)
                phr = calculate_phacomp(comp, elements)
                alloy.md_gamma = phr.Md_gamma
                alloy.bo_gamma = phr.Bo_gamma
                alloy.nv_gamma = phr.Nv_gamma
                alloy.gamma_prime_volume_fraction = phr.gamma_prime_volume_fraction
                if alloy.density_g_cm3 is None:
                    alloy.density_g_cm3 = phr.estimated_density_g_cm3
            except Exception as e:
                print(f"  Warning: PHACOMP failed for {data['designation']}: {e}")

            session.add(alloy)
            n += 1

    await session.commit()
    print(f"  Inserted {n} alloys")
    return n


async def main():
    print("Seeding database...")
    async with AsyncSessionLocal() as session:
        print("→ Elements:")
        await seed_elements(session)
        print("→ Alloys:")
        await seed_alloys(session)
    print("✓ Done")


if __name__ == "__main__":
    asyncio.run(main())
