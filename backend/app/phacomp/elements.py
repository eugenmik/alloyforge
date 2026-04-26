"""
Element parameter database for PHACOMP / New PHACOMP / d-electrons calculations.

References:
  - Boesch & Slaney (1964): original Nv-PHACOMP for σ-phase prediction
  - Morinaga, Yukawa, Adachi, Ezaki (1984): New PHACOMP using Md (d-orbital energy)
  - Morinaga (2001): updated Md/Bo parameters incl. Ru, Ir
  - Reed (2006): Table 7.1 for Ni-base parameters
  - Sims, Stoloff, Hagel (1987): Superalloys II - Nv values

Parameters per element (Ni-base γ matrix):
  Md  - d-orbital energy level (eV) - Morinaga New PHACOMP
  Bo  - bond order - d-electrons concept
  Nv  - electron vacancy number - classical PHACOMP

Critical thresholds (Reed 2006, Morinaga 2001):
  Md_γ < 0.93  →  TCP-free (high confidence for 1st/2nd gen alloys)
  Md_γ < 0.98  →  TCP-free (Ti/Ta-rich modern alloys, looser limit)
  Nv_γ < 2.45  →  σ-phase free (classical Boesch-Slaney)
  Nv_γ < 2.32  →  σ-free (conservative, modern Re-bearing alloys)

For Re/Ru-bearing 3rd/4th-generation alloys these thresholds become unreliable -
results must be verified with CALPHAD. See Reed 2006 ch 7, Hammerschmidt 2012.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Element:
    symbol: str
    name_en: str
    name_ru: str
    atomic_number: int
    atomic_mass: float
    density_g_cm3: float
    melting_point_c: float
    Md_Ni: float
    Bo_Ni: float
    Nv: float
    Md_Fe: float
    Bo_Fe: float
    is_gamma_former: bool
    is_gamma_prime_former: bool
    is_carbide_former: bool
    role: str
    notes: str

    def md(self, base: str = "Ni") -> float:
        return self.Md_Ni if base == "Ni" else self.Md_Fe

    def bo(self, base: str = "Ni") -> float:
        return self.Bo_Ni if base == "Ni" else self.Bo_Fe


def _parse_bool(s: str) -> bool:
    return str(s).strip() in ("1", "true", "True", "yes")


def load_elements(csv_path: str | Path) -> dict[str, Element]:
    """Load the elements PHACOMP parameter table from CSV."""
    elements: dict[str, Element] = {}
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sym = row["symbol"].strip()
            elements[sym] = Element(
                symbol=sym,
                name_en=row["name_en"],
                name_ru=row["name_ru"],
                atomic_number=int(row["atomic_number"]),
                atomic_mass=float(row["atomic_mass"]),
                density_g_cm3=float(row["density_g_cm3"]),
                melting_point_c=float(row["melting_point_c"]),
                Md_Ni=float(row["Md_Ni"] or 0),
                Bo_Ni=float(row["Bo_Ni"] or 0),
                Nv=float(row["Nv"] or 0),
                Md_Fe=float(row["Md_Fe"] or 0),
                Bo_Fe=float(row["Bo_Fe"] or 0),
                is_gamma_former=_parse_bool(row["is_gamma_former"]),
                is_gamma_prime_former=_parse_bool(row["is_gamma_prime_former"]),
                is_carbide_former=_parse_bool(row["is_carbide_former"]),
                role=row["role"],
                notes=row["notes"],
            )
    return elements


@dataclass
class Composition:
    """
    A multicomponent alloy composition.
    Internally stored as weight percent. Provides conversion to atomic fractions.
    """
    weight_percent: dict[str, float]  # element symbol → wt%
    base: str = "Ni"

    @classmethod
    def from_wt_dict(cls, wt: dict[str, float], base: str = "Ni") -> "Composition":
        # Normalize "bal" / negative / missing keys
        clean = {k: float(v) for k, v in wt.items() if v and float(v) > 0}
        return cls(weight_percent=clean, base=base)

    def with_base_filled(self, total: float = 100.0) -> "Composition":
        """If sum of components < total, fill the balance with the base element."""
        s = sum(self.weight_percent.values())
        if s < total - 0.01:
            new_wt = dict(self.weight_percent)
            new_wt[self.base] = new_wt.get(self.base, 0.0) + (total - s)
            return Composition(weight_percent=new_wt, base=self.base)
        return self

    def total_wt(self) -> float:
        return sum(self.weight_percent.values())

    def atomic_fractions(self, elements: dict[str, Element]) -> dict[str, float]:
        """Convert wt% to mole fractions using atomic masses."""
        moles: dict[str, float] = {}
        for sym, wt in self.weight_percent.items():
            if sym not in elements:
                raise ValueError(f"Unknown element symbol: {sym}")
            if wt <= 0:
                continue
            moles[sym] = wt / elements[sym].atomic_mass
        total = sum(moles.values())
        if total == 0:
            return {}
        return {sym: m / total for sym, m in moles.items()}

    def atomic_percent(self, elements: dict[str, Element]) -> dict[str, float]:
        return {sym: f * 100.0 for sym, f in self.atomic_fractions(elements).items()}


_DEFAULT_CSV = Path(__file__).resolve().parents[3] / "data" / "elements" / "elements_phacomp.csv"


def default_elements() -> dict[str, Element]:
    return load_elements(_DEFAULT_CSV)
