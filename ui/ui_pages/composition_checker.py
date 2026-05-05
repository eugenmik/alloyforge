"""Composition Checker — live PHACOMP + property estimates + save to DB."""

from __future__ import annotations

import asyncio

import httpx
from ui_pages._http import authed_client
from nicegui import ui


# Elements grouped by importance in heat-resistant alloy design.
# PRIMARY: forms γ' or γ matrix backbone, defines mechanical properties
# SECONDARY: micro-additions, refining elements, and contaminants to control

PRIMARY_ELEMENTS = [
    # (symbol, name, default value (CMSX-4-ish), min, max, step)
    ("Ni", "Nickel",      0.0,  0.0, 95.0, 0.5),
    ("Cr", "Chromium",    6.5,  0.0, 30.0, 0.1),
    ("Co", "Cobalt",      9.0,  0.0, 30.0, 0.1),
    ("Mo", "Molybdenum",  0.6,  0.0, 15.0, 0.05),
    ("W",  "Tungsten",    6.0,  0.0, 15.0, 0.1),
    ("Re", "Rhenium",     3.0,  0.0,  7.0, 0.1),
    ("Ru", "Ruthenium",   0.0,  0.0,  6.0, 0.1),
    ("Ta", "Tantalum",    6.5,  0.0, 12.0, 0.1),
    ("Nb", "Niobium",     0.0,  0.0,  6.0, 0.05),
    ("Ti", "Titanium",    1.0,  0.0,  5.0, 0.05),
    ("Al", "Aluminum",    5.6,  0.0,  7.0, 0.05),
    ("Fe", "Iron",        0.0,  0.0, 95.0, 0.5),
]

SECONDARY_ELEMENTS = [
    ("Hf", "Hafnium",     0.1,  0.0,  2.0,  0.01),
    ("V",  "Vanadium",    0.0,  0.0,  3.0,  0.05),
    ("C",  "Carbon",      0.0,  0.0,  0.3,  0.005),
    ("B",  "Boron",       0.0,  0.0,  0.05, 0.001),
    ("Zr", "Zirconium",   0.0,  0.0,  0.2,  0.005),
    ("Si", "Silicon",     0.0,  0.0,  3.0,  0.01),
    ("Mn", "Manganese",   0.0,  0.0,  3.0,  0.01),
]

# Combined for backward compatibility and iteration
ELEMENT_INPUTS = PRIMARY_ELEMENTS + SECONDARY_ELEMENTS


# Last result, kept in closure scope for the Save dialog
_last_result_state = {"composition": None, "phacomp": None, "base": "Ni"}


def render(backend_url: str):
    inputs: dict[str, ui.number] = {}
    input_rows: dict[str, ui.row] = {}
    base_select: ui.select | None = None

    with ui.column().classes("w-full q-pa-md"):
        ui.label("Composition Checker").classes("text-2xl text-weight-bold")
        ui.label(
            "Enter element weight percentages. Base element auto-fills the balance to 100 wt%. "
            "All metrics update automatically."
        ).classes("text-sm text-slate-600 q-mb-md")

        with ui.row().classes("w-full q-col-gutter-md").style("flex-wrap: wrap"):

            # ── Composition input column ─────────────────────────────────
            with ui.column().classes("col-12 col-lg-5 q-mb-md"):
                with ui.card().classes("w-full"):
                    ui.label("Composition (wt%)").classes("text-base text-weight-bold q-mb-sm")

                    with ui.row().classes("items-center q-mb-sm"):
                        ui.label("Base element:").classes("text-sm")
                        base_select = ui.select(
                            options=["Ni", "Co", "Fe"],
                            value="Ni",
                        ).classes("col-2").props("dense outlined")

                    with ui.column().classes("w-full q-gutter-xs"):

                        with ui.row().classes("items-center q-mt-sm q-mb-sm"):
                            ui.icon("star", size="1.1em").classes("text-blue-700")
                            ui.label("Main alloying elements").classes(
                                "text-sm text-weight-bold text-blue-700 q-ml-xs"
                            )
                        for sym, name, default, vmin, vmax, step in PRIMARY_ELEMENTS:
                            row = ui.row().classes("items-center w-full no-wrap")
                            with row:
                                with ui.row().classes("col-5 items-baseline no-wrap q-gutter-xs"):
                                    ui.html(
                                        f"<span style='font-weight:800;font-family:monospace;"
                                        f"font-size:1.0em;color:#1e40af'>{sym}</span>"
                                    )
                                    ui.label(name).classes("text-xs text-slate-600")
                                inp = ui.number(
                                    value=default,
                                    min=vmin,
                                    max=vmax,
                                    step=step,
                                    format="%.3f",
                                ).classes("col-grow").props("dense outlined")
                                inputs[sym] = inp
                                input_rows[sym] = row

                        ui.separator().classes("q-my-md")
                        with ui.row().classes("items-center q-mb-sm"):
                            ui.icon("tune", size="1.1em").classes("text-slate-500")
                            ui.label("Secondary / micro-additions").classes(
                                "text-sm text-weight-bold text-slate-600 q-ml-xs"
                            )
                        ui.label(
                            "Hf, B, Zr improve grain boundaries (DS/EQ); "
                            "C forms carbides; Si, Mn typical in Russian wrought alloys."
                        ).classes("text-xs text-slate-500 q-mb-sm")
                        for sym, name, default, vmin, vmax, step in SECONDARY_ELEMENTS:
                            row = ui.row().classes("items-center w-full no-wrap")
                            with row:
                                with ui.row().classes("col-5 items-baseline no-wrap q-gutter-xs"):
                                    ui.html(
                                        f"<span style='font-weight:800;font-family:monospace;"
                                        f"font-size:1.0em;color:#475569'>{sym}</span>"
                                    )
                                    ui.label(name).classes("text-xs text-slate-500")
                                inp = ui.number(
                                    value=default,
                                    min=vmin,
                                    max=vmax,
                                    step=step,
                                    format="%.3f",
                                ).classes("col-grow").props("dense outlined")
                                inputs[sym] = inp
                                input_rows[sym] = row

                    with ui.row().classes("q-gutter-sm q-mt-md"):
                        preset_btn = ui.button("CMSX-4 preset", icon="restart_alt") \
                            .props("dense outline")
                        clear_btn = ui.button("Clear", icon="clear").props("dense outline")
                        save_btn = ui.button(
                            "Save as new alloy", icon="save"
                        ).props("color=primary dense")
                        calphad_btn = ui.button(
                            "Compare with CALPHAD", icon="biotech"
                        ).props("color=secondary dense outline")

            # ── Results column ───────────────────────────────────────────
            with ui.column().classes("col-12 col-lg-7"):

                # Loading indicator row
                with ui.row().classes("items-center q-mb-sm"):
                    spinner = ui.spinner(size="md")
                    spinner.set_visibility(False)
                    spinner_label = ui.label("Calculating...").classes("text-xs text-slate-500")
                    spinner_label.set_visibility(False)

                # Engineering property estimates panel
                with ui.card().classes("w-full bg-blue-50 q-mb-md"):
                    with ui.row().classes("items-center q-mb-sm"):
                        ui.icon("engineering", size="1.5em").classes("text-blue-700")
                        ui.label("Engineering Property Estimates").classes(
                            "text-base text-weight-bold q-ml-sm"
                        )
                    ui.label(
                        "Regression-based estimates from composition + microstructure model. "
                        "Use as preliminary screening, not as final design values."
                    ).classes("text-xs text-slate-600 q-mb-sm")

                    # Top row: T_max + creep strength
                    with ui.row().classes("w-full q-col-gutter-sm"):
                        with ui.column().classes("col-12 col-sm-6"):
                            with ui.card().classes("w-full bg-white"):
                                ui.label("Max service temperature").classes(
                                    "text-xs text-slate-500 text-uppercase"
                                )
                                tmax_value = ui.label("—").classes(
                                    "text-2xl text-weight-bold"
                                )
                                tmax_uncertainty = ui.label("").classes(
                                    "text-xs text-slate-500"
                                )

                        with ui.column().classes("col-12 col-sm-6"):
                            with ui.card().classes("w-full bg-white"):
                                ui.label("Creep strength σ_100h").classes(
                                    "text-xs text-slate-500 text-uppercase"
                                )
                                creep_value = ui.label("—").classes(
                                    "text-2xl text-weight-bold"
                                )
                                creep_uncertainty = ui.label("").classes(
                                    "text-xs text-slate-500"
                                )

                    # Mid row: castability + manufacturing
                    with ui.row().classes("w-full q-col-gutter-sm q-mt-sm"):
                        with ui.column().classes("col-12 col-sm-6"):
                            with ui.card().classes("w-full bg-white"):
                                ui.label("Castability").classes(
                                    "text-xs text-slate-500 text-uppercase"
                                )
                                cast_value = ui.label("—").classes("text-2xl text-weight-bold")
                                cast_explanation = ui.label("").classes(
                                    "text-xs text-slate-600"
                                ).style("white-space: normal")

                        with ui.column().classes("col-12 col-sm-6"):
                            with ui.card().classes("w-full bg-white"):
                                ui.label("Recommended manufacturing").classes(
                                    "text-xs text-slate-500 text-uppercase"
                                )
                                mfg_value = ui.label("—").classes("text-2xl text-weight-bold")
                                mfg_explanation = ui.label("").classes(
                                    "text-xs text-slate-600"
                                ).style("white-space: normal")

                    # Bottom: long-term stability bar
                    ui.label("Long-term stability (TCP-phase resistance)").classes(
                        "text-xs text-slate-500 text-uppercase q-mt-sm"
                    )
                    with ui.row().classes("items-center w-full"):
                        stab_bar = ui.linear_progress(value=0.5, show_value=False).classes(
                            "col-grow q-mr-sm"
                        )
                        stab_label = ui.label("—").classes("text-base text-weight-medium col-3")

                # PHACOMP raw values panel — secondary
                with ui.expansion(
                    "Detailed PHACOMP values (advanced)", icon="analytics"
                ).classes("w-full"):
                    with ui.card().classes("w-full"):
                        with ui.row().classes("w-full q-col-gutter-sm"):
                            md_card = _metric_card("Md_γ", "—", "d-orbital energy")
                            bo_card = _metric_card("Bo_γ", "—", "bond order")
                            nv_card = _metric_card("Nv_γ", "—", "electron vacancy")
                        with ui.row().classes("w-full q-col-gutter-sm q-mt-sm"):
                            fgp_card = _metric_card("f_γ'", "—", "γ' fraction")
                            rho_card = _metric_card("ρ", "—", "density g/cm³")

                        ui.label("Rationale").classes("text-sm text-weight-bold q-mt-md")
                        rationale_area = ui.column().classes(
                            "w-full bg-slate-50 q-pa-sm rounded-borders"
                        ).style("min-height: 60px")
                        with rationale_area:
                            ui.label("(no calculation yet)").classes(
                                "text-sm text-slate-500"
                            ).style("font-style: italic")

                with ui.expansion(
                    "γ-matrix composition", icon="grain"
                ).classes("w-full"):
                    gamma_table_container = ui.column().classes("w-full")

                with ui.expansion(
                    "γ' composition", icon="grain"
                ).classes("w-full"):
                    gp_table_container = ui.column().classes("w-full")

    # ─── Save dialog ───────────────────────────────────────────────────
    save_dialog = ui.dialog()
    with save_dialog, ui.card().classes("q-pa-md"):
        ui.label("Save composition as new alloy").classes(
            "text-lg text-weight-bold q-mb-sm"
        )
        ui.label(
            "Save the current composition to your alloy database. "
            "It will be marked as a custom user-created alloy."
        ).classes("text-sm text-slate-600 q-mb-md")

        designation_input = ui.input(
            label="Alloy designation (name)",
            placeholder="e.g. MyAlloy-1, ExperimentalRe5, ...",
        ).classes("w-full").props("outlined autofocus")

        notes_input = ui.textarea(
            label="Notes (optional)",
            placeholder="Purpose, target application, source of inspiration...",
        ).classes("w-full q-mt-sm").props("outlined rows=3")

        author_input = ui.input(
            label="Created by (optional)",
            placeholder="Your name or initials",
        ).classes("w-full q-mt-sm").props("outlined")

        with ui.row().classes("q-gutter-sm q-mt-md justify-end"):
            ui.button("Cancel", on_click=save_dialog.close).props("flat")
            confirm_save_btn = ui.button("Save").props("color=primary")

    # ─── Live calculation logic ────────────────────────────────────────
    last_calc_task: list[asyncio.Task | None] = [None]

    async def trigger_calculation():
        if last_calc_task[0] and not last_calc_task[0].done():
            last_calc_task[0].cancel()
        last_calc_task[0] = asyncio.create_task(do_calculation())

    async def do_calculation():
        try:
            await asyncio.sleep(0.3)
            spinner.set_visibility(True)
            spinner_label.set_visibility(True)

            composition = {
                sym: float(inp.value or 0)
                for sym, inp in inputs.items()
                if inp.value and float(inp.value) > 0
            }
            base = base_select.value if base_select else "Ni"

            if not composition:
                _clear_metrics()
                return

            async with authed_client(timeout=30) as client:
                r = await client.post(
                    f"{backend_url}/api/phacomp/check",
                    json={"composition_wt": composition, "base": base},
                )
                if r.status_code != 200:
                    ui.notify(f"Backend error: {r.status_code}", type="negative")
                    return
                data = r.json()

            # Save state for the save dialog
            _last_result_state["composition"] = composition
            _last_result_state["phacomp"] = data
            _last_result_state["base"] = base

            # Property estimates — main user-facing block
            props = data.get("properties", {})
            if props:
                tmax_value.text = f"{props['max_service_temperature_c']:.0f} °C"
                tmax_uncertainty.text = (
                    f"±{props['max_service_temperature_uncertainty_c']:.0f} °C "
                    "(regression estimate)"
                )
                if props.get("creep_strength_100h_mpa"):
                    creep_value.text = f"{props['creep_strength_100h_mpa']:.0f} MPa"
                    creep_uncertainty.text = (
                        f"±{props['creep_strength_uncertainty_pct']:.0f}% "
                        f"at {min(1000, props['max_service_temperature_c'] - 50):.0f}°C"
                    )
                else:
                    creep_value.text = "—"
                    creep_uncertainty.text = ""

                cast_value.text = f"{props['castability_score']} / 5"
                cast_explanation.text = props.get("castability_explanation", "")

                mfg_value.text = props["recommended_manufacturing"]
                mfg_explanation.text = props.get("manufacturing_explanation", "")[:200]

                stab_bar.value = props["long_term_stability_score"] / 100
                stab_label.text = props["long_term_stability"]
                stab_color = {
                    "excellent": "positive",
                    "good": "positive",
                    "marginal": "warning",
                    "poor": "negative",
                }.get(props["long_term_stability"], "primary")
                stab_bar.props(f"color={stab_color}")

            # Detailed PHACOMP values
            _set_metric(md_card, f"{data['md_gamma']:.4f}")
            _set_metric(bo_card, f"{data['bo_gamma']:.4f}")
            _set_metric(nv_card, f"{data['nv_gamma']:.3f}")
            _set_metric(fgp_card, f"{data['gamma_prime_volume_fraction']:.2f}")
            _set_metric(rho_card, f"{data['estimated_density_g_cm3']:.2f}")

            rationale_area.clear()
            with rationale_area:
                rationale = data.get("rationale", [])
                if rationale:
                    for line in rationale:
                        ui.label(f"·  {line}").classes("text-sm")
                else:
                    ui.label("(empty)").classes("text-sm text-slate-500").style(
                        "font-style: italic"
                    )

            gamma_table_container.clear()
            with gamma_table_container:
                _render_composition_table(data.get("gamma_matrix_wt", {}))

            gp_table_container.clear()
            with gp_table_container:
                _render_composition_table(data.get("gamma_prime_wt", {}))

        except asyncio.CancelledError:
            pass
        except httpx.RequestError as e:
            ui.notify(f"Cannot reach backend: {e}", type="warning")
        except Exception as e:
            ui.notify(f"Error: {type(e).__name__}: {e}", type="negative")
        finally:
            spinner.set_visibility(False)
            spinner_label.set_visibility(False)

    def _clear_metrics():
        for w in [tmax_value, creep_value, cast_value, mfg_value, stab_label,
                  md_card, bo_card, nv_card, fgp_card, rho_card]:
            _set_metric(w, "—")
        tmax_uncertainty.text = ""
        creep_uncertainty.text = ""
        cast_explanation.text = ""
        mfg_explanation.text = ""
        stab_bar.value = 0

    # Bind change handlers
    for inp in inputs.values():
        inp.on_value_change(lambda _: ui.timer(0.05, trigger_calculation, once=True))

    def update_base_visibility():
        """Hide the input row of the currently-selected base element."""
        base = base_select.value if base_select else "Ni"
        for sym, row in input_rows.items():
            row.set_visibility(sym != base)
        # Also zero out the previously-base element so it doesn't pollute the calc
        if base in inputs:
            inputs[base].value = 0.0

    base_select.on_value_change(
        lambda _: (update_base_visibility(), ui.timer(0.05, trigger_calculation, once=True))
    )

    # Apply initial visibility (hides Ni since it's the default base)
    update_base_visibility()

    def load_cmsx4():
        defaults = {sym: dval for sym, _, dval, *_ in ELEMENT_INPUTS}
        for sym, inp in inputs.items():
            inp.value = defaults.get(sym, 0.0)
        ui.timer(0.05, trigger_calculation, once=True)

    def clear_all():
        for inp in inputs.values():
            inp.value = 0.0

    def open_save_dialog():
        if not _last_result_state["composition"]:
            ui.notify("Please enter a composition first", type="warning")
            return
        designation_input.value = ""
        notes_input.value = ""
        save_dialog.open()

    async def do_save():
        designation = (designation_input.value or "").strip()
        if not designation:
            ui.notify("Please provide a name for the alloy", type="warning")
            return

        composition = _last_result_state["composition"]
        if not composition:
            ui.notify("No composition to save", type="warning")
            return

        try:
            async with authed_client(timeout=30) as client:
                r = await client.post(
                    f"{backend_url}/api/alloys/custom",
                    json={
                        "designation": designation,
                        "composition_wt": composition,
                        "base": _last_result_state["base"],
                        "notes": notes_input.value or None,
                        "created_by_user": author_input.value or None,
                    },
                )
                if r.status_code == 409:
                    ui.notify(
                        f"An alloy named '{designation}' already exists. Pick another name.",
                        type="warning",
                    )
                    return
                if r.status_code != 200:
                    ui.notify(
                        f"Failed to save: {r.status_code} {r.text[:200]}",
                        type="negative",
                    )
                    return
                data = r.json()
                ui.notify(
                    f"Alloy '{data['designation']}' saved (id={data['id']}). "
                    "View it on the Alloy Database page.",
                    type="positive",
                    timeout=5000,
                )
                save_dialog.close()
        except Exception as e:
            ui.notify(f"Error saving: {type(e).__name__}: {e}", type="negative")

    preset_btn.on_click(load_cmsx4)
    clear_btn.on_click(clear_all)
    save_btn.on_click(open_save_dialog)
    confirm_save_btn.on_click(do_save)

    # CALPHAD comparison dialog
    calphad_dialog = ui.dialog()
    with calphad_dialog, ui.card().classes("q-pa-md").style("max-width: 800px"):
        ui.label("PHACOMP vs CALPHAD comparison").classes(
            "text-lg text-weight-bold q-mb-sm"
        )
        calphad_compare_results = ui.element("div").classes("w-full")
        with ui.row().classes("justify-end q-mt-md"):
            ui.button("Close", on_click=calphad_dialog.close).props("flat")

    async def open_calphad_compare():
        composition = {sym: float(inp.value or 0) for sym, inp in inputs.items()
                       if (inp.value or 0) > 0}
        if not composition:
            ui.notify("Enter composition first", type="warning")
            return

        calphad_compare_results.clear()
        with calphad_compare_results:
            ui.label("Computing CALPHAD equilibrium at 1100°C...").classes(
                "text-sm text-slate-500"
            )
            spinner_compare = ui.spinner(size="md")
        calphad_dialog.open()

        try:
            async with authed_client(timeout=60) as client:
                r = await client.post(
                    f"{backend_url}/api/calphad/equilibrium",
                    json={"composition_wt": composition,
                          "temperature_c": 1100,
                          "base": base_select.value},
                )
                if r.status_code != 200:
                    calphad_compare_results.clear()
                    with calphad_compare_results:
                        ui.label(f"CALPHAD error: {r.text[:300]}").classes("text-red-500")
                    return
                data = r.json()
        except Exception as e:
            calphad_compare_results.clear()
            with calphad_compare_results:
                ui.label(f"CALPHAD error: {e}").classes("text-red-500")
            return

        # Read PHACOMP values from current state (may not be present)
        last = _last_result_state.get("phacomp")
        phacomp_md = last.get("md_gamma") if last else None
        phacomp_fgp = last.get("gamma_prime_volume_fraction") if last else None
        phacomp_tcp_risk = last.get("tcp_risk", "unknown") if last else "unknown"

        # Extract CALPHAD values
        phases = data.get("phases", [])
        calphad_fgp = next(
            (p["fraction_mol"] for p in phases if p["name"] == "FCC_L12"), 0
        )
        calphad_sigma = next(
            (p["fraction_mol"] for p in phases if p["name"] == "SIGMA"), 0
        )
        calphad_mu = next(
            (p["fraction_mol"] for p in phases if p["name"] == "MU_PHASE"), 0
        )
        calphad_tcp = calphad_sigma + calphad_mu

        if calphad_tcp > 0.005:
            calphad_tcp_label = "high (TCP detected)"
        elif calphad_tcp > 0.0005:
            calphad_tcp_label = "marginal (trace TCP)"
        else:
            calphad_tcp_label = "good (no TCP)"

        # Render comparison table
        calphad_compare_results.clear()
        with calphad_compare_results:
            ui.label("Equilibrium at 1100 °C (typical service T)").classes(
                "text-sm text-slate-600 q-mb-sm"
            )
            with ui.element("table").classes("w-full").style(
                "border-collapse: collapse; font-size: 13px"
            ):
                with ui.element("thead"):
                    with ui.element("tr").style("background: #f1f5f9"):
                        for h in ["Metric", "PHACOMP (fast)", "CALPHAD (rigorous)"]:
                            ui.html(f'<th style="padding:8px;text-align:left;border:1px solid #cbd5e1">{h}</th>')
                with ui.element("tbody"):
                    rows = [
                        (
                            "γ' fraction",
                            f"~{(phacomp_fgp or 0)*100:.1f}%" if phacomp_fgp else "—",
                            f"{calphad_fgp*100:.1f}%",
                        ),
                        (
                            "TCP risk",
                            phacomp_tcp_risk if phacomp_md else "—",
                            calphad_tcp_label,
                        ),
                        (
                            "Md_γ stability",
                            f"{phacomp_md:.3f}" if phacomp_md else "—",
                            "(not directly computed)",
                        ),
                    ]
                    for metric, p_val, c_val in rows:
                        with ui.element("tr"):
                            ui.html(f'<td style="padding:8px;border:1px solid #cbd5e1;font-weight:500">{metric}</td>')
                            ui.html(f'<td style="padding:8px;border:1px solid #cbd5e1">{p_val}</td>')
                            ui.html(f'<td style="padding:8px;border:1px solid #cbd5e1">{c_val}</td>')

            ui.separator().classes("q-my-md")

            # Agreement check
            agreement_lines = []
            if phacomp_fgp and calphad_fgp:
                diff = abs(phacomp_fgp - calphad_fgp) * 100
                if diff < 5:
                    agreement_lines.append(
                        f"✓ γ' fractions agree well ({diff:.1f}% absolute difference)"
                    )
                elif diff < 12:
                    agreement_lines.append(
                        f"PHACOMP and CALPHAD f_γ' differ by {diff:.1f}% — within "
                        "expected uncertainty"
                    )
                else:
                    agreement_lines.append(
                        f"⚠ Large disagreement on γ' fraction: PHACOMP "
                        f"~{phacomp_fgp*100:.0f}% vs CALPHAD {calphad_fgp*100:.0f}%. "
                        "Worth investigating — could indicate composition outside "
                        "the regression's calibration range."
                    )

            if calphad_tcp > 0.005 and phacomp_tcp_risk == "low":
                agreement_lines.append(
                    f"⚠ CALPHAD detected {calphad_tcp*100:.2f}% TCP phase but "
                    "PHACOMP says risk is low. CALPHAD is more reliable here — "
                    "consider this a warning."
                )
            elif calphad_tcp < 0.0005 and phacomp_tcp_risk == "high":
                agreement_lines.append(
                    "PHACOMP flagged high TCP risk but CALPHAD shows none at "
                    "1100°C. Risk may emerge at lower service temperatures — "
                    "run a phase diagram on the CALPHAD page to check."
                )

            for line in agreement_lines:
                ui.label(line).classes("text-sm q-mb-xs")

            for w in data.get("warnings", []):
                ui.label(f"⚠ {w}").classes("text-xs text-amber-700")

            ui.label(
                "For full CALPHAD analysis (phase diagrams, microstructure, "
                "technology advice), open the CALPHAD Analysis page."
            ).classes("text-xs text-slate-600 q-mt-md")

    calphad_btn.on_click(open_calphad_compare)

    ui.timer(0.5, trigger_calculation, once=True)


# ─── Helpers ─────────────────────────────────────────────────────────


def _metric_card(label: str, value: str, sub: str):
    with ui.card().classes("col-grow text-center q-pa-sm").style("min-width: 80px"):
        ui.label(label).classes("text-xs text-slate-500").style("font-family: monospace")
        val_label = ui.label(value).classes("text-xl text-weight-bold")
        ui.label(sub).classes("text-xs text-slate-400")
    return val_label


def _set_metric(label_widget, value: str):
    label_widget.text = value


def _render_composition_table(comp: dict[str, float]):
    if not comp:
        ui.label("(empty)").classes("text-sm text-slate-500").style(
            "font-style: italic"
        )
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
    ).classes("w-full").props("dense flat")
