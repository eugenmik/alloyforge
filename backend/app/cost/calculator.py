"""Calculate alloy material cost from element prices."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import CostBreakdownItem, CostResponse
from app.db.models import Element


async def calculate_cost(
    session: AsyncSession,
    composition_wt: dict[str, float],
    base: str = "Ni",
) -> CostResponse:
    """Compute total cost per kg of alloy from current element prices."""
    # Normalize composition: fill base if total < 100
    total = sum(composition_wt.values())
    composition = dict(composition_wt)
    if total < 99.99:
        composition[base] = composition.get(base, 0.0) + (100.0 - total)

    # Fetch element prices
    symbols = list(composition.keys())
    result = await session.execute(
        select(Element).where(Element.symbol.in_(symbols))
    )
    elements_by_symbol = {e.symbol: e for e in result.scalars().all()}

    breakdown = []
    missing = []
    total_cost = 0.0

    for sym, wt_pct in composition.items():
        el = elements_by_symbol.get(sym)
        if not el or el.current_price_usd_kg is None:
            missing.append(sym)
            continue
        cost_for_this_element = (wt_pct / 100.0) * el.current_price_usd_kg
        total_cost += cost_for_this_element
        breakdown.append(CostBreakdownItem(
            symbol=sym,
            weight_pct=wt_pct,
            price_usd_kg=el.current_price_usd_kg,
            cost_per_kg_alloy=cost_for_this_element,
        ))

    breakdown.sort(key=lambda x: -x.cost_per_kg_alloy)

    return CostResponse(
        total_cost_usd_kg=total_cost,
        breakdown=breakdown,
        missing_prices=missing,
        composition_wt=composition,
    )
