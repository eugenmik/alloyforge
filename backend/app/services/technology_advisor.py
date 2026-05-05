"""Casting & melting technology advisor for Ni-base superalloys.

Computes:
  - Solidus and liquidus temperatures (via CALPHAD or empirical fallback)
  - Fluidity (castability) score
  - Recommended casting method (vacuum / SC / DS / EQ / conventional)
  - Charge material recommendations (what raw materials to use)
  - Melting practice guidance (sequence, temperatures, atmosphere)

The first three are deterministic computations. The last two use the LLM
(DeepSeek) with RAG context for richer narrative advice.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional


logger = logging.getLogger("alloyforge.technology")


# ─── Result types ───────────────────────────────────────────────────────


@dataclass
class TechnologyAssessment:
    """Computed technological properties of a superalloy."""

    solidus_c: Optional[float]
    liquidus_c: Optional[float]
    freezing_range_c: Optional[float]

    fluidity_score: int  # 1 (very poor) — 5 (excellent)
    fluidity_explanation: str

    recommended_method: str  # "SC" / "DS" / "EQ_VAC" / "EQ_AIR" / "Wrought"
    method_rationale: str

    atmosphere: str  # "Vacuum" / "Argon" / "Air"
    atmosphere_reason: str

    solidification_source: str  # "calphad" / "empirical"


# ─── Empirical solidus/liquidus estimation ──────────────────────────────

def estimate_solidus_liquidus_empirical(
    composition_wt: dict[str, float],
) -> tuple[float, float]:
    """Empirical estimate of solidus/liquidus from composition."""
    base = 1455.0  # pure Ni
    el_effects = {
        "Cr":  (-3.5, -5.5),
        "Co":  (-1.0, -2.0),
        "Mo":  (-2.5, -6.0),
        "W":   (-1.0, -2.5),
        "Re":  (-1.5, -4.0),
        "Ta":  (-2.0, -5.0),
        "Nb":  (-3.5, -8.0),
        "Ti":  (-7.0, -15.0),
        "Al":  (-5.0, -12.0),
        "Hf":  (-4.0, -10.0),
        "Zr":  (-8.0, -18.0),
        "B":   (-15.0, -50.0),
        "C":   (-5.0, -15.0),
        "Fe":  (-1.5, -3.0),
        "Mn":  (-3.5, -8.0),
        "Si":  (-8.0, -20.0),
    }
    liquidus_shift = 0.0
    solidus_shift = 0.0
    for el, (dliq, dsol) in el_effects.items():
        wt = composition_wt.get(el, 0)
        liquidus_shift += dliq * wt
        solidus_shift += dsol * wt

    liquidus = base + liquidus_shift
    solidus = base + solidus_shift
    if solidus > liquidus - 5:
        solidus = liquidus - 5
    liquidus = max(1100, min(1500, liquidus))
    solidus = max(1050, min(1450, solidus))
    return round(solidus, 0), round(liquidus, 0)


async def estimate_solidus_liquidus_calphad(
    composition_wt: dict[str, float],
    base: str = "Ni",
) -> Optional[tuple[float, float]]:
    """Use CALPHAD to find solidus and liquidus.

    Uses a coarse temperature scan (9 points, 50°C steps) to keep total
    time under ~30 seconds on a 4-CPU VPS. Result is rounded to 50°C.
    For more precise values, use a finer scan via the CALPHAD page directly.
    """
    try:
        from app.calphad.service import calculate_phase_diagram
        result = await calculate_phase_diagram(
            composition_wt=composition_wt,
            t_min_c=1100, t_max_c=1500,
            n_points=9, base=base,  # 50°C step — coarse but fast
        )
        solidus_c = None
        liquidus_c = None
        for p in result.points:
            liq = p.phases.get("LIQUID", 0)
            if solidus_c is None and liq > 0.01:
                solidus_c = p.temperature_c
            if liquidus_c is None and liq > 0.99:
                liquidus_c = p.temperature_c
                break
        if solidus_c and liquidus_c:
            return round(solidus_c, 0), round(liquidus_c, 0)
        return None
    except Exception as e:
        logger.warning(f"CALPHAD solidus/liquidus failed: {e}")
        return None


# ─── Fluidity scoring ───────────────────────────────────────────────────

def score_fluidity(
    composition_wt: dict[str, float],
    freezing_range_c: Optional[float],
    gamma_prime_volume_fraction: Optional[float],
) -> tuple[int, str]:
    score = 5.0
    reasons = []

    if freezing_range_c is not None:
        if freezing_range_c > 80:
            score -= 2.0
            reasons.append(f"wide freezing range {freezing_range_c:.0f}°C (poor mold filling)")
        elif freezing_range_c > 50:
            score -= 1.0
            reasons.append(f"moderate freezing range {freezing_range_c:.0f}°C")
        elif freezing_range_c > 30:
            score -= 0.5

    gp_total = (composition_wt.get("Al", 0)
                + composition_wt.get("Ti", 0)
                + composition_wt.get("Ta", 0)
                + composition_wt.get("Nb", 0))
    if gp_total > 14:
        score -= 1.5
        reasons.append(f"very high Al+Ti+Ta+Nb ({gp_total:.1f}%) — oxidation prone, vacuum required")
    elif gp_total > 10:
        score -= 0.5
        reasons.append(f"high γ'-formers ({gp_total:.1f}%)")

    refractory = (composition_wt.get("W", 0)
                  + composition_wt.get("Re", 0)
                  + composition_wt.get("Mo", 0))
    if refractory > 12:
        score -= 1.0
        reasons.append(f"high refractory {refractory:.1f}% (W+Re+Mo) — viscous melt")
    elif refractory > 7:
        score -= 0.3

    hf = composition_wt.get("Hf", 0)
    if 0.05 <= hf <= 0.30:
        score += 0.5
        reasons.append(f"Hf {hf:.2f}% — improves castability and grain boundaries")
    elif hf > 0.5:
        score -= 0.5
        reasons.append(f"excess Hf {hf:.2f}% — risk of HfO₂ inclusions")

    b_pct = composition_wt.get("B", 0)
    zr_pct = composition_wt.get("Zr", 0)
    if b_pct > 0.05:
        score -= 0.5
        reasons.append(f"high B {b_pct:.3f}% — boride networks may form")
    if zr_pct > 0.1:
        score -= 0.3

    if gamma_prime_volume_fraction is not None and gamma_prime_volume_fraction > 0.65:
        score -= 0.5
        reasons.append(f"very high γ' fraction ({gamma_prime_volume_fraction*100:.0f}%) — only DS/SC suitable")

    score = max(1, min(5, round(score)))
    if not reasons:
        reasons.append("balanced composition with no major castability concerns")
    return int(score), "; ".join(reasons)


# ─── Recommended casting method ─────────────────────────────────────────

def recommend_casting_method(
    composition_wt: dict[str, float],
    gamma_prime_volume_fraction: Optional[float],
) -> tuple[str, str, str, str]:
    """Decide best casting method.

    Returns (method, rationale, atmosphere, atmosphere_reason).
    """
    fgp = gamma_prime_volume_fraction or 0.0
    re_pct = composition_wt.get("Re", 0)
    ru_pct = composition_wt.get("Ru", 0)
    hf_pct = composition_wt.get("Hf", 0)
    c_pct = composition_wt.get("C", 0)
    b_pct = composition_wt.get("B", 0)
    zr_pct = composition_wt.get("Zr", 0)
    al_pct = composition_wt.get("Al", 0)
    ti_pct = composition_wt.get("Ti", 0)
    has_gb_strengtheners = (c_pct > 0.05 or b_pct > 0.005 or zr_pct > 0.01)
    is_oxidation_prone = (al_pct + ti_pct > 5 or re_pct > 0.5)

    if fgp > 0.55 and (re_pct > 1.0 or ru_pct > 0.5) and c_pct < 0.05 and b_pct < 0.005:
        return (
            "SC",
            f"Single-crystal casting recommended. f_γ' = {fgp*100:.0f}% gives high "
            f"creep strength, Re = {re_pct:.1f}% provides ultimate creep resistance, "
            "absence of grain-boundary strengtheners (C, B, Zr) is consistent with "
            "SC processing where grain boundaries are eliminated entirely.",
            "Vacuum",
            "Vacuum induction melting (VIM) followed by vacuum investment casting "
            "with seeded directional solidification is mandatory due to high Al+Ti "
            "content and Re-bearing chemistry."
        )

    if fgp > 0.40 and (hf_pct > 0.05 or has_gb_strengtheners):
        return (
            "DS",
            f"Directionally solidified columnar-grain casting recommended. f_γ' = "
            f"{fgp*100:.0f}% requires good creep resistance; Hf = {hf_pct:.2f}% "
            "and grain-boundary strengtheners stabilize columnar grain boundaries "
            "against creep cracking.",
            "Vacuum",
            "Vacuum or high-purity argon required due to active Al, Ti, Hf elements "
            "that would oxidize in air."
        )

    if fgp > 0.25 and is_oxidation_prone:
        return (
            "EQ_VAC",
            f"Equiaxed (conventional) investment casting in vacuum recommended. "
            f"f_γ' = {fgp*100:.0f}% gives moderate strength; suitable for vanes, "
            "IGT blades, or other components where SC/DS is not justified by cost.",
            "Vacuum",
            f"Vacuum required because Al+Ti = {al_pct + ti_pct:.1f} wt% would "
            "oxidize and form dross in air or argon melts."
        )

    if fgp < 0.25 and al_pct + ti_pct < 3:
        return (
            "EQ_AIR",
            f"Equiaxed casting in protective atmosphere acceptable. Low γ' fraction "
            f"({fgp*100:.0f}%) and modest Al+Ti content allow argon-protected or "
            "even open-air melting for non-critical components.",
            "Argon",
            "Argon shielding is sufficient. Vacuum not strictly required but "
            "improves cleanliness."
        )

    if fgp < 0.25 and re_pct < 0.5:
        return (
            "Wrought",
            "Wrought processing (forging, rolling) may be more economical than "
            f"casting. f_γ' = {fgp*100:.0f}% is low enough for hot deformation. "
            "Use VIM + VAR (vacuum arc remelt) for ingots, then hot work.",
            "Vacuum",
            "VIM+VAR ingot production requires vacuum to control inclusions and "
            "minor element content for good forgeability."
        )

    return (
        "EQ_VAC",
        f"Equiaxed vacuum investment casting suggested as safe default. f_γ' = "
        f"{fgp*100:.0f}% with mixed indicators (some γ'-formers present, some "
        "grain-boundary strengtheners). Vacuum melt mandatory.",
        "Vacuum",
        "Default vacuum to safely handle reactive elements."
    )


async def assess_technology(
    composition_wt: dict[str, float],
    gamma_prime_volume_fraction: Optional[float] = None,
    use_calphad: bool = False,
    base: str = "Ni",
) -> TechnologyAssessment:
    """Run full technological assessment for a composition.

    use_calphad=False (default): empirical formulas, ~10ms total.
    use_calphad=True: invokes CALPHAD phase diagram scan, adds 30-60s but
    gives more accurate solidus/liquidus.
    """
    solidus_c: Optional[float] = None
    liquidus_c: Optional[float] = None
    source = "empirical"

    if use_calphad:
        result = await estimate_solidus_liquidus_calphad(composition_wt, base=base)
        if result:
            solidus_c, liquidus_c = result
            source = "calphad"

    if solidus_c is None or liquidus_c is None:
        solidus_c, liquidus_c = estimate_solidus_liquidus_empirical(composition_wt)
        source = "empirical"

    freezing_range = liquidus_c - solidus_c

    fluidity_score, fluidity_explanation = score_fluidity(
        composition_wt, freezing_range, gamma_prime_volume_fraction,
    )
    method, rationale, atmosphere, atm_reason = recommend_casting_method(
        composition_wt, gamma_prime_volume_fraction,
    )

    return TechnologyAssessment(
        solidus_c=solidus_c,
        liquidus_c=liquidus_c,
        freezing_range_c=freezing_range,
        fluidity_score=fluidity_score,
        fluidity_explanation=fluidity_explanation,
        recommended_method=method,
        method_rationale=rationale,
        atmosphere=atmosphere,
        atmosphere_reason=atm_reason,
        solidification_source=source,
    )
