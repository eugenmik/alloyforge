"""Bo-Md diagram with multi-criteria filtering."""

from __future__ import annotations

import httpx
from ui_pages._http import authed_client
from nicegui import ui


def render(backend_url: str):
    state = {
        "min_temp": 600,
        "max_temp": 1200,
        "class_filter": "any",
        "mfg_filter": "any",
        "source_filter": "any",
        "all_alloys": [],
    }

    with ui.column().classes("w-full q-pa-md"):
        ui.label("Bo-Md Diagram").classes("text-2xl text-weight-bold")
        ui.label(
            "Each marker is one alloy. Color shows max service temperature. "
            "The yellow zone is the empirical \"sweet spot\" where successful "
            "commercial superalloys cluster. Use the filters below to narrow "
            "down the population."
        ).classes("text-sm text-slate-600 q-mb-sm")
        ui.label(
            "Tip: scroll-wheel to zoom, drag to pan, double-click to reset. "
            "Toolbar at top-right of the chart provides extra controls."
        ).classes("text-xs text-slate-500 q-mb-md")

        # Filters card
        with ui.card().classes("w-full q-mb-md"):
            ui.label("Filters").classes("text-sm text-weight-bold q-mb-xs")

            # First row: temp range
            with ui.row().classes("items-center w-full q-col-gutter-md q-mb-sm"):
                with ui.column().classes("col-12 col-sm-auto"):
                    ui.label("Service temperature").classes(
                        "text-xs text-weight-medium"
                    )
                    range_label = ui.label("600 — 1200 °C").classes(
                        "text-xs text-slate-600"
                    )
                with ui.column().classes("col-grow"):
                    temp_range = ui.range(
                        min=400, max=1300, step=25,
                        value={"min": 600, "max": 1200},
                    ).props("label-always color=primary")

            # Second row: class / manufacturing / source
            with ui.row().classes("items-center w-full q-col-gutter-md"):
                class_select = ui.select(
                    options=["any", "Ni-base", "Co-base", "Fe-Ni-base"],
                    value="any",
                    label="Class",
                ).classes("col-6 col-sm-3").props("dense outlined")
                mfg_select = ui.select(
                    options=["any", "SC", "DS", "EQ", "Wrought", "Forged"],
                    value="any",
                    label="Manufacturing",
                ).classes("col-6 col-sm-3").props("dense outlined")
                source_select = ui.select(
                    options={
                        "any": "any",
                        "curated": "Reference (curated)",
                        "custom": "Custom (saved)",
                        "imported": "Imported (text DB)",
                    },
                    value="any",
                    label="Source",
                ).classes("col-12 col-sm-3").props("dense outlined")
                count_label = ui.label("").classes(
                    "text-xs text-slate-500 col-12 col-sm-3"
                )

        plot_container = ui.element("div").classes("w-full")
        legend_box = ui.element("div").classes("w-full q-mt-md")

    # ── Logic ────────────────────────────────────────────────────────────

    async def fetch_alloys():
        try:
            async with authed_client(timeout=30) as client:
                r = await client.get(
                    f"{backend_url}/api/alloys",
                    params={"limit": 5000},
                )
                r.raise_for_status()
                state["all_alloys"] = r.json()
        except Exception as e:
            with plot_container:
                ui.label(f"Error loading alloys: {e}").classes("text-red-500")

    async def trigger_backfill():
        """Call admin endpoint to compute missing PHACOMP values, then reload."""
        plot_container.clear()
        with plot_container:
            with ui.row().classes("items-center"):
                ui.spinner(size="md")
                ui.label("Computing PHACOMP values for all alloys (30-60 sec)...").classes(
                    "text-sm q-ml-sm"
                )
        try:
            async with authed_client(timeout=180) as client:
                r = await client.post(f"{backend_url}/api/admin/backfill-estimates")
                r.raise_for_status()
                result = r.json()
            ui.notify(
                f"Done: PHACOMP for {result.get('updated_phacomp', 0)} alloys, "
                f"T_max for {result.get('updated_t_max', 0)}, "
                f"σ for {result.get('updated_strength', 0)}",
                type="positive",
                timeout=5000,
            )
        except Exception as e:
            plot_container.clear()
            with plot_container:
                ui.label(f"Backfill failed: {e}").classes("text-red-500")
            return
        await fetch_alloys()
        render_plot()

    def _alloy_matches_source(alloy: dict, src: str) -> bool:
        if src == "any":
            return True
        if src == "custom":
            return bool(alloy.get("is_custom"))
        if src == "imported":
            return bool(alloy.get("is_imported"))
        if src == "curated":
            return not (alloy.get("is_custom") or alloy.get("is_imported"))
        return True

    def render_plot():
        all_alloys = state["all_alloys"]

        # Stage 1: have PHACOMP values
        with_phacomp = [
            a for a in all_alloys
            if a.get("md_gamma") is not None and a.get("bo_gamma") is not None
            and a.get("md_gamma") > 0 and a.get("bo_gamma") > 0
        ]
        if not with_phacomp:
            plot_container.clear()
            with plot_container:
                total = len(all_alloys)
                if total == 0:
                    ui.label(
                        "No alloys loaded from backend. Check backend logs."
                    ).classes("text-amber-700")
                else:
                    with ui.card().classes("w-full bg-amber-50 q-pa-md"):
                        ui.label(
                            f"Loaded {total} alloys but none have PHACOMP values yet."
                        ).classes("text-amber-900 text-weight-bold")
                        ui.label(
                            "PHACOMP values (Md_γ, Bo_γ, f_γ') are computed by the "
                            "backfill_estimates script. They are needed to position alloys "
                            "on the Bo-Md diagram."
                        ).classes("text-sm q-mt-sm")
                        ui.label("On the VPS, run:").classes(
                            "text-sm q-mt-sm text-weight-medium"
                        )
                        ui.code(
                            "docker exec alloyforge_backend python -m scripts.backfill_estimates"
                        ).classes("text-xs")
                        ui.label(
                            "Then refresh this page. The script takes about 30-60 seconds "
                            "for 250+ alloys."
                        ).classes("text-sm q-mt-sm")
                        ui.button(
                            "Try to load now (run backfill)",
                            icon="refresh",
                            on_click=lambda: trigger_backfill(),
                        ).props("color=primary").classes("q-mt-md")
            return

        # Stage 2: apply filters
        min_t = state["min_temp"]
        max_t = state["max_temp"]
        cls = state["class_filter"]
        mfg = state["mfg_filter"]
        src = state["source_filter"]

        filtered = []
        for a in with_phacomp:
            # Temperature filter — alloys without T_max are EXCLUDED here
            # because that's the active filter axis. (Backfill script
            # populates T_max for all alloys.)
            t_max = a.get("service_temp_max_c")
            if t_max is None or not (min_t <= t_max <= max_t):
                continue

            if cls != "any" and a.get("alloy_class") != cls:
                continue
            if mfg != "any" and a.get("manufacturing_method") != mfg:
                continue
            if not _alloy_matches_source(a, src):
                continue
            filtered.append(a)

        count_label.text = (
            f"Showing {len(filtered)} of {len(with_phacomp)} alloys"
        )

        reference_alloys = [a for a in filtered if not a.get("is_custom")]
        custom_alloys = [a for a in filtered if a.get("is_custom")]

        traces = []
        if reference_alloys:
            traces.append({
                "type": "scatter",
                "mode": "markers+text",
                "name": "Reference / imported",
                "x": [a["md_gamma"] for a in reference_alloys],
                "y": [a["bo_gamma"] for a in reference_alloys],
                "text": [a["designation"] for a in reference_alloys],
                "textposition": "top center",
                "textfont": {"size": 9, "color": "#475569"},
                "marker": {
                    "size": 12,
                    "color": [a.get("service_temp_max_c") or 850 for a in reference_alloys],
                    "colorscale": [
                        [0.0, "#3b82f6"],
                        [0.4, "#10b981"],
                        [0.7, "#f59e0b"],
                        [1.0, "#ef4444"],
                    ],
                    "cmin": 700,
                    "cmax": 1150,
                    "showscale": True,
                    "colorbar": {
                        "title": {"text": "Max service<br>temperature<br>(°C)",
                                  "font": {"size": 11}},
                        "thickness": 15,
                        "len": 0.7,
                        "x": 1.02,
                    },
                    "line": {"width": 1, "color": "white"},
                },
                "hovertext": [
                    f"<b>{a['designation']}</b><br>"
                    f"Class: {a.get('alloy_class', '-')}<br>"
                    f"Manufacturing: {a.get('manufacturing_method', '-')}<br>"
                    f"Max service T: {a.get('service_temp_max_c', '?')}°C<br>"
                    f"Md_γ: {a['md_gamma']:.4f}<br>"
                    f"Bo_γ: {a['bo_gamma']:.4f}"
                    for a in reference_alloys
                ],
                "hoverinfo": "text",
            })

        if custom_alloys:
            traces.append({
                "type": "scatter",
                "mode": "markers+text",
                "name": "Your custom alloys",
                "x": [a["md_gamma"] for a in custom_alloys],
                "y": [a["bo_gamma"] for a in custom_alloys],
                "text": [a["designation"] for a in custom_alloys],
                "textposition": "top center",
                "textfont": {"size": 10, "color": "#1d4ed8"},
                "marker": {
                    "size": 14,
                    "color": "#1d4ed8",
                    "symbol": "star",
                    "line": {"width": 1.5, "color": "white"},
                },
                "hovertext": [
                    f"<b>{a['designation']}</b> (custom)<br>"
                    f"Md_γ: {a['md_gamma']:.4f}<br>"
                    f"Bo_γ: {a['bo_gamma']:.4f}"
                    for a in custom_alloys
                ],
                "hoverinfo": "text",
            })

        traces.append({
            "type": "scatter",
            "mode": "markers+text",
            "name": "Pure Ni",
            "x": [0.717],
            "y": [0.514],
            "text": ["Ni"],
            "textposition": "bottom center",
            "marker": {"size": 12, "color": "#000", "symbol": "star"},
            "hoverinfo": "text",
            "hovertext": ["Pure Ni reference: Md=0.717, Bo=0.514"],
        })

        traces.append({
            "type": "scatter",
            "mode": "lines",
            "name": "Sweet spot (Morinaga)",
            "x": [0.860, 0.930, 0.930, 0.860, 0.860],
            "y": [0.660, 0.660, 0.780, 0.780, 0.660],
            "line": {"color": "rgba(245,158,11,0.8)", "dash": "dash", "width": 2},
            "fill": "toself",
            "fillcolor": "rgba(245,158,11,0.10)",
            "hoverinfo": "skip",
        })

        layout = {
            "title": {
                "text": f"Alloys in design space ({len(filtered)} shown)",
                "font": {"size": 16},
            },
            "xaxis": {
                "title": "Md_γ — solid solution stability (lower = more stable)",
                "gridcolor": "#e5e7eb",
                "zeroline": False,
            },
            "yaxis": {
                "title": "Bo_γ — bond strength (higher = stronger)",
                "gridcolor": "#e5e7eb",
                "zeroline": False,
            },
            "hovermode": "closest",
            "plot_bgcolor": "#fafafa",
            "autosize": True,
            "height": 600,
            "legend": {"orientation": "h", "y": -0.15},
            "margin": {"l": 60, "r": 100, "t": 50, "b": 80},
        }

        config = {
            "responsive": True,
            "displaylogo": False,
            "displayModeBar": True,
            "modeBarButtonsToAdd": ["zoomIn2d", "zoomOut2d", "resetScale2d"],
            "modeBarButtonsToRemove": ["lasso2d", "select2d"],
            "scrollZoom": True,
            "doubleClick": "reset+autosize",
        }

        plot_container.clear()
        with plot_container:
            ui.plotly({"data": traces, "layout": layout, "config": config}).classes(
                "w-full"
            ).style("min-height: 400px")

    def on_temp_change(e):
        v = e.value or {}
        state["min_temp"] = v.get("min", 600)
        state["max_temp"] = v.get("max", 1200)
        range_label.text = f"{state['min_temp']:.0f} — {state['max_temp']:.0f} °C"
        render_plot()

    def on_class(e):
        state["class_filter"] = e.value or "any"
        render_plot()

    def on_mfg(e):
        state["mfg_filter"] = e.value or "any"
        render_plot()

    def on_source(e):
        state["source_filter"] = e.value or "any"
        render_plot()

    temp_range.on_value_change(on_temp_change)
    class_select.on_value_change(on_class)
    mfg_select.on_value_change(on_mfg)
    source_select.on_value_change(on_source)

    async def initial_load():
        await fetch_alloys()
        render_plot()
        legend_box.clear()
        with legend_box:
            with ui.expansion("How to read this chart", icon="help_outline").classes("w-full"):
                ui.markdown("""
**What you're looking at:**
This is the classical Morinaga diagram used by metallurgists since the 1980s
to compare alloys side-by-side. Each dot is one alloy.

- **Horizontal axis (Md_γ):** measures how stable the alloy is at high temperatures.
  Alloys further to the **left** are more stable — less likely to develop
  brittle TCP phases (σ, μ) during long-term service.

- **Vertical axis (Bo_γ):** measures how strongly the metal atoms bond together.
  Alloys higher up have better creep resistance.

- **Color of each dot:** maximum service temperature.
  Blue ≈ 700-900°C, Green ≈ 950-1000°C, Orange ≈ 1050-1100°C, Red ≈ 1150°C+.

- **Yellow dashed box:** empirical "sweet spot" of commercially successful
  superalloys.

- **Black star (Ni):** pure nickel reference point.

- **Blue stars:** your own custom alloys saved from the Composition Checker.

**Filters above:** narrow the population by max service temperature, alloy
class (Ni/Co/Fe-Ni base), manufacturing method, or source (reference,
custom, imported).
                """).classes("text-sm")

    ui.timer(0.1, initial_load, once=True)
