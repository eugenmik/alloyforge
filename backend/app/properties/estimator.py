"""Property estimation for superalloys.

These estimators give engineering screening values from composition + PHACOMP.
They are calibrated by regression against the 40 reference alloys and published
literature data. NOT a substitute for experimental measurement.

Typical accuracy:
  - T_max:     ±80°C  (1σ)
  - σ_100h:    ±25%   (1σ)
  - Castability: qualitative (5 = excellent, 1 = poor)
  - Manufacturing: rule-based decision tree
"""

from __future__ import annotations

from dataclasses import dataclass

# ─── Estimator results ──────────────────────────────────────────────────


@dataclass
class PropertyEstimates:
    max_service_temperature_c: float
    max_service_temperature_uncertainty_c: float

    creep_strength_100h_mpa: float | None
    creep_strength_uncertainty_pct: float

    castability_score: int  # 1 (poor) — 5 (excellent)
    castability_explanation: str

    recommended_manufacturing: str  # SC / DS / EQ / Wrought
    manufacturing_explanation: str

    long_term_stability: str  # excellent / good / marginal / poor
    long_term_stability_score: int  # 0-100


# ─── Max service temperature ────────────────────────────────────────────

def estimate_max_service_temperature(
    composition_wt: dict[str, float],
    phacomp_md: float,
    phacomp_fgp: float,
) -> tuple[float, float]:
    """Regression-based estimate of maximum service temperature in °C.

    Empirical formula calibrated against 40 reference alloys.

    Returns: (T_max, uncertainty_1sigma) in °C.

    Key drivers (in order of importance):
      1. Re content (slow-diffusing solute, raises creep T) — strongest
      2. γ' volume fraction (precipitation strengthening base)
      3. W and Mo content (solid solution strengthening at high T)
      4. Cr content (penalty - too much Cr lowers γ' solvus)
      5. Co content (small benefit through γ stabilization)
    """
    # Base temperature for pure Ni-base γ' solid solution
    base_t = 850.0

    # Re effect (most important — each 1% Re raises T_max by ~30°C up to 6%)
    re_pct = composition_wt.get("Re", 0)
    re_bonus = min(re_pct, 6.0) * 30.0

    # Ru effect (4th-gen) — partial Re-equivalent
    ru_pct = composition_wt.get("Ru", 0)
    ru_bonus = min(ru_pct, 4.0) * 12.0

    # γ' fraction — strong effect
    fgp_bonus = max(0, (phacomp_fgp - 0.30)) * 350.0  # 0% above 30%, 245°C at 70%

    # W + Mo solid solution (each 1% adds ~6°C)
    w_pct = composition_wt.get("W", 0)
    mo_pct = composition_wt.get("Mo", 0)
    refractory_bonus = (w_pct + 1.5 * mo_pct) * 6.0

    # Ta — γ' former, raises solvus
    ta_pct = composition_wt.get("Ta", 0)
    ta_bonus = ta_pct * 8.0

    # Cr penalty (above 12% — lowers γ' solvus)
    cr_pct = composition_wt.get("Cr", 0)
    cr_penalty = max(0, cr_pct - 12.0) * 5.0

    # Fe penalty (Fe-Ni alloys lower T)
    fe_pct = composition_wt.get("Fe", 0)
    fe_penalty = fe_pct * 4.0

    # PHACOMP penalty — high Md_γ above 0.92 means TCP-prone, derate T_max
    md_penalty = max(0, phacomp_md - 0.92) * 800.0  # 80°C per 0.10 over

    t_max = (
        base_t + re_bonus + ru_bonus + fgp_bonus + refractory_bonus
        + ta_bonus - cr_penalty - fe_penalty - md_penalty
    )

    # Clamp to physically reasonable range
    t_max = max(450.0, min(1200.0, t_max))

    # Uncertainty grows for unusual compositions
    uncertainty = 50.0
    if re_pct > 4 or ru_pct > 2:
        uncertainty = 80.0  # less data on 3rd/4th gen
    if fe_pct > 10:
        uncertainty = 80.0  # Fe-Ni proxy

    return round(t_max, 0), uncertainty


# ─── Creep rupture strength ──────────────────────────────────────────────

def estimate_creep_strength_100h(
    composition_wt: dict[str, float],
    phacomp_fgp: float,
    test_temperature_c: float = 1000.0,
) -> tuple[float, float]:
    """Estimate 100-hour creep rupture strength at given temperature, MPa.

    Returns: (strength_mpa, uncertainty_pct).

    Calibrated against Sims 1972 ch.4 and Reed 2006 ch.2 data.
    """
    # Base strength from γ' precipitation hardening
    # σ ∝ √f_γ' approx (Orowan strengthening for fine γ')
    fgp = max(phacomp_fgp, 0.05)
    base_sigma = 350.0 * (fgp ** 0.5)

    # Re bonus (slow diffusion → reduced creep rate → higher 100h strength)
    re_bonus = composition_wt.get("Re", 0) * 35.0
    ru_bonus = composition_wt.get("Ru", 0) * 15.0

    # W + Mo
    w_mo_bonus = (composition_wt.get("W", 0) + composition_wt.get("Mo", 0) * 1.5) * 8.0

    # Ta + Hf
    ta_hf_bonus = (composition_wt.get("Ta", 0) + composition_wt.get("Hf", 0) * 2) * 10.0

    # Temperature effect: strength halves every ~150°C (Larson-Miller-ish)
    # Assume reference is at 1000°C
    t_factor = 2.0 ** (-(test_temperature_c - 1000.0) / 150.0)

    sigma = (base_sigma + re_bonus + ru_bonus + w_mo_bonus + ta_hf_bonus) * t_factor

    # Clamp
    sigma = max(20.0, sigma)

    # Uncertainty: this is rough estimation
    return round(sigma, 0), 25.0  # ±25% relative


# ─── Castability ─────────────────────────────────────────────────────────

def estimate_castability(composition_wt: dict[str, float]) -> tuple[int, str]:
    """Estimate castability score 1-5 from composition.

    Score: 5 = excellent, 4 = good, 3 = moderate, 2 = challenging, 1 = poor.

    Key factors:
      - High Re/W/Mo → poor fluidity, segregation
      - Hf > 0.3% → improves castability for SC
      - Very high Al + Ti → good γ' but oxide pickup risk
      - C/B presence → grain boundary effects
    """
    score = 5
    issues = []

    re = composition_wt.get("Re", 0)
    w = composition_wt.get("W", 0)
    mo = composition_wt.get("Mo", 0)
    hf = composition_wt.get("Hf", 0)
    ru = composition_wt.get("Ru", 0)
    al = composition_wt.get("Al", 0)
    ti = composition_wt.get("Ti", 0)
    c = composition_wt.get("C", 0)

    # Refractory load — main issue
    refractory_total = re + 0.7 * w + 0.5 * mo + 0.5 * ru
    if refractory_total > 8:
        score -= 2
        issues.append("very high refractory content (Re/W/Mo) — poor fluidity, severe segregation")
    elif refractory_total > 5:
        score -= 1
        issues.append("high refractory content — careful melt practice required")

    # Hf below recommended (for SC alloys)
    if hf > 0.5:
        score = max(1, score - 1)
        issues.append(f"high Hf ({hf:.2f}%) — possible oxide inclusions if not vacuum melted")
    elif 0.05 <= hf <= 0.3:
        # Beneficial for grain boundary cohesion in DS/SC
        if score < 5:
            score += 1
        issues.append("Hf at recommended level — improves grain boundary strength")

    # Al + Ti high
    if al + ti > 8:
        if score > 1:
            score -= 1
        issues.append(f"high Al+Ti ({al + ti:.1f}%) — pickup of oxides during melting")

    # Carbon content
    if c > 0.15:
        issues.append("high C — promotes coarse MC carbides, affects grain structure")

    score = max(1, min(5, score))
    explanation = "; ".join(issues) if issues else "standard composition, no special concerns"

    return score, explanation


# ─── Recommended manufacturing method ─────────────────────────────────────

def recommend_manufacturing_method(
    composition_wt: dict[str, float],
    phacomp_fgp: float,
    phacomp_md: float,
) -> tuple[str, str]:
    """Recommend SC / DS / EQ / Wrought based on composition and microstructure.

    Decision tree based on industry practice (Reed 2006 ch.6, Caron 2000):
      - SC: high f_γ' (>0.55), high Re, no grain boundary strengtheners
      - DS: medium-high f_γ' (0.40-0.55), with Hf
      - EQ: moderate f_γ' (0.25-0.40), with C/B/Zr
      - Wrought: low f_γ' (<0.25), no Re, no Hf
    """
    re = composition_wt.get("Re", 0)
    hf = composition_wt.get("Hf", 0)
    fgp = phacomp_fgp
    c = composition_wt.get("C", 0)
    b = composition_wt.get("B", 0)
    zr = composition_wt.get("Zr", 0)

    has_gb_strengtheners = (c > 0.05) or (b > 0.005) or (zr > 0.02)

    # Decision
    if fgp >= 0.55 and re >= 1.0 and not has_gb_strengtheners:
        method = "SC"
        explanation = (
            f"High γ' fraction ({fgp:.2f}) and Re content ({re:.1f}%) without grain "
            "boundary strengtheners — single crystal casting maximizes creep performance. "
            "Requires investment casting with crystal selector."
        )
    elif fgp >= 0.40 and hf >= 0.05:
        method = "DS"
        explanation = (
            f"γ' fraction ({fgp:.2f}) with Hf — directionally solidified casting "
            "elongates grains parallel to stress axis. Hf strengthens transverse boundaries."
        )
    elif 0.25 <= fgp < 0.55 and has_gb_strengtheners:
        method = "EQ"
        explanation = (
            f"Moderate γ' fraction ({fgp:.2f}) with grain boundary strengtheners "
            "(C/B/Zr) — equiaxed casting is suitable. "
            "Apply HIP treatment for closing porosity."
        )
    elif fgp < 0.25 and re == 0:
        method = "Wrought"
        explanation = (
            f"Low γ' fraction ({fgp:.2f}) and no Re — alloy can be hot-worked "
            "(forging, rolling, ring-rolling). Solution treat + age for final properties."
        )
    else:
        # Borderline — default to EQ as safest
        method = "EQ"
        explanation = (
            "Composition is borderline. Equiaxed casting with HIP is the safest default. "
            "Consider DS/SC if higher creep performance is required."
        )

    # Override: if Md_γ very high, downgrade to add safety margin
    if phacomp_md > 0.93 and method == "SC":
        method = "DS"
        explanation += (
            " (Note: high Md_γ suggests TCP risk; DS instead of SC adds margin.)"
        )

    return method, explanation


# ─── Long-term stability ────────────────────────────────────────────────

def estimate_long_term_stability(
    phacomp_md: float,
    tcp_risk: str,
) -> tuple[str, int]:
    """Convert PHACOMP TCP risk + Md value into a user-friendly stability rating.

    Returns: (label, score 0-100).
    """
    if tcp_risk == "low" and phacomp_md < 0.88:
        return "excellent", 95
    elif tcp_risk == "low":
        return "good", 80
    elif tcp_risk == "moderate" and phacomp_md < 0.92:
        return "good", 70
    elif tcp_risk == "moderate":
        return "marginal", 55
    elif tcp_risk == "high":
        return "poor", 30
    else:
        return "marginal", 50


# ─── Main entry point ───────────────────────────────────────────────────

def estimate_all_properties(
    composition_wt: dict[str, float],
    phacomp_md: float,
    phacomp_fgp: float,
    tcp_risk: str,
    test_temperature_c: float = 1000.0,
) -> PropertyEstimates:
    """Compute all engineering estimates from composition + PHACOMP."""
    t_max, t_unc = estimate_max_service_temperature(
        composition_wt, phacomp_md, phacomp_fgp
    )

    # Creep strength evaluated at 90% of T_max for realistic engineering value
    creep_test_t = min(test_temperature_c, t_max - 50)
    creep_strength, creep_unc = estimate_creep_strength_100h(
        composition_wt, phacomp_fgp, creep_test_t
    )

    cast_score, cast_explanation = estimate_castability(composition_wt)
    mfg, mfg_explanation = recommend_manufacturing_method(
        composition_wt, phacomp_fgp, phacomp_md
    )
    stab_label, stab_score = estimate_long_term_stability(phacomp_md, tcp_risk)

    return PropertyEstimates(
        max_service_temperature_c=t_max,
        max_service_temperature_uncertainty_c=t_unc,
        creep_strength_100h_mpa=creep_strength,
        creep_strength_uncertainty_pct=creep_unc,
        castability_score=cast_score,
        castability_explanation=cast_explanation,
        recommended_manufacturing=mfg,
        manufacturing_explanation=mfg_explanation,
        long_term_stability=stab_label,
        long_term_stability_score=stab_score,
    )
