"""Alloy database browser page."""

from __future__ import annotations

import httpx
from nicegui import ui


def render(backend_url: str):
    ui.label("Alloy Database").classes("text-2xl font-bold m-4")
    ui.label(
        f"Reference alloys with composition, properties, and pre-computed PHACOMP values."
    ).classes("text-sm text-slate-600 mx-4 mb-3")

    # ─── Filters ────────────────────────────────────────────────────────
    with ui.row().classes("gap-2 px-4 mb-4 items-end"):
        search_input = ui.input(label="Search").classes("w-48")
        class_select = ui.select(
            options=["any", "Ni-base", "Co-base", "Fe-Ni-base"],
            value="any",
            label="Class",
        ).classes("w-32")
        mfg_select = ui.select(
            options=["any", "SC", "DS", "EQ", "Wrought"],
            value="any",
            label="Manufacturing",
        ).classes("w-32")
        min_temp = ui.number(label="Min T (°C)", value=None, format="%.0f").classes("w-28")
        apply_btn = ui.button("Apply filters", icon="filter_list")
        reset_btn = ui.button("Reset", icon="refresh").props("outline")

    # ─── Results table ──────────────────────────────────────────────────
    table_container = ui.element("div").classes("px-4")
    detail_container = ui.element("div").classes("px-4 mt-4")

    columns = [
        {"name": "designation",      "label": "Alloy",      "field": "designation",      "align": "left",  "sortable": True},
        {"name": "alloy_class",      "label": "Class",      "field": "alloy_class",      "sortable": True},
        {"name": "manufacturing",    "label": "Mfg",        "field": "manufacturing_method"},
        {"name": "generation",       "label": "Gen",        "field": "generation"},
        {"name": "tmax",             "label": "T_max °C",   "field": "service_temp_max_c", "sortable": True},
        {"name": "density",          "label": "ρ g/cm³",    "field": "density_g_cm3",     "sortable": True},
        {"name": "md",               "label": "Md_γ",       "field": "md_gamma",          "sortable": True},
        {"name": "bo",               "label": "Bo_γ",       "field": "bo_gamma",          "sortable": True},
        {"name": "fgp",              "label": "f_γ'",       "field": "gamma_prime_volume_fraction", "sortable": True},
    ]

    table_widget: ui.table | None = None

    async def load(query: dict | None = None):
        params = {"limit": 200}
        if query:
            params.update(query)
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.get(f"{backend_url}/api/alloys", params=params)
                r.raise_for_status()
                alloys = r.json()
        except Exception as e:
            table_container.clear()
            with table_container:
                ui.label(f"Error: {e}").classes("text-red-500")
            return

        # Format rows
        rows = []
        for a in alloys:
            rows.append({
                "id": a["id"],
                "designation": a["designation"],
                "alloy_class": a["alloy_class"],
                "manufacturing_method": a["manufacturing_method"],
                "generation": a.get("generation") or "—",
                "service_temp_max_c": a.get("service_temp_max_c") or "?",
                "density_g_cm3": f"{a['density_g_cm3']:.2f}" if a.get("density_g_cm3") else "?",
                "md_gamma": f"{a['md_gamma']:.4f}" if a.get("md_gamma") else "?",
                "bo_gamma": f"{a['bo_gamma']:.4f}" if a.get("bo_gamma") else "?",
                "gamma_prime_volume_fraction": (
                    f"{a['gamma_prime_volume_fraction']:.2f}"
                    if a.get("gamma_prime_volume_fraction") is not None
                    else "—"
                ),
            })

        nonlocal table_widget
        table_container.clear()
        with table_container:
            ui.label(f"Showing {len(rows)} alloys").classes("text-xs text-slate-500 mb-1")
            table_widget = ui.table(
                columns=columns,
                rows=rows,
                row_key="id",
                selection="single",
                pagination={"rowsPerPage": 25, "sortBy": "designation"},
            ).classes("w-full")

            def on_select(e):
                selected = e.selection
                if selected:
                    show_detail(selected[0]["id"])

            table_widget.on("selection", on_select)

    async def show_detail(alloy_id: int):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.get(f"{backend_url}/api/alloys/{alloy_id}")
                r.raise_for_status()
                a = r.json()
                # Also live PHACOMP
                phr = await client.post(
                    f"{backend_url}/api/phacomp/check",
                    json={"composition_wt": a["composition_wt"], "base": "Ni"},
                )
                ph = phr.json() if phr.status_code == 200 else None
                # Cost
                cr = await client.post(
                    f"{backend_url}/api/cost/calculate",
                    json={"composition_wt": a["composition_wt"], "base": "Ni"},
                )
                cost_data = cr.json() if cr.status_code == 200 else None
        except Exception as e:
            ui.notify(f"Error fetching detail: {e}", type="negative")
            return

        detail_container.clear()
        with detail_container:
            with ui.card().classes("w-full"):
                with ui.row().classes("items-center w-full"):
                    ui.label(a["designation"]).classes("text-2xl font-bold")
                    ui.space()
                    ui.label(f"{a['alloy_class']} · {a['manufacturing_method']}").classes(
                        "text-sm text-slate-600"
                    )

                if a.get("alt_designations"):
                    ui.label(f"Also known as: {a['alt_designations']}").classes("text-sm text-slate-500")
                if a.get("notes"):
                    ui.label(a["notes"]).classes("text-sm italic text-slate-700 mt-1")
                if a.get("reference_source"):
                    ui.label(f"Reference: {a['reference_source']}").classes("text-xs text-slate-500")

                ui.separator().classes("my-2")

                with ui.row().classes("gap-4 w-full"):
                    # Composition
                    with ui.column().classes("flex-1"):
                        ui.label("Composition (wt%)").classes("font-bold")
                        comp_rows = [
                            {"sym": s, "wt": f"{w:.2f}"}
                            for s, w in sorted(a["composition_wt"].items(), key=lambda x: -x[1])
                        ]
                        ui.table(
                            columns=[
                                {"name": "sym", "label": "Element", "field": "sym"},
                                {"name": "wt",  "label": "wt%",     "field": "wt", "align": "right"},
                            ],
                            rows=comp_rows,
                            row_key="sym",
                        ).classes("w-full")

                    # PHACOMP
                    if ph:
                        with ui.column().classes("flex-1"):
                            ui.label("PHACOMP / Md / Bo").classes("font-bold")
                            ui.label(f"Md_γ = {ph['md_gamma']:.4f}").classes("text-sm font-mono")
                            ui.label(f"Bo_γ = {ph['bo_gamma']:.4f}").classes("text-sm font-mono")
                            ui.label(f"Nv_γ = {ph['nv_gamma']:.3f}").classes("text-sm font-mono")
                            ui.label(f"f_γ' = {ph['gamma_prime_volume_fraction']:.2f}").classes("text-sm font-mono")
                            ui.label(f"ρ ≈ {ph['estimated_density_g_cm3']:.2f} g/cm³").classes("text-sm font-mono")

                            risk_color = {"low": "green", "moderate": "orange", "high": "red"}
                            ui.badge(
                                f"TCP: {ph['tcp_risk']}",
                                color=risk_color.get(ph["tcp_risk"], "grey"),
                            ).classes("text-base p-2 mt-1")
                            ui.badge(
                                f"σ: {ph['sigma_risk']}",
                                color=risk_color.get(ph["sigma_risk"], "grey"),
                            ).classes("text-base p-2 mt-1 ml-1")

                    # Cost
                    if cost_data:
                        with ui.column().classes("flex-1"):
                            ui.label("Cost").classes("font-bold")
                            if cost_data.get("missing_prices"):
                                ui.label(
                                    f"Partial — missing: {', '.join(cost_data['missing_prices'])}"
                                ).classes("text-xs text-amber-600")
                            ui.label(f"${cost_data['total_cost_usd_kg']:.0f} / kg").classes(
                                "text-2xl font-bold text-slate-700"
                            )
                            ui.label("(based on current LME snapshot)").classes("text-xs text-slate-500")

                            with ui.expansion("Cost breakdown by element", icon="receipt").classes("w-full mt-1"):
                                br_rows = [
                                    {
                                        "sym": b["symbol"],
                                        "wt":  f"{b['weight_pct']:.2f}",
                                        "price": f"${b['price_usd_kg']:.0f}",
                                        "cost":  f"${b['cost_per_kg_alloy']:.2f}",
                                    }
                                    for b in cost_data["breakdown"]
                                ]
                                ui.table(
                                    columns=[
                                        {"name": "sym",   "label": "Element", "field": "sym"},
                                        {"name": "wt",    "label": "wt%",     "field": "wt"},
                                        {"name": "price", "label": "$/kg",    "field": "price"},
                                        {"name": "cost",  "label": "$/kg of alloy", "field": "cost"},
                                    ],
                                    rows=br_rows,
                                    row_key="sym",
                                ).classes("w-full")

    # Filter handlers
    async def apply_filters():
        params: dict = {}
        if search_input.value:
            params["search"] = search_input.value
        if class_select.value and class_select.value != "any":
            params["alloy_class"] = class_select.value
        if mfg_select.value and mfg_select.value != "any":
            params["manufacturing_method"] = mfg_select.value
        if min_temp.value:
            params["min_temp_c"] = min_temp.value
        await load(params)

    def reset_filters():
        search_input.value = ""
        class_select.value = "any"
        mfg_select.value = "any"
        min_temp.value = None
        ui.timer(0.05, lambda: load({}), once=True)

    apply_btn.on_click(apply_filters)
    reset_btn.on_click(reset_filters)

    # Initial load
    ui.timer(0.1, lambda: load({}), once=True)
