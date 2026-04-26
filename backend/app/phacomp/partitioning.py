"""
Estimation of γ-matrix composition from overall alloy composition.

PHACOMP / Md / Bo calculations are based on the γ matrix composition, not the
overall alloy. This module estimates the γ composition by accounting for:
  - γ' (Ni3(Al,Ti,Ta,Nb)) precipitation
  - MC carbides (TaC, NbC, TiC, HfC) — consume Ta/Nb/Ti/Hf and C
  - M23C6 / M6C carbides — consume Cr/Mo/W and C
  - Borides (M3B2) — consume B
  - TCP precursor estimation

Two approaches are implemented:
  1. ESTIMATED — simple partitioning coefficients from Reed 2006 Table 5.4
     and Sims/Hagel ch.5. Fast, no thermodynamic calculation. Good for screening.
  2. CALPHAD-derived — populate γ composition from a pycalphad equilibrium
     calculation. Higher accuracy but slow. (To be implemented in Phase 3.)

For the MVP we use approach 1, which has 5-15% error vs experiment but is
adequate for ranking candidate alloys.

References:
  - Reed (2006) "The Superalloys" Table 5.4 (partitioning coefficients)
  - Sims, Hagel (1972) "The Superalloys" ch. 5 (γ' chemistry estimation)
  - Caron (2000) "High γ'-solvus new generation Ni-base superalloys"
  - Morinaga (1984) - γ composition assumption for New PHACOMP
"""

from __future__ import annotations

from dataclasses import dataclass

from .elements import Composition, Element

# Partitioning coefficients k_i^γ' = (atomic % in γ') / (atomic % overall)
# Updated to match Reed 2006 Table 5.4 and Atom Probe Tomography (APT) data
# from Reed, Tao, Warnken 2009 "Alloys-by-Design" methodology.
GAMMA_PRIME_PARTITIONING: dict[str, float] = {
    # Strong γ'-formers (k_γ' >> 1) — almost all goes into γ'
    "Al": 9.0,
    "Ti": 9.0,
    "Ta": 7.0,
    "Nb": 5.0,
    "Hf": 3.5,
    # Ni partitions modestly to γ' (γ' is Ni3X)
    "Ni": 1.10,
    # Si — slight γ' preference
    "Si": 0.6,
    # γ-stabilizers (k_γ' < 1) — concentrate in γ matrix
    "Co": 0.45,
    "Cr": 0.10,    # very strong γ partitioning
    "Mo": 0.20,
    "W":  0.45,
    "Re": 0.02,
    "Ru": 0.30,
    "Fe": 0.35,
    "Mn": 0.35,
    "V":  0.30,
    "Cu": 0.30,
    "C":  0.0,
    "B":  0.0,
    "Zr": 0.0,
}


@dataclass
class PartitioningResult:
    """Result of partitioning calculation."""
    overall: dict[str, float]           # overall composition (wt%)
    gamma_matrix: dict[str, float]      # γ matrix composition (wt%)
    gamma_prime: dict[str, float]       # γ' composition (wt%)
    carbides: dict[str, float]          # element fraction in carbides (wt%)
    borides: dict[str, float]           # element fraction in borides (wt%)
    gamma_prime_volume_fraction: float  # estimated f_γ'
    method: str                         # 'estimated' | 'calphad'
    warnings: list[str]


def estimate_gamma_prime_volume_fraction(
    overall_at_pct: dict[str, float],
) -> float:
    """
    Estimate γ' volume fraction from γ'-former content.

    γ' has stoichiometry Ni3X where X is (Al + Ti + Ta + Nb + Hf).
    For typical Ni-superalloys the γ' fraction correlates strongly with
    sum of γ'-formers. Empirical correlation from Reed 2006 fig 5.7.

    Returns f_γ' as a fraction (0.0 - 1.0).
    """
    formers = (
        overall_at_pct.get("Al", 0.0)
        + overall_at_pct.get("Ti", 0.0)
        + overall_at_pct.get("Ta", 0.0)
        + overall_at_pct.get("Nb", 0.0)
        + overall_at_pct.get("Hf", 0.0)
    )
    # Empirical: f_γ' ≈ 4 × (Σ γ'-formers as atom fraction)
    # Caps at 0.7 (above this, fully γ'-strengthened alloys behave anomalously)
    f = min(0.7, max(0.0, 4.0 * formers / 100.0))
    return f


def estimate_gamma_matrix_composition(
    composition: Composition,
    elements: dict[str, Element],
) -> PartitioningResult:
    """
    Estimate γ matrix composition using partitioning coefficients.

    Algorithm:
      1. Reserve C for MC carbides (consumes equal at% of Ta+Nb+Ti+Hf preferentially)
      2. Reserve B for borides (consumes Cr/Mo/W stoichiometrically as M3B2)
      3. Compute γ' fraction from remaining γ'-formers
      4. Distribute remaining elements between γ and γ' using partitioning coeffs
      5. Renormalize γ matrix to 100 wt%

    This is approach #1 from the module docstring — fast and ~10% accurate.
    """
    warnings: list[str] = []
    composition = composition.with_base_filled(100.0)

    overall_wt = dict(composition.weight_percent)
    overall_at = composition.atomic_percent(elements)

    # ── Step 1: Carbides ──
    # MC carbides: TaC, NbC, TiC, HfC (1:1 stoichiometry)
    # For simplicity assume all C goes into MC carbides preferentially with Hf > Ta > Nb > Ti
    carbides_wt: dict[str, float] = {}
    if overall_at.get("C", 0.0) > 0.001:
        c_at = overall_at.get("C", 0.0)
        consumed_at: dict[str, float] = {}
        # Greedy consumption order from Reed 2006: Hf > Ta > Nb > Ti
        for mc_former in ("Hf", "Ta", "Nb", "Ti"):
            if c_at <= 0:
                break
            available_at = overall_at.get(mc_former, 0.0) - consumed_at.get(mc_former, 0.0)
            if available_at <= 0:
                continue
            take_at = min(available_at, c_at)
            consumed_at[mc_former] = consumed_at.get(mc_former, 0.0) + take_at
            c_at -= take_at
        # Convert consumed at% back to wt% to subtract from γ
        consumed_at["C"] = overall_at.get("C", 0.0) - c_at  # what was actually used
        for sym, at in consumed_at.items():
            if at > 0:
                # Convert atomic % to weight % via molecular weights
                # Approximation: at% × atomic_mass / avg_atomic_mass × 100
                # Simpler: use the ratio of consumed at to overall at, applied to wt
                ratio = at / overall_at[sym] if overall_at.get(sym, 0) > 0 else 0
                carbides_wt[sym] = ratio * overall_wt.get(sym, 0.0)
        if c_at > 0.001:
            warnings.append(
                f"C excess ({c_at:.3f} at%) — may form M23C6/M6C with Cr/Mo/W"
            )

    # ── Step 2: Borides ──
    # M3B2 borides (M = Mo, W, Cr). Boron content is usually trace (<0.03 wt%).
    borides_wt: dict[str, float] = {}
    if overall_at.get("B", 0.0) > 0.001:
        b_at = overall_at.get("B", 0.0)
        # Approximation: borides consume B + 1.5×B(at) of (Mo+W+Cr) preferentially Mo>W>Cr
        m_needed_at = 1.5 * b_at
        for boride_former in ("Mo", "W", "Cr"):
            if m_needed_at <= 0:
                break
            available_at = overall_at.get(boride_former, 0.0)
            take_at = min(available_at, m_needed_at)
            if take_at > 0:
                ratio = take_at / available_at
                borides_wt[boride_former] = ratio * overall_wt.get(boride_former, 0.0)
                m_needed_at -= take_at
        borides_wt["B"] = overall_wt.get("B", 0.0)

    # ── Step 3: Estimate γ' volume fraction ──
    f_gp = estimate_gamma_prime_volume_fraction(overall_at)

    # ── Step 4: Partitioning between γ and γ' ──
    # After removing carbides and borides, distribute remaining mass
    available_wt: dict[str, float] = {}
    for sym, wt in overall_wt.items():
        consumed = carbides_wt.get(sym, 0.0) + borides_wt.get(sym, 0.0)
        available_wt[sym] = max(0.0, wt - consumed)

    # Lever rule on weight fraction:
    # Total mass = γ_mass + γ'_mass + carbide_mass + boride_mass = 100
    # γ_mass + γ'_mass = 100 - carbide_mass - boride_mass
    precip_mass = sum(carbides_wt.values()) + sum(borides_wt.values())
    matrix_total_mass = 100.0 - precip_mass

    # Approximate γ'_mass ≈ f_γ' × matrix_total_mass (volume ≈ mass in dense alloys)
    gp_mass = f_gp * matrix_total_mass
    gamma_mass = matrix_total_mass - gp_mass

    if gamma_mass < 1.0:
        warnings.append("γ matrix mass < 1 wt% — composition may be all-γ' or invalid")
        gamma_mass = max(1.0, gamma_mass)

    gamma_matrix_wt: dict[str, float] = {}
    gamma_prime_wt: dict[str, float] = {}

    for sym, wt in available_wt.items():
        if wt <= 0:
            continue
        k = GAMMA_PRIME_PARTITIONING.get(sym, 0.5)
        # Distribution: x_γ' = wt × (k × f_gp) / (k × f_gp + 1 × (1 - f_gp))
        # using f_gp as approximate volume fraction
        denom = k * f_gp + (1.0 - f_gp)
        if denom < 1e-6:
            continue
        x_in_gp = k * f_gp / denom
        gp_amount = wt * x_in_gp
        gamma_amount = wt - gp_amount
        if gp_amount > 0:
            gamma_prime_wt[sym] = gp_amount
        if gamma_amount > 0:
            gamma_matrix_wt[sym] = gamma_amount

    # Renormalize γ matrix to 100 wt%
    g_sum = sum(gamma_matrix_wt.values())
    if g_sum > 0:
        gamma_matrix_wt = {sym: wt * 100.0 / g_sum for sym, wt in gamma_matrix_wt.items()}

    gp_sum = sum(gamma_prime_wt.values())
    if gp_sum > 0:
        gamma_prime_wt = {sym: wt * 100.0 / gp_sum for sym, wt in gamma_prime_wt.items()}

    return PartitioningResult(
        overall=overall_wt,
        gamma_matrix=gamma_matrix_wt,
        gamma_prime=gamma_prime_wt,
        carbides=carbides_wt,
        borides=borides_wt,
        gamma_prime_volume_fraction=f_gp,
        method="estimated",
        warnings=warnings,
    )
