"""CALPHAD service — wraps pycalphad with async-safe API.

pycalphad is single-threaded blocking. We run calculations in a thread
pool so they don't block the async FastAPI event loop. Results are
cached by composition+temperature hash to avoid recomputation.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

# pycalphad is heavy — only import what we need lazily to keep startup fast
warnings.filterwarnings("ignore", module="pycalphad")


logger = logging.getLogger("alloyforge.calphad")


# ─── Configuration ──────────────────────────────────────────────────────

import os

# Default TDB shipped with AlloyForge; can be overridden by ALLOYFORGE_TDB_PATH env var
_TDB_FROM_ENV = os.environ.get("ALLOYFORGE_TDB_PATH", "").strip()
DEFAULT_TDB_PATH = Path(_TDB_FROM_ENV) if _TDB_FROM_ENV else Path("/app/data/tdb/alloyforge_open_v1.tdb")

# Elements supported by the default TDB
# Default supported elements for the shipped TDB. If you load a richer TDB
# (e.g. MatCalc mc_ni), this gets dynamically overridden by what's actually
# in the loaded database — see _supported_elements_for_db() below.
SUPPORTED_ELEMENTS = ("NI", "AL", "CR", "CO", "MO", "W", "TI", "TA")


def _supported_elements_for_db() -> tuple[str, ...]:
    """Return the elements actually available in the currently loaded TDB.

    Falls back to SUPPORTED_ELEMENTS if loading fails.
    """
    try:
        db = _load_database(DEFAULT_TDB_PATH)
        in_db = tuple(
            e.upper() for e in db.elements
            if e not in ("VA", "/-")
        )
        return in_db if in_db else SUPPORTED_ELEMENTS
    except Exception:
        return SUPPORTED_ELEMENTS

# Phases we typically care about for Ni-base superalloys
DEFAULT_PHASES = ("LIQUID", "FCC_A1", "FCC_L12", "BCC_A2", "HCP_A3", "SIGMA", "MU_PHASE")

# Standard atomic masses (g/mol) for wt% → at% conversion
ATOMIC_MASSES = {
    "Ni": 58.69, "Al": 26.98, "Cr": 52.00, "Co": 58.93,
    "Mo": 95.94, "W": 183.85, "Ti": 47.87, "Ta": 180.95,
    "Re": 186.21, "Ru": 101.07, "Hf": 178.49, "Zr": 91.22,
    "B": 10.81, "C": 12.01, "Nb": 92.91, "V": 50.94,
    "Mn": 54.94, "Si": 28.09, "Fe": 55.85,
}


# Friendly phase labels for the UI
PHASE_LABELS = {
    "LIQUID": "Liquid",
    "FCC_A1": "γ matrix (Ni FCC)",
    "FCC_L12": "γ' Ni₃(Al,Ti,Ta)",
    "BCC_A2": "BCC (Cr/Mo-rich)",
    "HCP_A3": "HCP (Co-rich)",
    "SIGMA": "σ phase (TCP)",
    "MU_PHASE": "μ phase (TCP)",
    "P_PHASE": "P phase (TCP)",
}

PHASE_COLORS = {
    "LIQUID":   "#94a3b8",   # gray
    "FCC_A1":   "#3b82f6",   # blue (γ)
    "FCC_L12":  "#f59e0b",   # amber (γ')
    "BCC_A2":   "#10b981",   # green
    "HCP_A3":   "#8b5cf6",   # purple
    "SIGMA":    "#ef4444",   # red (TCP)
    "MU_PHASE": "#dc2626",   # dark red (TCP)
    "P_PHASE":  "#991b1b",   # darker red (TCP)
}


# ─── Result types ───────────────────────────────────────────────────────


@dataclass
class PhaseFraction:
    name: str
    label: str
    fraction_mol: float
    fraction_vol: float  # estimated from molar volumes
    color: str


@dataclass
class EquilibriumResult:
    temperature_c: float
    phases: list[PhaseFraction]
    composition_at: dict[str, float]
    composition_wt: dict[str, float]
    elapsed_ms: int
    warnings: list[str] = field(default_factory=list)
    excluded_elements: list[str] = field(default_factory=list)

    def to_dict(self):
        return {
            "temperature_c": self.temperature_c,
            "phases": [
                {
                    "name": p.name,
                    "label": p.label,
                    "fraction_mol": p.fraction_mol,
                    "fraction_vol": p.fraction_vol,
                    "color": p.color,
                }
                for p in self.phases
            ],
            "composition_at": self.composition_at,
            "composition_wt": self.composition_wt,
            "elapsed_ms": self.elapsed_ms,
            "warnings": self.warnings,
            "excluded_elements": self.excluded_elements,
        }


@dataclass
class PhaseDiagramPoint:
    temperature_c: float
    phases: dict[str, float]  # phase name → mol fraction


@dataclass
class PhaseDiagramResult:
    points: list[PhaseDiagramPoint]
    composition_wt: dict[str, float]
    t_min_c: float
    t_max_c: float
    excluded_elements: list[str]
    elapsed_ms: int

    def to_dict(self):
        return {
            "points": [
                {"temperature_c": p.temperature_c, "phases": p.phases}
                for p in self.points
            ],
            "composition_wt": self.composition_wt,
            "t_min_c": self.t_min_c,
            "t_max_c": self.t_max_c,
            "excluded_elements": self.excluded_elements,
            "elapsed_ms": self.elapsed_ms,
        }


# ─── Helpers ────────────────────────────────────────────────────────────


def wt_to_at(composition_wt: dict[str, float]) -> tuple[dict[str, float], list[str]]:
    """Convert wt% to atomic fraction. Returns (at_fractions, excluded).

    Elements not in the loaded TDB are dropped — they're listed in `excluded`.
    """
    excluded = []
    moles = {}
    supported = _supported_elements_for_db()
    for sym, wt in composition_wt.items():
        if sym.upper() not in supported:
            excluded.append(sym)
            continue
        if wt <= 0:
            continue
        mass = ATOMIC_MASSES.get(sym, ATOMIC_MASSES.get(sym.title()))
        if not mass:
            excluded.append(sym)
            continue
        moles[sym.upper()] = wt / mass
    total_moles = sum(moles.values())
    if total_moles <= 0:
        return {}, excluded
    return {k: v / total_moles for k, v in moles.items()}, excluded


def normalize_composition_wt(composition_wt: dict[str, float], base: str = "Ni") -> dict[str, float]:
    """Ensure wt% sums to 100, with `base` filling the balance."""
    total_others = sum(v for k, v in composition_wt.items() if k != base and v > 0)
    if total_others >= 100:
        # Renormalize
        result = {k: 100 * v / total_others for k, v in composition_wt.items() if v > 0}
        return result
    result = {k: v for k, v in composition_wt.items() if v > 0}
    result[base] = 100 - total_others
    return result


def composition_hash(composition_wt: dict, temperature_c: float) -> str:
    """Stable hash for caching: rounds to 0.01 wt% to avoid spurious cache misses."""
    normalized = {k: round(v, 2) for k, v in sorted(composition_wt.items()) if v > 0}
    payload = json.dumps({"comp": normalized, "T": round(temperature_c, 1)})
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


# ─── pycalphad operations ──────────────────────────────────────────────


_db_cache = {}
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="calphad")


def _load_database(tdb_path: Path):
    """Cache loaded Database object — parsing TDB is expensive."""
    key = str(tdb_path)
    if key not in _db_cache:
        from pycalphad import Database
        logger.info(f"Loading TDB: {tdb_path}")
        _db_cache[key] = Database(str(tdb_path))
    return _db_cache[key]


def _equilibrium_blocking(
    composition_wt: dict[str, float],
    temperature_c: float,
    base: str = "Ni",
    tdb_path: Optional[Path] = None,
) -> EquilibriumResult:
    """Run pycalphad equilibrium synchronously. Designed for thread executor."""
    from pycalphad import equilibrium, variables as v
    import time

    if tdb_path is None:
        tdb_path = DEFAULT_TDB_PATH

    t0 = time.time()

    composition_wt = normalize_composition_wt(composition_wt, base=base)
    at_fracs, excluded = wt_to_at(composition_wt)

    if not at_fracs or sum(at_fracs.values()) < 0.99:
        raise ValueError("Composition is empty or has too few supported elements")

    db = _load_database(tdb_path)

    # Determine which TDB elements we actually have non-zero amounts of
    # and include all of them in the calculation. Elements with 0 also
    # need to be in the components list if their phase contains them.
    components = list(at_fracs.keys()) + ["VA"]
    phases = list(DEFAULT_PHASES)

    T_kelvin = temperature_c + 273.15
    conds = {v.T: T_kelvin, v.P: 101325, v.N: 1.0}

    # Set up X(element) conditions for all but the base element.
    # The dependent element is determined automatically.
    base_upper = base.upper()
    if base_upper not in at_fracs:
        raise ValueError(f"Base element {base} not in composition")

    for el, x in at_fracs.items():
        if el == base_upper:
            continue
        conds[v.X(el)] = x

    res = equilibrium(db, components, phases, conds)

    # Extract phase fractions
    np_arr = np.asarray(res.NP.values).flatten()
    phase_arr = np.asarray(res.Phase.values).flatten()

    # Aggregate by phase name (some phases appear multiple times with
    # different compositions — sum them)
    phase_totals: dict[str, float] = {}
    for ph_name, np_val in zip(phase_arr, np_arr):
        if not ph_name or ph_name == "":
            continue
        if np.isnan(np_val) or np_val <= 1e-7:
            continue
        ph_str = str(ph_name)
        phase_totals[ph_str] = phase_totals.get(ph_str, 0.0) + float(np_val)

    # Convert to PhaseFraction objects (rough vol estimation = mol fraction
    # since most phases have similar molar volumes for Ni-base alloys)
    phases_out = []
    for ph_name, mol_frac in sorted(phase_totals.items(), key=lambda x: -x[1]):
        phases_out.append(PhaseFraction(
            name=ph_name,
            label=PHASE_LABELS.get(ph_name, ph_name),
            fraction_mol=mol_frac,
            fraction_vol=mol_frac,  # approximation
            color=PHASE_COLORS.get(ph_name, "#64748b"),
        ))

    elapsed_ms = int((time.time() - t0) * 1000)

    # Build composition dicts
    at_pct = {k: v_ * 100 for k, v_ in at_fracs.items()}

    warnings_list = []
    if excluded:
        warnings_list.append(
            f"Elements not in TDB and ignored: {', '.join(excluded)}. "
            "Results will not reflect their effects."
        )

    return EquilibriumResult(
        temperature_c=temperature_c,
        phases=phases_out,
        composition_at=at_pct,
        composition_wt=composition_wt,
        elapsed_ms=elapsed_ms,
        warnings=warnings_list,
        excluded_elements=excluded,
    )


def _phase_diagram_blocking(
    composition_wt: dict[str, float],
    t_min_c: float,
    t_max_c: float,
    n_points: int = 25,
    base: str = "Ni",
    tdb_path: Optional[Path] = None,
) -> PhaseDiagramResult:
    """Calculate phase fractions at a series of temperatures.

    Uses repeated equilibrium calculations. ~10-30s for 25 points on a 4-CPU VPS.
    """
    import time
    if tdb_path is None:
        tdb_path = DEFAULT_TDB_PATH
    t0 = time.time()

    temperatures = np.linspace(t_min_c, t_max_c, n_points)
    points = []
    excluded = []

    for i, T_c in enumerate(temperatures):
        try:
            eq = _equilibrium_blocking(
                composition_wt, float(T_c), base=base, tdb_path=tdb_path
            )
            phases_dict = {p.name: p.fraction_mol for p in eq.phases}
            points.append(PhaseDiagramPoint(
                temperature_c=float(T_c),
                phases=phases_dict,
            ))
            if i == 0:
                excluded = eq.excluded_elements
        except Exception as e:
            logger.warning(f"Equilibrium at {T_c}°C failed: {e}")
            points.append(PhaseDiagramPoint(temperature_c=float(T_c), phases={}))

    elapsed_ms = int((time.time() - t0) * 1000)

    return PhaseDiagramResult(
        points=points,
        composition_wt=normalize_composition_wt(composition_wt, base=base),
        t_min_c=t_min_c,
        t_max_c=t_max_c,
        excluded_elements=excluded,
        elapsed_ms=elapsed_ms,
    )


# ─── Async API ──────────────────────────────────────────────────────────


async def calculate_equilibrium(
    composition_wt: dict[str, float],
    temperature_c: float,
    base: str = "Ni",
) -> EquilibriumResult:
    """Async wrapper for equilibrium calculation."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        _executor,
        _equilibrium_blocking,
        composition_wt,
        temperature_c,
        base,
        DEFAULT_TDB_PATH,
    )


async def calculate_phase_diagram(
    composition_wt: dict[str, float],
    t_min_c: float = 600,
    t_max_c: float = 1500,
    n_points: int = 25,
    base: str = "Ni",
) -> PhaseDiagramResult:
    """Async wrapper for phase diagram calculation."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        _executor,
        _phase_diagram_blocking,
        composition_wt,
        t_min_c,
        t_max_c,
        n_points,
        base,
        DEFAULT_TDB_PATH,
    )


# ─── Pseudo-binary phase diagram ────────────────────────────────────────


@dataclass
class PseudoBinaryPoint:
    element_pct: float
    phases: dict[str, float]


@dataclass
class PseudoBinaryResult:
    """Phase fractions as one element's content varies, at fixed temperature."""
    points: list[PseudoBinaryPoint]
    varied_element: str
    base_composition_wt: dict[str, float]
    temperature_c: float
    pct_min: float
    pct_max: float
    excluded_elements: list[str]
    elapsed_ms: int

    def to_dict(self):
        return {
            "points": [
                {"element_pct": p.element_pct, "phases": p.phases}
                for p in self.points
            ],
            "varied_element": self.varied_element,
            "base_composition_wt": self.base_composition_wt,
            "temperature_c": self.temperature_c,
            "pct_min": self.pct_min,
            "pct_max": self.pct_max,
            "excluded_elements": self.excluded_elements,
            "elapsed_ms": self.elapsed_ms,
        }


def _pseudo_binary_blocking(
    base_composition_wt: dict[str, float],
    varied_element: str,
    pct_min: float,
    pct_max: float,
    temperature_c: float,
    n_points: int = 12,
    base: str = "Ni",
    tdb_path: Optional[Path] = None,
) -> PseudoBinaryResult:
    """Pseudo-binary section: vary one element while others scale proportionally."""
    import time
    if tdb_path is None:
        tdb_path = DEFAULT_TDB_PATH
    t0 = time.time()

    # The "rest" composition: everything except the varied element.
    # When varied_pct grows, we scale the other elements down proportionally
    # to maintain wt% sum = 100. The base element absorbs the change.
    rest = {k: v for k, v in base_composition_wt.items() if k != varied_element and v > 0}
    rest_total_orig = sum(rest.values())

    pcts = np.linspace(pct_min, pct_max, n_points)
    points = []
    excluded = []

    for i, pct in enumerate(pcts):
        # Build composition with this varied amount
        new_comp = dict(rest)
        new_comp[varied_element] = float(pct)
        # Renormalize others to fill the remainder, keeping their relative ratios
        # except for the base element which fills the balance
        new_comp = normalize_composition_wt(new_comp, base=base)

        try:
            eq = _equilibrium_blocking(
                new_comp, temperature_c, base=base, tdb_path=tdb_path
            )
            phases_dict = {p.name: p.fraction_mol for p in eq.phases}
            points.append(PseudoBinaryPoint(
                element_pct=float(pct),
                phases=phases_dict,
            ))
            if i == 0:
                excluded = eq.excluded_elements
        except Exception as e:
            logger.warning(f"Pseudo-binary at {varied_element}={pct}% failed: {e}")
            points.append(PseudoBinaryPoint(element_pct=float(pct), phases={}))

    elapsed_ms = int((time.time() - t0) * 1000)

    return PseudoBinaryResult(
        points=points,
        varied_element=varied_element,
        base_composition_wt=normalize_composition_wt(base_composition_wt, base=base),
        temperature_c=temperature_c,
        pct_min=pct_min,
        pct_max=pct_max,
        excluded_elements=excluded,
        elapsed_ms=elapsed_ms,
    )


async def calculate_pseudo_binary(
    base_composition_wt: dict[str, float],
    varied_element: str,
    pct_min: float,
    pct_max: float,
    temperature_c: float,
    n_points: int = 12,
    base: str = "Ni",
) -> PseudoBinaryResult:
    """Async wrapper for pseudo-binary diagram."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        _executor,
        _pseudo_binary_blocking,
        base_composition_wt,
        varied_element,
        pct_min,
        pct_max,
        temperature_c,
        n_points,
        base,
        DEFAULT_TDB_PATH,
    )


# ─── Solidus / liquidus auto-detection ─────────────────────────────────


@dataclass
class CharacteristicTemperatures:
    """Solidus, liquidus, γ' solvus auto-detected from a phase diagram."""
    solidus_c: Optional[float]
    liquidus_c: Optional[float]
    gamma_prime_solvus_c: Optional[float]
    elapsed_ms: int


async def find_characteristic_temperatures(
    composition_wt: dict[str, float],
    base: str = "Ni",
    t_min_c: float = 1000,
    t_max_c: float = 1500,
    n_points: int = 15,
) -> CharacteristicTemperatures:
    """Compute solidus/liquidus/γ' solvus from a phase diagram."""
    import time
    t0 = time.time()
    pd = await calculate_phase_diagram(
        composition_wt, t_min_c=t_min_c, t_max_c=t_max_c,
        n_points=n_points, base=base,
    )

    solidus = None
    liquidus = None
    gp_solvus = None

    for p in pd.points:
        if p.phases.get("LIQUID", 0) > 0.01 and solidus is None:
            solidus = p.temperature_c
        if p.phases.get("LIQUID", 0) > 0.99 and liquidus is None:
            liquidus = p.temperature_c

    # γ' solvus: where FCC_L12 drops to <1%
    for i in range(len(pd.points) - 1):
        fp_lo = pd.points[i].phases.get("FCC_L12", 0)
        fp_hi = pd.points[i + 1].phases.get("FCC_L12", 0)
        if fp_lo > 0.01 and fp_hi < 0.01:
            gp_solvus = pd.points[i + 1].temperature_c
            break

    elapsed_ms = int((time.time() - t0) * 1000)
    return CharacteristicTemperatures(
        solidus_c=solidus,
        liquidus_c=liquidus,
        gamma_prime_solvus_c=gp_solvus,
        elapsed_ms=elapsed_ms,
    )
