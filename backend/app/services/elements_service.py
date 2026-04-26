"""Bridge between DB Element rows and PHACOMP Element dataclass.

Allows running the PHACOMP calculator against the database-stored element
parameters (which may be edited by user via admin UI) instead of the
default CSV.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Element as ElementModel
from app.phacomp.elements import Element as PhacompElement


async def load_elements_from_db(session: AsyncSession) -> dict[str, PhacompElement]:
    """Load all elements from DB and convert to PHACOMP dataclass dict."""
    result = await session.execute(select(ElementModel))
    rows = result.scalars().all()
    return {
        row.symbol: PhacompElement(
            symbol=row.symbol,
            name_en=row.name_en,
            name_ru=row.name_ru,
            atomic_number=row.atomic_number,
            atomic_mass=row.atomic_mass,
            density_g_cm3=row.density_g_cm3,
            melting_point_c=row.melting_point_c,
            Md_Ni=row.md_ni,
            Bo_Ni=row.bo_ni,
            Nv=row.nv,
            Md_Fe=row.md_fe,
            Bo_Fe=row.bo_fe,
            is_gamma_former=row.is_gamma_former,
            is_gamma_prime_former=row.is_gamma_prime_former,
            is_carbide_former=row.is_carbide_former,
            role=row.role,
            notes=row.notes or "",
        )
        for row in rows
    }
