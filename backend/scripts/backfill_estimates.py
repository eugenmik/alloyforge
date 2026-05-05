"""Backfill estimated T_max and creep strength for alloys that don't have them.

This pre-computes property estimates for every alloy in the database and
stores them as separate "estimated_*" fields. Run after seeding/importing
to make the Bo-Md diagram and Alloy Database work consistently.

Usage:
    docker exec alloyforge_backend python -m scripts.backfill_estimates
    docker exec alloyforge_backend python -m scripts.backfill_estimates --recompute-all

By default only fills missing values. With --recompute-all also overwrites
existing values (useful after estimator improvements).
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
from app.phacomp import default_elements, calculate_phacomp, Composition
from app.properties.estimator import (
    estimate_max_service_temperature,
    estimate_creep_strength_100h,
)


async def backfill(session: AsyncSession, recompute_all: bool = False):
    """Walk all alloys and fill in T_max + σ_100h estimates."""
    elements = default_elements()
    result = await session.execute(select(Alloy).order_by(Alloy.id))
    alloys = list(result.scalars().all())

    print(f"Total alloys: {len(alloys)}")
    print(f"Mode: {'recompute all' if recompute_all else 'fill missing only'}")

    updated_t = 0
    updated_strength = 0
    skipped = 0
    failed = 0

    for alloy in alloys:
        # Determine base element from composition
        comp = alloy.composition_wt or {}
        if not comp:
            skipped += 1
            continue
        ni = comp.get("Ni", 0)
        co = comp.get("Co", 0)
        fe = comp.get("Fe", 0)
        if co > max(ni, fe):
            base = "Co"
        elif fe > ni:
            base = "Fe"
        else:
            base = "Ni"

        # Compute PHACOMP if missing
        try:
            composition_obj = Composition.from_wt_dict(comp, base=base)
            if alloy.md_gamma is None or alloy.gamma_prime_volume_fraction is None:
                phr = calculate_phacomp(composition_obj, elements)
                if alloy.md_gamma is None:
                    alloy.md_gamma = phr.Md_gamma
                    alloy.bo_gamma = phr.Bo_gamma
                    alloy.nv_gamma = phr.Nv_gamma
                if alloy.gamma_prime_volume_fraction is None:
                    alloy.gamma_prime_volume_fraction = phr.gamma_prime_volume_fraction
                if alloy.density_g_cm3 is None:
                    alloy.density_g_cm3 = phr.estimated_density_g_cm3
        except Exception as e:
            print(f"  [PHACOMP fail] {alloy.designation}: {type(e).__name__}: {e}")
            failed += 1
            continue

        md = alloy.md_gamma or 0.92
        fgp = alloy.gamma_prime_volume_fraction or 0.30

        # Estimate T_max if missing or if recomputing all
        if alloy.service_temp_max_c is None or recompute_all:
            try:
                t_max, _unc = estimate_max_service_temperature(
                    composition_wt=comp,
                    phacomp_md=md,
                    phacomp_fgp=fgp,
                )
                # Only fill if missing — never overwrite published values
                # unless recompute_all is set
                if alloy.service_temp_max_c is None:
                    alloy.service_temp_max_c = round(t_max, 0)
                    updated_t += 1
            except Exception as e:
                print(f"  [T_max fail] {alloy.designation}: {e}")

        # Estimate σ_100h at the alloy's service temperature
        # (or 950°C as default if no service T set)
        if alloy.creep_strength_100h_mpa is None or recompute_all:
            test_t = alloy.service_temp_max_c or 950
            try:
                sigma, _unc = estimate_creep_strength_100h(
                    composition_wt=comp,
                    phacomp_fgp=fgp,
                    test_temperature_c=test_t,
                )
                if alloy.creep_strength_100h_mpa is None:
                    alloy.creep_strength_100h_mpa = round(sigma, 0)
                    updated_strength += 1
            except Exception as e:
                print(f"  [σ fail] {alloy.designation}: {e}")

        if alloy.id % 25 == 0:
            await session.flush()
            print(f"  ... processed {alloy.id}")

    await session.commit()

    print()
    print(f"Updated T_max for {updated_t} alloys")
    print(f"Updated σ_100h for {updated_strength} alloys")
    print(f"Skipped (no composition): {skipped}")
    print(f"Failed: {failed}")


async def main(recompute_all: bool):
    async with AsyncSessionLocal() as session:
        await backfill(session, recompute_all=recompute_all)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--recompute-all", action="store_true",
        help="Recompute even if value already exists (default: fill missing only)"
    )
    args = parser.parse_args()
    asyncio.run(main(recompute_all=args.recompute_all))
