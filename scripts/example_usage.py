"""
Quick example: score a candidate alloy composition.
Run this as: python scripts/example_usage.py
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.phacomp import Composition, calculate_phacomp, default_elements


def pretty_print(result, title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print('='*60)
    print(f"  Md_γ:                     {result.Md_gamma:.4f}")
    print(f"  Bo_γ:                     {result.Bo_gamma:.4f}")
    print(f"  Nv_γ:                     {result.Nv_gamma:.3f}")
    print(f"  TCP risk:                 {result.tcp_risk.value}")
    print(f"  σ-phase risk:             {result.sigma_risk.value}")
    print(f"  Confidence:               {result.confidence.value}")
    print(f"  Estimated f_γ':           {result.gamma_prime_volume_fraction:.2f}")
    print(f"  Estimated density:        {result.estimated_density_g_cm3:.2f} g/cm³")
    print(f"\n  γ-matrix composition (wt%):")
    for sym, wt in sorted(result.gamma_matrix_wt.items(), key=lambda x: -x[1])[:10]:
        if wt > 0.1:
            print(f"    {sym:<4s}  {wt:5.2f}")
    print(f"\n  Rationale:")
    for line in result.rationale:
        print(f"    • {line}")


def main():
    elements = default_elements()
    print(f"Loaded {len(elements)} element parameters\n")

    # Example 1: Reproduce CMSX-4 (a well-known 2nd-generation SC superalloy)
    cmsx4 = Composition.from_wt_dict({
        "Cr": 6.5, "Co": 9.0, "Mo": 0.6, "W": 6.0, "Re": 3.0,
        "Ta": 6.5, "Ti": 1.0, "Al": 5.6, "Hf": 0.1,
    }, base="Ni")
    result = calculate_phacomp(cmsx4, elements)
    pretty_print(result, "CMSX-4 (2nd-gen SC superalloy)")

    # Example 2: Hypothetical candidate — high Re, no Ru
    candidate = Composition.from_wt_dict({
        "Cr": 4.0, "Co": 10.0, "Mo": 1.0, "W": 5.0, "Re": 5.5,
        "Ta": 7.0, "Al": 6.0, "Hf": 0.1,
    }, base="Ni")
    result = calculate_phacomp(candidate, elements)
    pretty_print(result, "High-Re experimental candidate (no Ru)")

    # Example 3: Same candidate but with 3% Ru added (4th-gen approach)
    with_ru = Composition.from_wt_dict({
        "Cr": 4.0, "Co": 10.0, "Mo": 1.0, "W": 5.0, "Re": 5.5,
        "Ru": 3.0, "Ta": 7.0, "Al": 6.0, "Hf": 0.1,
    }, base="Ni")
    result = calculate_phacomp(with_ru, elements)
    pretty_print(result, "Same composition + 3% Ru (4th-gen)")

    # Example 4: Russian ЖС32 for comparison
    zhs32 = Composition.from_wt_dict({
        "Cr": 4.9, "Co": 9.0, "Mo": 1.1, "W": 8.5, "Re": 4.0,
        "Ta": 4.0, "Nb": 1.6, "Al": 5.9, "B": 0.015, "C": 0.15,
    }, base="Ni")
    result = calculate_phacomp(zhs32, elements)
    pretty_print(result, "ЖС32 (Russian 1st-gen SC)")


if __name__ == "__main__":
    main()
