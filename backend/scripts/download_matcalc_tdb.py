"""Download MatCalc open Ni-base superalloy TDB and verify pycalphad compatibility.

MatCalc maintains free thermodynamic databases under Open Database License:
  - mc_ni: Ni-base superalloys (Ni, Al, B, C, Co, Cr, Cu, Fe, Hf, La, Mn, Mo, N,
    Nb, O, Re, Ru, S, Si, Ta, Ti, V, W, Y, Zr) — covers Re, Ru, Hf, C, B etc.
  - mc_fe: Steels (Fe, Al, B, C, Co, Cr, Cu, H, Hf, La, Mn, Mo, N, Nb, Ni, O,
    P, Pd, S, Si, Ti, V, W, Y) — for Fe-base wrought heat-resistant alloys

The MatCalc TDB format is similar to but not identical to Thermo-Calc TDB
that pycalphad expects. This script:
  1. Downloads the TDB
  2. Tries to load with pycalphad
  3. Tries a simple equilibrium calculation
  4. Reports whether the file is usable as a drop-in replacement

Usage:
    docker exec alloyforge_backend python -m scripts.download_matcalc_tdb

This must be run on the VPS (not in development sandboxes), because matcalc.at
checks the User-Agent and Referer.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import urllib.request
import urllib.error

warnings.filterwarnings("ignore")


MATCALC_NI_URL = "https://www.matcalc.at/images/stories/Download/Database/mc_ni_v2.033.tdb"
MATCALC_FE_URL = "https://www.matcalc.at/images/stories/Download/Database/mc_fe_v2.060.tdb"

TDB_DIR = Path("/app/data/tdb")
NI_PATH = TDB_DIR / "mc_ni_v2.033.tdb"
FE_PATH = TDB_DIR / "mc_fe_v2.060.tdb"


def download(url: str, dest: Path) -> bool:
    """Download a file with browser-like headers. Returns True on success."""
    if dest.exists() and dest.stat().st_size > 100_000:
        print(f"  Already exists: {dest} ({dest.stat().st_size:,} bytes)")
        return True

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            ),
            "Referer": "https://www.matcalc.at/index.php/databases/open-databases",
            "Accept": "text/plain,application/octet-stream,*/*",
        },
    )
    try:
        print(f"  Downloading {url}...")
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if len(data) < 100_000:
            print(f"  Suspicious size {len(data)} bytes — likely error page")
            print(f"  First 200 bytes: {data[:200]!r}")
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"  Saved: {dest} ({len(data):,} bytes)")
        return True
    except urllib.error.HTTPError as e:
        print(f"  HTTP {e.code}: {e.reason}")
        return False
    except Exception as e:
        print(f"  Failed: {type(e).__name__}: {e}")
        return False


def try_load(path: Path) -> tuple[bool, str]:
    """Try loading the TDB with pycalphad. Returns (success, info_string)."""
    try:
        from pycalphad import Database
    except ImportError:
        return False, "pycalphad not installed"

    try:
        db = Database(str(path))
        elements = sorted(e for e in db.elements if e not in ("VA", "/-"))
        phases = sorted(db.phases.keys())
        return True, f"Loaded OK: {len(elements)} elements, {len(phases)} phases"
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def try_equilibrium(path: Path) -> tuple[bool, str]:
    """Try a simple equilibrium calculation."""
    try:
        from pycalphad import Database, equilibrium, variables as v

        db = Database(str(path))
        elements_in_db = sorted(e for e in db.elements if e not in ("VA", "/-"))

        # Pick a simple subset that should always work — Ni-Cr-Al if available
        comps = []
        for required in ("NI", "AL", "CR"):
            if required in elements_in_db:
                comps.append(required)
        if "VA" in db.elements:
            comps.append("VA")

        if len(comps) < 3:
            return False, f"Insufficient elements (need Ni, Cr, Al; have {comps})"

        # Try to find FCC phase
        phase_candidates = [
            p for p in db.phases.keys()
            if p in ("FCC_A1", "FCC", "L12_FCC") or p.startswith("FCC")
        ]
        if not phase_candidates:
            return False, f"No FCC-like phase found"

        # Run a trivial equilibrium
        import time
        t0 = time.time()
        res = equilibrium(
            db, comps, phase_candidates[:2],
            {v.X("CR"): 0.1, v.X("AL"): 0.05, v.T: 1273, v.P: 101325, v.N: 1.0},
        )
        elapsed = time.time() - t0
        return True, f"Equilibrium OK in {elapsed:.1f}s, {len(phase_candidates)} phases tried"

    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"


def main():
    print("=== MatCalc TDB downloader and validator ===\n")
    print(f"Target directory: {TDB_DIR}\n")

    results = {}

    print("1. mc_ni (Ni-base superalloys)")
    if download(MATCALC_NI_URL, NI_PATH):
        ok, info = try_load(NI_PATH)
        print(f"   Load: {'OK' if ok else 'FAIL'} — {info}")
        results["mc_ni_load"] = ok
        if ok:
            ok2, info2 = try_equilibrium(NI_PATH)
            print(f"   Equilibrium: {'OK' if ok2 else 'FAIL'} — {info2}")
            results["mc_ni_eq"] = ok2

    print()
    print("2. mc_fe (Fe-base steels)")
    if download(MATCALC_FE_URL, FE_PATH):
        ok, info = try_load(FE_PATH)
        print(f"   Load: {'OK' if ok else 'FAIL'} — {info}")
        results["mc_fe_load"] = ok
        if ok:
            ok2, info2 = try_equilibrium(FE_PATH)
            print(f"   Equilibrium: {'OK' if ok2 else 'FAIL'} — {info2}")
            results["mc_fe_eq"] = ok2

    print()
    print("=== Summary ===")
    if results.get("mc_ni_eq"):
        print("✓ mc_ni: ready to use as TDB")
        print("  Set in .env:  ALLOYFORGE_TDB_PATH=/app/data/tdb/mc_ni_v2.033.tdb")
    elif results.get("mc_ni_load"):
        print("⚠ mc_ni loads but equilibrium failed.")
        print("  May need debugging. Try smaller phase subset or different elements.")
    else:
        print("✗ mc_ni: not usable. Stick with alloyforge_open_v1.tdb.")

    if results.get("mc_fe_eq"):
        print("✓ mc_fe: ready to use for Fe-based wrought alloys")
    elif results.get("mc_fe_load"):
        print("⚠ mc_fe loads but equilibrium failed.")
    else:
        print("✗ mc_fe: not usable.")

    sys.exit(0 if any(results.values()) else 1)


if __name__ == "__main__":
    main()
