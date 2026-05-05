"""CALPHAD Analysis page with full v0.8 feature set:
- Equilibrium at temperature (with microstructure SVG)
- Phase fractions vs T (stacked area)
- Pseudo-binary phase diagram (vary one element)
- Characteristic temperatures (auto-detect solidus/liquidus/γ' solvus)
- Technology advisor (AI-generated melting/casting recommendations)
"""

from __future__ import annotations

import asyncio

import httpx
from ui_pages._http import authed_client
from nicegui import ui


ELEMENT_INPUTS = [
    ("Ni", "Ni  Nickel",       0.0,  0.0, 95.0, 0.5),
    ("Cr", "Cr  Chromium",     6.5,  0.0, 30.0, 0.1),
    ("Co", "Co  Cobalt",       9.0,  0.0, 30.0, 0.1),
    ("Mo", "Mo  Molybdenum",   0.6,  0.0, 15.0, 0.05),
    ("W",  "W   Tungsten",     6.0,  0.0, 15.0, 0.1),
    ("Ta", "Ta  Tantalum",     6.5,  0.0, 12.0, 0.1),
    ("Ti", "Ti  Titanium",     1.0,  0.0,  5.0, 0.05),
    ("Al", "Al  Aluminum",     5.6,  0.0,  7.0, 0.05),
]

SUPPORTED_VARY = ["Cr", "Co", "Mo", "W", "Ta", "Ti", "Al"]


def render(backend_url: str):
    inputs: dict[str, ui.number] = {}
    input_rows: dict[str, ui.row] = {}
    base_select = None
    state = {
        "last_eq_result": None,
        "last_phase_diagram": None,
        "last_characteristic": None,
    }

    with ui.column().classes("w-full q-pa-md"):
        ui.label("CALPHAD Analysis").classes("text-2xl text-weight-bold")
        ui.label(
            "Thermodynamic equilibrium calculations using PyCalphad — finds "
            "which phases are stable at a given temperature, plots phase "
            "diagrams, generates microstructure visualizations, and provides "
            "AI-driven technology recommendations."
        ).classes("text-sm text-slate-600 q-mb-sm")

        with ui.card().classes("w-full bg-amber-50 q-mb-md"):
            with ui.row().classes("items-start"):
                ui.icon("warning_amber", size="1.5em").classes("text-amber-700")
                with ui.column().classes("col-grow q-ml-sm"):
                    ui.label("Limitations of the open-source TDB").classes(
                        "text-sm text-weight-bold text-amber-900"
                    )
                    ui.markdown(
                        "Currently uses an academic-grade open-source TDB covering "
                        "**Ni, Al, Cr, Co, Mo, W, Ti, Ta**. Other elements "
                        "(Fe, Si, Mn, C, Re, Ru, Hf, Zr, B, Nb, V) are **ignored** in "
                        "this calculation — composition is rebalanced onto the supported "
                        "subset. Accuracy is ±30°C on transition temperatures vs "
                        "commercial TDBs.\n\n"
                        "**For Fe/Si/Mn/C-containing alloys** (e.g. ХН60ВТ, Inconel 600): "
                        "the empirical estimator on the Composition Checker page handles "
                        "all elements; CALPHAD here will give a reduced-system "
                        "approximation. Adding open Fe/Si parameters is planned for a future "
                        "release. For full coverage of these systems use a commercial "
                        "TDB (Thermo-Calc TCNI or TCFE)."
                    ).classes("text-xs text-amber-800")

        with ui.row().classes("w-full q-col-gutter-md").style("flex-wrap: wrap"):

            # ── Composition input ─────────────────────────────────────────
            with ui.column().classes("col-12 col-lg-4 q-mb-md"):
                with ui.card().classes("w-full"):
                    ui.label("Composition (wt%)").classes("text-base text-weight-bold q-mb-sm")

                    with ui.row().classes("items-center q-mb-sm"):
                        ui.label("Base:").classes("text-sm")
                        base_select = ui.select(
                            options=["Ni", "Co", "Fe"],
                            value="Ni",
                        ).classes("w-24").props("dense outlined")

                    with ui.column().classes("w-full q-gutter-xs"):
                        for sym, label, default, vmin, vmax, step in ELEMENT_INPUTS:
                            row = ui.row().classes("items-center w-full no-wrap")
                            with row:
                                ui.label(label).classes(
                                    "text-xs col-5"
                                ).style("font-family: monospace")
                                inp = ui.number(
                                    value=default,
                                    min=vmin, max=vmax, step=step,
                                    format="%.3f",
                                ).classes("col-grow").props("dense outlined")
                                inputs[sym] = inp
                                input_rows[sym] = row

                    with ui.row().classes("q-gutter-sm q-mt-md"):
                        cmsx4_btn = ui.button("CMSX-4", icon="restart_alt") \
                            .props("dense outline")
                        in718_btn = ui.button("IN738").props("dense outline")
                        clear_btn = ui.button("Clear", icon="clear") \
                            .props("dense outline")

            # ── Right column with multiple analyses ──────────────────────
            with ui.column().classes("col-12 col-lg-8"):

                # Overview card explaining the tabs - always visible
                with ui.card().classes("w-full q-mb-sm bg-blue-50 q-pa-sm"):
                    with ui.row().classes("items-center q-mb-xs"):
                        ui.icon("help_outline", size="1.2em").classes("text-blue-700")
                        ui.label("What does each tab compute?").classes(
                            "text-sm text-weight-bold q-ml-sm text-blue-800"
                        )
                    ui.markdown(
                        "- **Equilibrium** — phases stable AT ONE temperature. "
                        "Move the slider to pick T (e.g. 1100 °C = service condition). "
                        "Result: pie chart like \"55% γ', 38% γ, 6% σ\". ~3-5 sec per click.\n\n"
                        "- **Phase diagram** — phase fractions ACROSS a temperature range "
                        "(e.g. 600-1500 °C). Shows γ' solvus, solidus, liquidus on one chart. "
                        "12 points × 3 sec ≈ 35 sec.\n\n"
                        "- **Pseudo-binary** — fix all elements EXCEPT one, vary that one "
                        "(e.g. Cr from 5% to 25%) vs temperature. Classic 2D phase diagram. "
                        "Helpful for sensitivity analysis before alloy modification.\n\n"
                        "- **Microstructure** — visualization of phase morphology: γ matrix as "
                        "background, γ' precipitates as cuboids, σ-phase as red needles, "
                        "carbides as dots. Looks like a real metallographic image.\n\n"
                        "- **Technology** — derived info: solidus/liquidus, fluidity 1-5, "
                        "recommended casting method (SC/DS/EQ/Wrought), and AI-generated "
                        "melting practice with charge materials, sequence, parameters, "
                        "and defect mitigation."
                    ).classes("text-sm")

                # Tabs for different analyses
                with ui.card().classes("w-full"):
                    with ui.tabs().classes("w-full") as tabs:
                        tab_eq = ui.tab("Equilibrium", icon="biotech")
                        tab_pd = ui.tab("Phase diagram", icon="show_chart")
                        tab_pb = ui.tab("Pseudo-binary", icon="compare_arrows")
                        tab_struct = ui.tab("Microstructure", icon="grain")
                        tab_tech = ui.tab("Technology", icon="precision_manufacturing")

                    with ui.tab_panels(tabs, value=tab_eq).classes("w-full"):

                        # ── Tab: Equilibrium at T ─────────────────────────
                        with ui.tab_panel(tab_eq):
                            ui.markdown(
                                "**What this does:** computes the phases that are "
                                "thermodynamically stable at a single chosen temperature. "
                                "Use the slider to pick the temperature you care about — "
                                "service temperature (e.g. 1100 °C for a HP turbine blade) "
                                "or heat-treatment temperature (e.g. 1200 °C for solution treatment)."
                            ).classes("text-xs text-slate-600 q-mb-sm")
                            with ui.row().classes("items-center w-full q-col-gutter-sm"):
                                with ui.column().classes("col-grow"):
                                    temp_label = ui.label("Temperature: 1100 °C").classes("text-sm")
                                    temp_slider = ui.slider(
                                        min=600, max=1500, step=25, value=1100,
                                    ).props("label-always color=primary")
                                eq_btn = ui.button(
                                    "Calculate", icon="play_arrow"
                                ).props("color=primary")
                                eq_spinner = ui.spinner(size="md")
                                eq_spinner.set_visibility(False)
                            eq_results = ui.element("div").classes("w-full q-mt-md")

                        # ── Tab: Phase diagram vs T ──────────────────────
                        with ui.tab_panel(tab_pd):
                            ui.label(
                                "Phase fractions across a temperature range. "
                                "Auto-detects solidus, liquidus, γ' solvus. "
                                "~30-60 sec."
                            ).classes("text-xs text-slate-500 q-mb-sm")
                            with ui.row().classes("items-end q-col-gutter-sm"):
                                t_min_input = ui.number(
                                    label="T min (°C)", value=600, min=400, max=1500,
                                ).classes("col-3").props("dense outlined")
                                t_max_input = ui.number(
                                    label="T max (°C)", value=1500, min=500, max=2000,
                                ).classes("col-3").props("dense outlined")
                                n_points_input = ui.number(
                                    label="Points", value=12, min=5, max=25, step=1,
                                ).classes("col-2").props("dense outlined")
                                pd_btn = ui.button(
                                    "Compute", icon="show_chart"
                                ).props("color=primary")
                                pd_spinner = ui.spinner(size="md")
                                pd_spinner.set_visibility(False)
                            pd_progress_label = ui.label("").classes("text-xs text-slate-500")
                            pd_results = ui.element("div").classes("w-full q-mt-md")

                        # ── Tab: Pseudo-binary ────────────────────────────
                        with ui.tab_panel(tab_pb):
                            ui.label(
                                "Vary one element across a range while keeping "
                                "others fixed. Shows what happens when you change "
                                "Cr from 5% to 25% (for example)."
                            ).classes("text-xs text-slate-500 q-mb-sm")
                            with ui.row().classes("items-end q-col-gutter-sm"):
                                vary_select = ui.select(
                                    options=SUPPORTED_VARY,
                                    value="Cr",
                                    label="Vary element",
                                ).classes("col-3").props("dense outlined")
                                pct_min_input = ui.number(
                                    label="% min", value=2, min=0, max=40, step=0.5,
                                ).classes("col-2").props("dense outlined")
                                pct_max_input = ui.number(
                                    label="% max", value=20, min=0.5, max=40, step=0.5,
                                ).classes("col-2").props("dense outlined")
                                pb_temp = ui.number(
                                    label="T (°C)", value=1100, min=600, max=1500,
                                ).classes("col-2").props("dense outlined")
                                pb_btn = ui.button(
                                    "Compute", icon="compare_arrows"
                                ).props("color=primary")
                                pb_spinner = ui.spinner(size="md")
                                pb_spinner.set_visibility(False)
                            pb_progress_label = ui.label("").classes("text-xs text-slate-500")
                            pb_results = ui.element("div").classes("w-full q-mt-md")

                        # ── Tab: Microstructure ───────────────────────────
                        with ui.tab_panel(tab_struct):
                            ui.label(
                                "Visual representation of the alloy's microstructure "
                                "based on the equilibrium calculation. γ matrix as "
                                "background, γ' as cuboidal precipitates, TCP phases "
                                "as red needles."
                            ).classes("text-xs text-slate-500 q-mb-sm")
                            with ui.row().classes("items-center w-full q-col-gutter-sm"):
                                with ui.column().classes("col-grow"):
                                    struct_temp_label = ui.label("Temperature: 1100 °C").classes("text-sm")
                                    struct_temp_slider = ui.slider(
                                        min=600, max=1500, step=25, value=1100,
                                    ).props("label-always color=primary")
                                struct_btn = ui.button(
                                    "Render", icon="grain"
                                ).props("color=primary")
                                struct_spinner = ui.spinner(size="md")
                                struct_spinner.set_visibility(False)
                            struct_results = ui.element("div").classes("w-full q-mt-md")

                        # ── Tab: Technology advisor ───────────────────────
                        with ui.tab_panel(tab_tech):
                            ui.label(
                                "AI-generated melting and casting technology "
                                "recommendations based on the alloy composition, "
                                "characteristic temperatures, and the foundry "
                                "literature in the knowledge base."
                            ).classes("text-xs text-slate-500 q-mb-sm")
                            with ui.row().classes("items-center q-col-gutter-sm"):
                                tech_designation = ui.input(
                                    label="Alloy name (for the report)",
                                    value="MyAlloy",
                                ).classes("col-grow").props("dense outlined")
                                tech_btn = ui.button(
                                    "Generate advice", icon="precision_manufacturing"
                                ).props("color=primary")
                                tech_spinner = ui.spinner(size="md")
                                tech_spinner.set_visibility(False)
                            tech_progress = ui.label("").classes("text-xs text-slate-500")
                            tech_results = ui.element("div").classes("w-full q-mt-md")

    # ── Helpers ──────────────────────────────────────────────────────────

    def update_base_visibility():
        base = base_select.value if base_select else "Ni"
        for sym, row in input_rows.items():
            row.set_visibility(sym != base)
        if base in inputs:
            inputs[base].value = 0.0

    def get_composition():
        comp = {}
        for sym, inp in inputs.items():
            v = float(inp.value or 0)
            if v > 0:
                comp[sym] = v
        return comp

    def load_cmsx4():
        defaults = {"Cr": 6.5, "Co": 9.0, "Mo": 0.6, "W": 6.0,
                    "Ta": 6.5, "Ti": 1.0, "Al": 5.6}
        for sym, inp in inputs.items():
            inp.value = defaults.get(sym, 0.0)

    def load_in738():
        defaults = {"Cr": 16.0, "Co": 8.5, "Mo": 1.75, "W": 2.6,
                    "Ta": 1.75, "Ti": 3.4, "Al": 3.4}
        for sym, inp in inputs.items():
            inp.value = defaults.get(sym, 0.0)

    def clear_all():
        for inp in inputs.values():
            inp.value = 0.0

    cmsx4_btn.on_click(load_cmsx4)
    in718_btn.on_click(load_in738)
    clear_btn.on_click(clear_all)
    base_select.on_value_change(lambda _: update_base_visibility())
    temp_slider.on_value_change(
        lambda e: setattr(temp_label, "text", f"Temperature: {e.value:.0f} °C")
    )
    struct_temp_slider.on_value_change(
        lambda e: setattr(struct_temp_label, "text", f"Temperature: {e.value:.0f} °C")
    )
    update_base_visibility()

    # ── Equilibrium ──────────────────────────────────────────────────────

    async def run_equilibrium():
        composition = get_composition()
        if not composition:
            ui.notify("Enter at least one element", type="warning")
            return
        T = float(temp_slider.value)
        eq_btn.props(add="disabled")
        eq_spinner.set_visibility(True)
        eq_results.clear()
        with eq_results:
            ui.label(f"Calculating at {T:.0f} °C...").classes("text-sm text-slate-500")
        try:
            async with authed_client(timeout=60) as client:
                r = await client.post(
                    f"{backend_url}/api/calphad/equilibrium",
                    json={"composition_wt": composition, "temperature_c": T,
                          "base": base_select.value},
                )
                if r.status_code != 200:
                    eq_results.clear()
                    with eq_results:
                        ui.label(f"Error: {r.text[:300]}").classes("text-red-500 text-sm")
                    return
                data = r.json()
        except Exception as e:
            eq_results.clear()
            with eq_results:
                ui.label(f"Error: {type(e).__name__}: {e}").classes("text-red-500")
            return
        finally:
            eq_btn.props(remove="disabled")
            eq_spinner.set_visibility(False)
        state["last_eq_result"] = data
        render_equilibrium(data)

    def render_equilibrium(data):
        eq_results.clear()
        with eq_results:
            phases = data.get("phases", [])
            if not phases:
                ui.label("No phases — calculation may have failed").classes("text-amber-600")
                return
            elapsed = data.get("elapsed_ms", 0) / 1000
            ui.label(f"Done in {elapsed:.1f} s").classes("text-xs text-slate-500")
            for w in data.get("warnings", []):
                ui.label(f"⚠ {w}").classes("text-xs text-amber-700")

            with ui.row().classes("w-full q-col-gutter-md").style("flex-wrap: wrap"):
                with ui.column().classes("col-12 col-md-6"):
                    pie = {
                        "data": [{
                            "type": "pie",
                            "labels": [p["label"] for p in phases],
                            "values": [p["fraction_mol"] * 100 for p in phases],
                            "marker": {
                                "colors": [p["color"] for p in phases],
                                "line": {"color": "white", "width": 2},
                            },
                            "textinfo": "label+percent",
                            "textfont": {"size": 11},
                        }],
                        "layout": {
                            "title": f"Phases at {data['temperature_c']:.0f} °C",
                            "height": 400,
                            "margin": {"l": 20, "r": 20, "t": 50, "b": 20},
                            "showlegend": False,
                        },
                    }
                    ui.plotly(pie).classes("w-full")

                with ui.column().classes("col-12 col-md-6"):
                    ui.label("Phase fractions (mol%)").classes("text-sm text-weight-bold q-mb-xs")
                    for p in phases:
                        with ui.row().classes("items-center w-full q-mb-xs"):
                            ui.element("div").style(
                                f"width:16px;height:16px;background:{p['color']};border-radius:3px;flex-shrink:0"
                            )
                            ui.label(p["label"]).classes("text-sm col-grow q-ml-sm")
                            ui.label(f"{p['fraction_mol']*100:.2f}%").classes(
                                "text-sm text-weight-medium"
                            ).style("font-family:monospace")

    eq_btn.on_click(run_equilibrium)

    # ── Phase diagram vs T ──────────────────────────────────────────────

    async def run_phase_diagram():
        composition = get_composition()
        if not composition:
            ui.notify("Enter composition", type="warning")
            return
        t_min = float(t_min_input.value or 600)
        t_max = float(t_max_input.value or 1500)
        n_points = int(n_points_input.value or 12)
        if t_max <= t_min:
            ui.notify("T max must be > T min", type="warning")
            return
        pd_btn.props(add="disabled")
        pd_spinner.set_visibility(True)
        pd_progress_label.text = (
            f"Computing {n_points} points from {t_min:.0f} to {t_max:.0f} °C..."
        )
        pd_results.clear()
        try:
            async with authed_client(timeout=600) as client:
                r = await client.post(
                    f"{backend_url}/api/calphad/phase-diagram",
                    json={
                        "composition_wt": composition,
                        "t_min_c": t_min, "t_max_c": t_max,
                        "n_points": n_points, "base": base_select.value,
                    },
                )
                if r.status_code != 200:
                    pd_progress_label.text = ""
                    with pd_results:
                        ui.label(f"Error: {r.text[:300]}").classes("text-red-500")
                    return
                data = r.json()
        except Exception as e:
            with pd_results:
                ui.label(f"Error: {e}").classes("text-red-500")
            return
        finally:
            pd_btn.props(remove="disabled")
            pd_spinner.set_visibility(False)

        elapsed = data.get("elapsed_ms", 0) / 1000
        pd_progress_label.text = f"Done in {elapsed:.1f} s"
        state["last_phase_diagram"] = data
        render_phase_diagram(data)

    def render_phase_diagram(data):
        phase_meta = {
            "LIQUID":   ("Liquid",                  "#94a3b8"),
            "FCC_A1":   ("γ matrix (FCC)",          "#3b82f6"),
            "FCC_L12":  ("γ' Ni₃(Al,Ti,Ta)",        "#f59e0b"),
            "BCC_A2":   ("BCC (Cr/Mo-rich)",        "#10b981"),
            "HCP_A3":   ("HCP (Co-rich)",           "#8b5cf6"),
            "SIGMA":    ("σ phase (TCP)",           "#ef4444"),
            "MU_PHASE": ("μ phase (TCP)",           "#dc2626"),
            "P_PHASE":  ("P phase (TCP)",           "#991b1b"),
        }
        points = data.get("points", [])
        if not points:
            with pd_results:
                ui.label("No data points").classes("text-amber-600")
            return

        all_phases = sorted({ph for p in points for ph in p["phases"]})
        temps = [p["temperature_c"] for p in points]
        traces = []
        for ph_name in all_phases:
            label, color = phase_meta.get(ph_name, (ph_name, "#64748b"))
            values = [p["phases"].get(ph_name, 0) * 100 for p in points]
            traces.append({
                "type": "scatter", "x": temps, "y": values, "name": label,
                "stackgroup": "one", "fillcolor": color,
                "line": {"color": color, "width": 0.5},
            })
        layout = {
            "title": "Phase fractions vs temperature",
            "xaxis": {"title": "Temperature (°C)"},
            "yaxis": {"title": "Mole fraction (%)", "range": [0, 100]},
            "height": 500,
            "hovermode": "x unified",
            "legend": {"orientation": "h", "y": -0.15},
            "margin": {"l": 60, "r": 30, "t": 50, "b": 60},
        }
        config = {"responsive": True, "displaylogo": False}

        pd_results.clear()
        with pd_results:
            ui.plotly({"data": traces, "layout": layout, "config": config}).classes("w-full")

            ui.separator().classes("q-my-sm")
            ui.label("Characteristic temperatures").classes("text-sm text-weight-bold")
            sol = next((p["temperature_c"] for p in points
                        if p["phases"].get("LIQUID", 0) > 0.01), None)
            liq = next((p["temperature_c"] for p in points
                        if p["phases"].get("LIQUID", 0) > 0.99), None)
            gp_solvus = None
            for i in range(len(points) - 1):
                lo = points[i]["phases"].get("FCC_L12", 0)
                hi = points[i + 1]["phases"].get("FCC_L12", 0)
                if lo > 0.01 and hi < 0.01:
                    gp_solvus = points[i + 1]["temperature_c"]
                    break

            findings = []
            if sol: findings.append(f"Solidus (first liquid): ≈ {sol:.0f} °C")
            if gp_solvus: findings.append(f"γ' solvus: ≈ {gp_solvus:.0f} °C")
            if liq: findings.append(f"Liquidus (fully liquid): ≈ {liq:.0f} °C")
            for f in findings:
                ui.label(f"·  {f}").classes("text-sm")

            excluded = data.get("excluded_elements", [])
            if excluded:
                ui.label(f"⚠ Ignored: {', '.join(excluded)}").classes(
                    "text-xs text-amber-700 q-mt-sm"
                )

    pd_btn.on_click(run_phase_diagram)

    # ── Pseudo-binary ────────────────────────────────────────────────────

    async def run_pseudo_binary():
        composition = get_composition()
        if not composition:
            ui.notify("Enter composition", type="warning")
            return
        varied = vary_select.value
        pb_btn.props(add="disabled")
        pb_spinner.set_visibility(True)
        pb_progress_label.text = f"Varying {varied} from {pct_min_input.value:.1f}% to {pct_max_input.value:.1f}%..."
        pb_results.clear()
        try:
            async with authed_client(timeout=600) as client:
                r = await client.post(
                    f"{backend_url}/api/calphad/pseudo-binary",
                    json={
                        "composition_wt": composition,
                        "varied_element": varied,
                        "pct_min": float(pct_min_input.value or 2),
                        "pct_max": float(pct_max_input.value or 20),
                        "temperature_c": float(pb_temp.value or 1100),
                        "n_points": 12,
                        "base": base_select.value,
                    },
                )
                if r.status_code != 200:
                    pb_progress_label.text = ""
                    with pb_results:
                        ui.label(f"Error: {r.text[:300]}").classes("text-red-500")
                    return
                data = r.json()
        except Exception as e:
            with pb_results:
                ui.label(f"Error: {e}").classes("text-red-500")
            return
        finally:
            pb_btn.props(remove="disabled")
            pb_spinner.set_visibility(False)

        elapsed = data.get("elapsed_ms", 0) / 1000
        pb_progress_label.text = f"Done in {elapsed:.1f} s"
        render_pseudo_binary(data)

    def render_pseudo_binary(data):
        phase_meta = {
            "LIQUID": ("Liquid", "#94a3b8"),
            "FCC_A1": ("γ matrix", "#3b82f6"),
            "FCC_L12": ("γ'", "#f59e0b"),
            "BCC_A2": ("BCC", "#10b981"),
            "HCP_A3": ("HCP", "#8b5cf6"),
            "SIGMA": ("σ TCP", "#ef4444"),
            "MU_PHASE": ("μ TCP", "#dc2626"),
        }
        points = data.get("points", [])
        if not points:
            return
        all_phases = sorted({ph for p in points for ph in p["phases"]})
        pcts = [p["element_pct"] for p in points]
        traces = []
        for ph_name in all_phases:
            label, color = phase_meta.get(ph_name, (ph_name, "#64748b"))
            values = [p["phases"].get(ph_name, 0) * 100 for p in points]
            traces.append({
                "type": "scatter", "x": pcts, "y": values, "name": label,
                "stackgroup": "one", "fillcolor": color,
                "line": {"color": color, "width": 0.5},
            })
        layout = {
            "title": (
                f"Pseudo-binary: vary {data['varied_element']} at "
                f"{data['temperature_c']:.0f} °C"
            ),
            "xaxis": {"title": f"{data['varied_element']} (wt%)"},
            "yaxis": {"title": "Mole fraction (%)", "range": [0, 100]},
            "height": 500,
            "hovermode": "x unified",
            "legend": {"orientation": "h", "y": -0.15},
            "margin": {"l": 60, "r": 30, "t": 50, "b": 60},
        }
        pb_results.clear()
        with pb_results:
            ui.plotly({"data": traces, "layout": layout,
                       "config": {"responsive": True, "displaylogo": False}}).classes("w-full")
            ui.label(
                "Tip: this shows how phase fractions change as you alloy "
                f"more or less {data['varied_element']}. Watch for sudden "
                "changes (phase boundary crossings) — those mark composition "
                "thresholds you'd want to stay clear of in your final design."
            ).classes("text-xs text-slate-600 q-mt-sm")

    pb_btn.on_click(run_pseudo_binary)

    # ── Microstructure SVG ───────────────────────────────────────────────

    async def run_microstructure():
        composition = get_composition()
        if not composition:
            ui.notify("Enter composition", type="warning")
            return
        T = float(struct_temp_slider.value)
        struct_btn.props(add="disabled")
        struct_spinner.set_visibility(True)
        struct_results.clear()
        with struct_results:
            ui.label(f"Computing equilibrium at {T:.0f} °C...").classes("text-sm text-slate-500")
        try:
            async with authed_client(timeout=60) as client:
                r = await client.post(
                    f"{backend_url}/api/calphad/microstructure-svg",
                    json={"composition_wt": composition, "temperature_c": T,
                          "base": base_select.value},
                )
                if r.status_code != 200:
                    struct_results.clear()
                    with struct_results:
                        ui.label(f"Error: {r.text[:300]}").classes("text-red-500")
                    return
                data = r.json()
        except Exception as e:
            struct_results.clear()
            with struct_results:
                ui.label(f"Error: {e}").classes("text-red-500")
            return
        finally:
            struct_btn.props(remove="disabled")
            struct_spinner.set_visibility(False)

        struct_results.clear()
        with struct_results:
            ui.html(data["svg"]).classes("w-full")
            ui.label(
                "Schematic representation. Real microstructure depends on "
                "casting cooling rates, heat treatment, and growth kinetics — "
                "this shows the equilibrium phase fractions in a typical "
                "morphology layout."
            ).classes("text-xs text-slate-600 q-mt-sm")

    struct_btn.on_click(run_microstructure)

    # ── Technology advice ────────────────────────────────────────────────

    async def run_technology_advice():
        composition = get_composition()
        if not composition:
            ui.notify("Enter composition", type="warning")
            return
        designation = (tech_designation.value or "MyAlloy").strip()
        tech_btn.props(add="disabled")
        tech_spinner.set_visibility(True)
        tech_progress.text = "Generating technology assessment + AI melt practice (10-30s)..."
        tech_results.clear()

        try:
            async with authed_client(timeout=180) as client:
                r = await client.post(
                    f"{backend_url}/api/technology/advice",
                    json={
                        "designation": designation,
                        "composition_wt": composition,
                        "properties": {},
                        "use_calphad": False,  # fast empirical solidus/liquidus
                    },
                )
                if r.status_code != 200:
                    tech_progress.text = ""
                    with tech_results:
                        ui.label(f"Error: {r.text[:300]}").classes("text-red-500")
                    return
                data = r.json()
        except Exception as e:
            with tech_results:
                ui.label(f"Error: {e}").classes("text-red-500")
            return
        finally:
            tech_btn.props(remove="disabled")
            tech_spinner.set_visibility(False)

        tech_progress.text = "Done"
        render_technology_advice(data)

    def render_technology_advice(data):
        assessment = data.get("assessment", {})
        advice = data.get("advice", {})

        with tech_results:
            # ── Assessment summary cards ─────────────────────────────────
            with ui.row().classes("w-full q-col-gutter-md").style("flex-wrap: wrap"):
                # Solidification card
                with ui.card().classes("col-12 col-md-4 q-pa-sm"):
                    ui.label("Solidification").classes("text-xs text-slate-500")
                    sol = assessment.get("solidus_c")
                    liq = assessment.get("liquidus_c")
                    rng = assessment.get("freezing_range_c")
                    src = assessment.get("solidification_source", "?")
                    ui.label(f"Solidus: {sol:.0f} °C" if sol else "Solidus: —").classes(
                        "text-base text-weight-medium"
                    )
                    ui.label(f"Liquidus: {liq:.0f} °C" if liq else "Liquidus: —").classes(
                        "text-base text-weight-medium"
                    )
                    ui.label(f"Freezing range: {rng:.0f} °C" if rng else "").classes("text-sm")
                    ui.label(f"Source: {src}").classes("text-xs text-slate-500")

                # Fluidity card
                with ui.card().classes("col-12 col-md-4 q-pa-sm"):
                    ui.label("Fluidity / Castability").classes("text-xs text-slate-500")
                    score = assessment.get("fluidity_score", 0)
                    color = "text-green-600" if score >= 4 else (
                        "text-amber-700" if score >= 3 else "text-red-600"
                    )
                    ui.label(f"{score} / 5").classes(f"text-2xl text-weight-bold {color}")
                    ui.label(assessment.get("fluidity_explanation", "")).classes(
                        "text-xs text-slate-600"
                    )

                # Method card
                with ui.card().classes("col-12 col-md-4 q-pa-sm"):
                    ui.label("Recommended Method").classes("text-xs text-slate-500")
                    method = assessment.get("recommended_method", "?")
                    method_label = {
                        "SC": "Single Crystal",
                        "DS": "Directional Solidification",
                        "EQ_VAC": "Equiaxed (Vacuum)",
                        "EQ_AIR": "Equiaxed (Argon/Air)",
                        "Wrought": "Wrought Processing",
                    }.get(method, method)
                    ui.label(method_label).classes("text-base text-weight-bold")
                    ui.label(f"Atmosphere: {assessment.get('atmosphere', '?')}").classes(
                        "text-sm text-slate-600"
                    )

            # Method rationale
            if assessment.get("method_rationale"):
                with ui.card().classes("w-full q-mt-sm bg-blue-50"):
                    ui.label("Why this method").classes("text-sm text-weight-bold q-mb-xs")
                    ui.label(assessment["method_rationale"]).classes("text-sm")
                    ui.label(assessment.get("atmosphere_reason", "")).classes(
                        "text-sm q-mt-xs"
                    )

            # ── AI melt practice sections ─────────────────────────────────
            ui.separator().classes("q-my-md")
            ui.label("Melting Practice & Charge Preparation").classes(
                "text-base text-weight-bold"
            )
            if advice.get("is_fallback"):
                ui.label(
                    "(Static template — AI service unavailable. Connect DeepSeek for richer advice.)"
                ).classes("text-xs text-amber-700")
            else:
                ui.label(
                    f"Generated by {advice.get('llm_model', 'AI')} with literature context"
                ).classes("text-xs text-slate-500")

            # 4 sections in tabs to keep page tidy
            with ui.tabs().classes("w-full") as tabs:
                t_charge = ui.tab("Charge", icon="inventory_2")
                t_seq = ui.tab("Sequence", icon="format_list_numbered")
                t_proc = ui.tab("Parameters", icon="thermostat")
                t_def = ui.tab("Defects", icon="warning")

            with ui.tab_panels(tabs, value=t_charge).classes("w-full"):
                with ui.tab_panel(t_charge):
                    ui.markdown(advice.get("charge_materials", "")).classes("text-sm")
                with ui.tab_panel(t_seq):
                    ui.markdown(advice.get("melting_sequence", "")).classes("text-sm")
                with ui.tab_panel(t_proc):
                    ui.markdown(advice.get("process_parameters", "")).classes("text-sm")
                with ui.tab_panel(t_def):
                    ui.markdown(advice.get("common_defects", "")).classes("text-sm")

            # Sources
            sources = advice.get("sources_used", [])
            if sources:
                with ui.expansion("Sources used", icon="library_books").classes("w-full q-mt-md"):
                    for s in sources:
                        ui.label(f"· {s}").classes("text-xs")

    tech_btn.on_click(run_technology_advice)
