"""Composition Checker page — live PHACOMP calculation as user edits composition."""

from __future__ import annotations

import asyncio

import httpx
from nicegui import ui

# Most-used elements for a composition input form, with sensible default ranges
ELEMENT_INPUTS = [
    # (symbol, label, default value (CMSX-4-ish), min, max, step)
    ("Cr", "Cr — Chromium",       6.5,  0.0, 30.0, 0.1),
    ("Co", "Co — Cobalt",         9.0,  0.0, 30.0, 0.1),
    ("Mo", "Mo — Molybdenum",     0.6,  0.0, 15.0, 0.05),
    ("W",  "W — Tungsten",        6.0,  0.0, 15.0, 0.1),
    ("Re", "Re — Rhenium",        3.0,  0.0,  7.0, 0.1),
    ("Ru", "Ru — Ruthenium",      0.0,  0.0,  6.0, 0.1),
    ("Ta", "Ta — Tantalum",       6.5,  0.0, 12.0, 0.1),
    ("Nb", "Nb — Niobium",        0.0,  0.0,  6.0, 0.05),
    ("Ti", "Ti — Titanium",       1.0,  0.0,  5.0, 0.05),
    ("Al", "Al — Aluminum",       5.6,  0.0,  7.0, 0.05),
    ("Hf", "Hf — Hafnium",        0.1,  0.0,  2.0, 0.01),
    ("Fe", "Fe — Iron",           0.0,  0.0, 50.0, 0.5),
    ("C",  "C — Carbon",          0.0,  0.0,  0.3, 0.005),
    ("B",  "B — Boron",           0.0,  0.0,  0.05, 0.001),
    ("Zr", "Zr — Zirconium",      0.0,  0.0,  0.2, 0.005),
]


def render(backend_url: str):
    inputs: dict[str, ui.number] = {}
    base_select: ui.select | None = None

    # ─── Layout ────────────────────────────────────────────────────────────
    with ui.row().classes("w-full no-wrap gap-4 p-4"):

        # ── Left column: composition inputs ──
        with ui.column().classes("w-1/3 min-w-[320px]"):
            ui.label("Composition (wt%)").classes("text-xl font-bold mb-2")
            ui.label(
                "Enter element weight percentages. Base element auto-fills the balance to 100 wt%."
            ).classes("text-sm text-slate-600 mb-3")

            with ui.row().classes("gap-2 items-center mb-2"):
                ui.label("Base element:").classes("text-sm")
                base_select = ui.select(
                    options=["Ni", "Co", "Fe"],
                    value="Ni",
                ).classes("w-24")

            with ui.column().classes("gap-1 max-h-[60vh] overflow-y-auto pr-2"):
                for sym, label, default, vmin, vmax, step in ELEMENT_INPUTS:
                    with ui.row().classes("items-center gap-2 w-full"):
                        ui.label(label).classes("w-44 text-xs font-mono")
                        inp = ui.number(
                            value=default,
                            min=vmin,
                            max=vmax,
                            step=step,
                            format="%.3f",
                        ).classes("w-28").props("dense outlined")
                        inputs[sym] = inp

            with ui.row().classes("gap-2 mt-3"):
                preset_btn = ui.button("Load CMSX-4 preset", icon="restart_alt")
                clear_btn = ui.button("Clear", icon="clear")

        # ── Right column: results ──
        with ui.column().classes("flex-1"):
            ui.label("PHACOMP Analysis").classes("text-xl font-bold mb-2")

            # Status row with key metrics
            metrics_row = ui.row().classes("gap-3 w-full")
            with metrics_row:
                md_card = _metric_card("Md_γ", "—", "(d-orbital energy)")
                bo_card = _metric_card("Bo_γ", "—", "(bond order)")
                nv_card = _metric_card("Nv_γ", "—", "(electron vacancy)")
                fgp_card = _metric_card("f_γ'", "—", "(γ' vol. fraction)")
                rho_card = _metric_card("ρ", "—", "(density g/cm³)")

            # Risk badges
            with ui.row().classes("gap-3 w-full mt-2"):
                tcp_badge = ui.badge("TCP risk: —", color="grey").classes("text-base p-2")
                sigma_badge = ui.badge("σ risk: —", color="grey").classes("text-base p-2")
                conf_badge = ui.badge("Confidence: —", color="grey").classes("text-base p-2")

            # Rationale
            ui.label("Rationale").classes("text-lg font-semibold mt-4")
            rationale_area = ui.column().classes(
                "w-full bg-slate-50 p-3 rounded border border-slate-200 min-h-[80px]"
            )
            with rationale_area:
                ui.label("(no calculation yet)").classes("text-sm text-slate-500 italic")

            # Detailed γ-matrix composition
            with ui.expansion("γ-matrix composition (wt%)", icon="analytics").classes("w-full mt-4"):
                gamma_table_container = ui.column().classes("w-full")

            with ui.expansion("γ' composition (wt%)", icon="grain").classes("w-full"):
                gp_table_container = ui.column().classes("w-full")

            # Spinner
            spinner = ui.spinner(size="lg").classes("absolute top-4 right-4")
            spinner.set_visibility(False)

    # ─── Live calculation logic ────────────────────────────────────────────
    last_calc_task: list[asyncio.Task | None] = [None]

    async def trigger_calculation():
        # Cancel any in-flight calc
        if last_calc_task[0] and not last_calc_task[0].done():
            last_calc_task[0].cancel()
        last_calc_task[0] = asyncio.create_task(do_calculation())

    async def do_calculation():
        try:
            await asyncio.sleep(0.3)  # debounce
            spinner.set_visibility(True)

            composition = {
                sym: float(inp.value or 0)
                for sym, inp in inputs.items()
                if inp.value and float(inp.value) > 0
            }
            base = base_select.value if base_select else "Ni"

            if not composition:
                _set_metric(md_card, "—")
                _set_metric(bo_card, "—")
                _set_metric(nv_card, "—")
                _set_metric(fgp_card, "—")
                _set_metric(rho_card, "—")
                return

            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.post(
                    f"{backend_url}/api/phacomp/check",
                    json={"composition_wt": composition, "base": base},
                )
                if r.status_code != 200:
                    ui.notify(f"Backend error: {r.status_code} {r.text[:200]}", type="negative")
                    return
                data = r.json()

            # Update metrics
            _set_metric(md_card, f"{data['md_gamma']:.4f}")
            _set_metric(bo_card, f"{data['bo_gamma']:.4f}")
            _set_metric(nv_card, f"{data['nv_gamma']:.3f}")
            _set_metric(fgp_card, f"{data['gamma_prime_volume_fraction']:.2f}")
            _set_metric(rho_card, f"{data['estimated_density_g_cm3']:.2f}")

            tcp_badge.text = f"TCP risk: {data['tcp_risk']}"
            tcp_badge.props(f"color={_risk_color(data['tcp_risk'])}")
            sigma_badge.text = f"σ risk: {data['sigma_risk']}"
            sigma_badge.props(f"color={_risk_color(data['sigma_risk'])}")
            conf_badge.text = f"Confidence: {data['confidence']}"
            conf_badge.props(f"color={_conf_color(data['confidence'])}")

            # Rationale
            rationale_area.clear()
            with rationale_area:
                for line in data.get("rationale", []):
                    ui.label(f"• {line}").classes("text-sm")
                if not data.get("rationale"):
                    ui.label("(empty)").classes("text-sm text-slate-500 italic")

            # γ matrix table
            gamma_table_container.clear()
            with gamma_table_container:
                _render_composition_table(data.get("gamma_matrix_wt", {}))

            # γ' table
            gp_table_container.clear()
            with gp_table_container:
                _render_composition_table(data.get("gamma_prime_wt", {}))

        except asyncio.CancelledError:
            pass
        except httpx.RequestError as e:
            ui.notify(f"Cannot reach backend at {backend_url}: {e}", type="warning")
        except Exception as e:
            ui.notify(f"Error: {type(e).__name__}: {e}", type="negative")
        finally:
            spinner.set_visibility(False)

    # Bind change handlers
    for inp in inputs.values():
        inp.on_value_change(lambda _: ui.timer(0.05, trigger_calculation, once=True))
    base_select.on_value_change(lambda _: ui.timer(0.05, trigger_calculation, once=True))

    # Preset and clear buttons
    def load_cmsx4():
        defaults = {sym: dval for sym, _, dval, *_ in ELEMENT_INPUTS}
        for sym, inp in inputs.items():
            inp.value = defaults.get(sym, 0.0)
        ui.timer(0.05, trigger_calculation, once=True)

    def clear_all():
        for inp in inputs.values():
            inp.value = 0.0

    preset_btn.on_click(load_cmsx4)
    clear_btn.on_click(clear_all)

    # Trigger initial calculation
    ui.timer(0.5, trigger_calculation, once=True)


# ─── Helpers ─────────────────────────────────────────────────────────────


def _metric_card(label: str, value: str, sub: str):
    with ui.card().classes("flex-1 min-w-[140px] items-center"):
        ui.label(label).classes("text-sm text-slate-500 font-mono")
        val_label = ui.label(value).classes("text-2xl font-bold")
        ui.label(sub).classes("text-xs text-slate-400")
    return val_label


def _set_metric(label_widget, value: str):
    label_widget.text = value


def _risk_color(risk: str) -> str:
    return {"low": "green", "moderate": "orange", "high": "red"}.get(risk, "grey")


def _conf_color(conf: str) -> str:
    return {"high": "green", "medium": "blue", "low": "orange"}.get(conf, "grey")


def _render_composition_table(comp: dict[str, float]):
    if not comp:
        ui.label("(empty)").classes("text-sm text-slate-500 italic")
        return
    rows = [{"element": sym, "wt_pct": f"{wt:.2f}"}
            for sym, wt in sorted(comp.items(), key=lambda x: -x[1])]
    ui.table(
        columns=[
            {"name": "element", "label": "Element", "field": "element", "align": "left"},
            {"name": "wt_pct",  "label": "wt%",     "field": "wt_pct",  "align": "right"},
        ],
        rows=rows,
        row_key="element",
    ).classes("w-full")
