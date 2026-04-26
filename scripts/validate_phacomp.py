"""
Validate PHACOMP calculations against reference alloys.

Loads composition from data/seeds/reference_alloys.csv, runs PHACOMP,
prints Md_γ, Bo_γ, Nv_γ and TCP risk for each. Compares against published
values where available.
"""

import csv
import sys
from pathlib import Path

# Make backend importable when running as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.phacomp import (
    Composition,
    calculate_phacomp,
    default_elements,
)


# Published reference values from literature (Reed 2006, Morinaga 1984/2001).
# For sanity check only — not all alloys have published values, and methods
# differ slightly. Tolerance: ±0.02 eV is acceptable.
PUBLISHED_MD = {
    # alloy_designation: published_Md_gamma
    "CMSX-4": 0.945,       # Reed 2006 Table 7.2
    "CMSX-2": 0.929,       # Reed 2006
    "ReneN5": 0.953,       # Reed 2006
    "ReneN6": 0.987,       # Reed 2006 (3rd gen, exceeds standard limit)
    "PWA1480": 0.928,      # Morinaga 1992
    "PWA1484": 0.969,      # Reed 2006
    "MAR-M247": 0.926,     # Sims/Hagel 1972
    "IN718": 0.870,        # very low Md, no TCP
    "IN625": 0.865,
    "Waspaloy": 0.880,
}


def parse_composition_row(row: dict) -> Composition:
    """Convert a CSV row to a Composition object."""
    wt: dict[str, float] = {}
    # Element columns from the seed CSV
    elements_in_csv = [
        "Ni", "Co", "Cr", "Mo", "W", "Re", "Ru", "Ta", "Nb", "Ti",
        "Al", "Hf", "Zr", "B", "C", "V", "Mn", "Si", "Fe",
    ]
    for sym in elements_in_csv:
        v = row.get(sym, "").strip()
        if v == "bal" or v == "":
            continue
        try:
            f = float(v)
            if f > 0:
                wt[sym] = f
        except ValueError:
            pass

    # Determine base
    base = "Ni"
    if row.get("alloy_class", "").startswith("Co"):
        base = "Co"
    elif row.get("alloy_class", "").startswith("Fe"):
        base = "Fe"

    return Composition.from_wt_dict(wt, base=base)


def main():
    elements = default_elements()
    csv_path = Path(__file__).resolve().parents[1] / "data" / "seeds" / "reference_alloys.csv"

    print(f"Loaded {len(elements)} element parameters")
    print(f"Reading reference alloys from {csv_path}\n")

    print(f"{'Alloy':<14} {'Class':<12} {'Mfg':<8} {'f_γ′':>5} {'Md_γ':>8} {'Bo_γ':>7} "
          f"{'Nv_γ':>6} {'TCP':<10} {'σ':<10} {'Pub Md':>8} {'Δ':>6}")
    print("─" * 110)

    deviations = []

    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            designation = row["designation"]
            composition = parse_composition_row(row)

            try:
                result = calculate_phacomp(composition, elements)
            except Exception as e:
                print(f"{designation:<14} ERROR: {e}")
                continue

            pub_md = PUBLISHED_MD.get(designation, None)
            if pub_md is not None:
                delta = result.Md_gamma - pub_md
                pub_str = f"{pub_md:.3f}"
                delta_str = f"{delta:+.3f}"
                deviations.append((designation, delta))
            else:
                pub_str = "  —"
                delta_str = "    —"

            print(
                f"{designation:<14} "
                f"{row['alloy_class']:<12} "
                f"{row['manufacturing_method']:<8} "
                f"{result.gamma_prime_volume_fraction:>5.2f} "
                f"{result.Md_gamma:>8.4f} "
                f"{result.Bo_gamma:>7.4f} "
                f"{result.Nv_gamma:>6.3f} "
                f"{result.tcp_risk.value:<10} "
                f"{result.sigma_risk.value:<10} "
                f"{pub_str:>8} "
                f"{delta_str:>6}"
            )

    if deviations:
        print("\nValidation summary:")
        avg_abs = sum(abs(d) for _, d in deviations) / len(deviations)
        max_dev = max(deviations, key=lambda x: abs(x[1]))
        print(f"  Mean |Δ Md_γ| vs published: {avg_abs:.4f} eV ({len(deviations)} alloys)")
        print(f"  Worst deviation: {max_dev[0]} = {max_dev[1]:+.4f} eV")
        print(f"  Acceptable if mean < 0.020 eV (±2% relative)")


if __name__ == "__main__":
    main()
