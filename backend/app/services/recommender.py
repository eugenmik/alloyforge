"""Alloy recommender — ranks reference alloys by fit to user requirements."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AlloyOut,
    DesignRequirements,
    PhacompResponse,
    RecommendationResponse,
    RecommendedAlloy,
)
from app.cost.calculator import calculate_cost
from app.db.models import Alloy
from app.phacomp import Composition, calculate_phacomp
from app.services.elements_service import load_elements_from_db


def score_alloy(
    alloy: Alloy,
    req: DesignRequirements,
    cost_usd_kg: Optional[float],
    estimated_strength_mpa: Optional[float] = None,
) -> tuple[float, list[str], list[str]]:
    """Rank alloy fit (0-100). Returns (score, pros, cons).

    estimated_strength_mpa: pre-computed creep strength σ_100h at the
    requested service temperature, if available.
    """
    pros: list[str] = []
    cons: list[str] = []

    # Temperature score (most important)
    if alloy.service_temp_max_c is None:
        temp_score = 50.0
        cons.append("Service temperature data missing")
    else:
        temp_diff = alloy.service_temp_max_c - req.service_temperature_c
        if temp_diff < 0:
            # Below requirement — heavy penalty
            temp_score = max(0, 50 + temp_diff)  # -50°C → 0 score
            cons.append(
                f"Max service temp {alloy.service_temp_max_c:.0f}°C is below requirement"
            )
        elif temp_diff < 50:
            temp_score = 90.0
            pros.append(
                f"Service temp {alloy.service_temp_max_c:.0f}°C exceeds requirement by "
                f"{temp_diff:.0f}°C"
            )
        elif temp_diff < 150:
            temp_score = 100.0
            pros.append(
                f"Service temp {alloy.service_temp_max_c:.0f}°C — comfortable margin"
            )
        else:
            # Way above requirement — good but suggests over-engineering
            temp_score = 80.0
            pros.append(
                f"Service temp {alloy.service_temp_max_c:.0f}°C — high margin "
                f"(may be over-spec)"
            )

    # Strength score — uses pre-computed σ_100h estimate
    strength_score = 75.0  # neutral default
    if req.target_strength_mpa is not None and req.target_strength_mpa > 0:
        if estimated_strength_mpa is None:
            strength_score = 40.0
            cons.append("Strength could not be estimated for this alloy")
        else:
            strength_diff = estimated_strength_mpa - req.target_strength_mpa
            ratio = estimated_strength_mpa / req.target_strength_mpa
            if ratio < 0.85:
                # Significant shortfall — heavy penalty
                strength_score = max(0, 50 * ratio)
                cons.append(
                    f"Estimated σ_100h ≈ {estimated_strength_mpa:.0f} MPa < "
                    f"target {req.target_strength_mpa:.0f} MPa "
                    f"(only {ratio*100:.0f}% of requirement)"
                )
            elif ratio < 1.0:
                # Just below — partial credit (estimator has ±25% uncertainty)
                strength_score = 60.0
                cons.append(
                    f"Estimated σ_100h ≈ {estimated_strength_mpa:.0f} MPa close "
                    f"to but below target {req.target_strength_mpa:.0f} MPa"
                )
            elif ratio < 1.3:
                strength_score = 100.0
                pros.append(
                    f"σ_100h ≈ {estimated_strength_mpa:.0f} MPa exceeds target "
                    f"({ratio*100:.0f}% of {req.target_strength_mpa:.0f} MPa)"
                )
            else:
                strength_score = 90.0
                pros.append(
                    f"σ_100h ≈ {estimated_strength_mpa:.0f} MPa — strong margin "
                    f"({ratio*100:.0f}% of target)"
                )

    # Manufacturing match
    if req.manufacturing_method and req.manufacturing_method.lower() != "any":
        if alloy.manufacturing_method == req.manufacturing_method:
            mfg_score = 100.0
            pros.append(f"Matches required manufacturing method ({req.manufacturing_method})")
        elif req.manufacturing_method == "SC" and alloy.manufacturing_method == "DS":
            # DS is acceptable substitute for SC
            mfg_score = 70.0
            pros.append("Directionally solidified (DS) — close substitute for SC")
        else:
            mfg_score = 30.0
            cons.append(
                f"Manufacturing method mismatch: alloy is {alloy.manufacturing_method}, "
                f"requested {req.manufacturing_method}"
            )
    else:
        mfg_score = 75.0  # neutral

    # Class match
    if req.alloy_class and req.alloy_class.lower() != "any":
        if alloy.alloy_class == req.alloy_class:
            class_score = 100.0
            pros.append(f"Class match: {alloy.alloy_class}")
        else:
            class_score = 50.0
            cons.append(f"Different alloy class ({alloy.alloy_class})")
    else:
        class_score = 75.0

    # Cost score
    if req.max_cost_usd_kg and cost_usd_kg is not None:
        if cost_usd_kg <= req.max_cost_usd_kg:
            cost_score = 100.0
            pros.append(f"Cost ${cost_usd_kg:.0f}/kg within budget")
        elif cost_usd_kg <= req.max_cost_usd_kg * 1.2:
            cost_score = 70.0
            cons.append(
                f"Cost ${cost_usd_kg:.0f}/kg slightly exceeds budget "
                f"${req.max_cost_usd_kg:.0f}/kg"
            )
        else:
            cost_score = 30.0
            cons.append(
                f"Cost ${cost_usd_kg:.0f}/kg significantly over budget"
            )
    else:
        cost_score = 75.0

    # PHACOMP-derived stability bonus
    if alloy.md_gamma is not None:
        if alloy.md_gamma < 0.88:
            stab_score = 100.0
            pros.append(f"PHACOMP stable (Md={alloy.md_gamma:.3f})")
        elif alloy.md_gamma < 0.92:
            stab_score = 75.0
        else:
            stab_score = 50.0
            cons.append(f"Md={alloy.md_gamma:.3f} — possible TCP risk")
    else:
        stab_score = 75.0

    # Weighted total — strength now in the formula (was missing!)
    total = (
        temp_score * 0.30
        + strength_score * 0.25
        + mfg_score * 0.15
        + class_score * 0.10
        + cost_score * 0.15
        + stab_score * 0.05
    )

    return total, pros, cons


async def recommend_alloys(
    session: AsyncSession,
    req: DesignRequirements,
    top_n: int = 5,
) -> RecommendationResponse:
    """Return top-N alloys ranked by fit to requirements.

    Hard filters (alloys not meeting these are excluded entirely):
    - Service temperature ≥ 80% of required (if alloy has temp data)
    - Strength ≥ 70% of required (if alloy has computable strength)
    """
    from app.properties.estimator import estimate_creep_strength_100h

    stmt = select(Alloy)
    if req.alloy_class and req.alloy_class.lower() != "any":
        stmt = stmt.where(Alloy.alloy_class == req.alloy_class)
    result = await session.execute(stmt)
    candidates = list(result.scalars().all())

    elements = await load_elements_from_db(session)
    if not elements:
        from app.phacomp import default_elements
        elements = default_elements()

    # Stage 1: compute strength + temp for everyone, apply hard filters
    enriched = []
    excluded_count = {"temperature": 0, "strength": 0, "cost": 0}
    for alloy in candidates:
        # Hard temperature filter — exclude alloys whose published max
        # service T is below the user's required T (with small tolerance)
        if (alloy.service_temp_max_c is not None
                and alloy.service_temp_max_c < req.service_temperature_c - 25):
            excluded_count["temperature"] += 1
            continue

        # Estimate creep strength σ_100h at service temperature
        est_strength: Optional[float] = None
        try:
            sigma, _unc = estimate_creep_strength_100h(
                alloy.composition_wt,
                phacomp_fgp=alloy.gamma_prime_volume_fraction or 0.30,
                test_temperature_c=req.service_temperature_c,
            )
            est_strength = float(sigma)
        except Exception:
            pass

        # Hard strength filter — actually enforce the target.
        # We allow ±10% tolerance to account for estimator uncertainty,
        # but no longer the previous 30% loose tolerance which produced
        # under-spec results.
        if (req.target_strength_mpa is not None
                and req.target_strength_mpa > 0
                and est_strength is not None
                and est_strength < req.target_strength_mpa * 0.90):
            excluded_count["strength"] += 1
            continue

        enriched.append((alloy, est_strength))

    # Stage 2: cost + scoring for survivors
    scored = []
    for alloy, est_strength in enriched:
        # Compute cost
        try:
            cost = await calculate_cost(session, alloy.composition_wt, base="Ni")
            cost_usd_kg: Optional[float] = (
                cost.total_cost_usd_kg if not cost.missing_prices or
                len(cost.missing_prices) <= 2 else None
            )
        except Exception:
            cost_usd_kg = None

        score, pros, cons = score_alloy(alloy, req, cost_usd_kg, est_strength)

        # Compute live PHACOMP for top candidates
        try:
            comp = Composition.from_wt_dict(alloy.composition_wt, base="Ni")
            phr = calculate_phacomp(comp, elements)
            phacomp_resp = PhacompResponse(
                md_gamma=phr.Md_gamma,
                bo_gamma=phr.Bo_gamma,
                nv_gamma=phr.Nv_gamma,
                tcp_risk=phr.tcp_risk.value,
                sigma_risk=phr.sigma_risk.value,
                confidence=phr.confidence.value,
                rationale=phr.rationale,
                warnings=phr.warnings,
                gamma_prime_volume_fraction=phr.gamma_prime_volume_fraction,
                estimated_density_g_cm3=phr.estimated_density_g_cm3,
                avg_atomic_mass=phr.avg_atomic_mass,
                gamma_matrix_wt=phr.gamma_matrix_wt,
                gamma_matrix_at=phr.gamma_matrix_at,
                gamma_prime_wt=phr.gamma_prime_wt,
                carbides_wt=phr.carbides_wt,
                borides_wt=phr.borides_wt,
                overall_composition_wt=phr.overall_composition_wt,
            )
        except Exception:
            phacomp_resp = None

        scored.append((score, alloy, pros, cons, cost_usd_kg, phacomp_resp))

    scored.sort(key=lambda x: -x[0])
    top = scored[:top_n]

    candidates_out = [
        RecommendedAlloy(
            alloy=AlloyOut.model_validate(a),
            score=s,
            pros=p,
            cons=c,
            estimated_cost_usd_kg=cost,
            phacomp=ph,
        )
        for s, a, p, c, cost, ph in top
    ]

    # Optional LLM summary
    llm_summary = None
    sources: list[dict] = []
    try:
        from app.rag.service import generate_recommendation_summary
        llm_summary, sources = await generate_recommendation_summary(
            session, req, candidates_out
        )
    except Exception as e:
        # Don't fail the whole endpoint if LLM is down
        llm_summary = f"(LLM summary unavailable: {type(e).__name__})"

    return RecommendationResponse(
        candidates=candidates_out,
        requirements=req,
        llm_summary=llm_summary,
        sources=sources,
    )
