"""Alloy Database — searchable list with click-to-view details."""

from __future__ import annotations

import httpx
from ui_pages._http import authed_client
from nicegui import ui


# Manufacturing method explanations
MFG_TOOLTIPS = {
    "SC": "Single Crystal — investment casting with crystal selector. Maximum creep performance. Used for high-pressure turbine blades.",
    "DS": "Directionally Solidified — columnar grains aligned with stress axis. Better creep than equiaxed.",
    "EQ": "Equiaxed — conventional investment casting with random grains. Lower-cost, often combined with HIP.",
    "Wrought": "Wrought — hot-worked by forging, rolling. For disks, rings, components with low γ' content.",
}


def render(backend_url: str):
    selected_alloy_id: list[int | None] = [None]

    with ui.column().classes("w-full q-pa-md"):
        ui.label("Alloy Database").classes("text-2xl text-weight-bold")
        ui.label(
            "Reference alloys with composition, properties, and pre-computed PHACOMP. "
            "Use the filters to narrow the list, then click any row to view full details."
        ).classes("text-sm text-slate-600 q-mb-md")

        # Manufacturing methods info banner
        with ui.expansion(
            "What do SC, DS, EQ, Wrought mean?",
            icon="info",
        ).classes("w-full q-mb-sm"):
            with ui.column().classes("q-pa-sm"):
                for code, desc in MFG_TOOLTIPS.items():
                    with ui.row().classes("items-baseline q-mb-xs no-wrap"):
                        ui.label(f"{code}:").classes(
                            "text-weight-bold col-2"
                        ).style("min-width: 80px")
                        ui.label(desc).classes("text-sm col-grow")

        # ─── Filters ────────────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            ui.label("Filters").classes("text-sm text-weight-bold q-mb-sm")
            with ui.row().classes("w-full q-col-gutter-sm").style("flex-wrap: wrap"):
                search_input = ui.input(label="Search by name") \
                    .classes("col-12 col-sm-3").props("dense outlined")
                class_select = ui.select(
                    options=["any", "Ni-base", "Co-base", "Fe-Ni-base"],
                    value="any",
                    label="Class",
                ).classes("col-6 col-sm-2").props("dense outlined")
                mfg_select = ui.select(
                    options=["any", "SC", "DS", "EQ", "Wrought"],
                    value="any",
                    label="Manufacturing",
                ).classes("col-6 col-sm-2").props("dense outlined")
                source_select = ui.select(
                    options={
                        "any": "any",
                        "curated": "Reference (curated)",
                        "custom": "Custom (your saved)",
                        "imported": "Imported (text DB)",
                    },
                    value="any",
                    label="Source",
                ).classes("col-6 col-sm-2").props("dense outlined")
                min_temp = ui.number(label="Min T (°C)", value=None, format="%.0f") \
                    .classes("col-6 col-sm-2").props("dense outlined")

            with ui.row().classes("q-gutter-sm q-mt-sm"):
                apply_btn = ui.button("Apply filters", icon="filter_list").props("dense")
                reset_btn = ui.button("Reset", icon="refresh").props("dense outline")

        # ─── Results table ──────────────────────────────────────────────
        results_count_label = ui.label("").classes("text-xs text-slate-500 q-mb-xs")
        ui.label("Click any row to load full details below").classes(
            "text-xs text-slate-500 q-mb-sm"
        )
        table_container = ui.element("div").classes("w-full")

        # ─── Detail panel ───────────────────────────────────────────────
        ui.separator().classes("q-my-md")
        ui.label("Selected alloy details").classes("text-sm text-weight-bold")
        detail_container = ui.element("div").classes("w-full q-mt-sm")
        with detail_container:
            ui.label("(no alloy selected — click a row above)").classes(
                "text-sm text-slate-500"
            ).style("font-style: italic")

    columns = [
        {"name": "designation", "label": "Alloy", "field": "designation",
         "align": "left", "sortable": True},
        {"name": "alloy_class", "label": "Class", "field": "alloy_class", "sortable": True},
        {"name": "manufacturing", "label": "Mfg", "field": "manufacturing_method"},
        {"name": "source", "label": "Source", "field": "source"},
        {"name": "tmax", "label": "T_max°C", "field": "service_temp_max_c",
         "sortable": True, "align": "right"},
        {"name": "density", "label": "ρ", "field": "density_g_cm3",
         "sortable": True, "align": "right"},
        {"name": "md", "label": "Md_γ", "field": "md_gamma",
         "sortable": True, "align": "right"},
        {"name": "bo", "label": "Bo_γ", "field": "bo_gamma",
         "sortable": True, "align": "right"},
    ]

    async def load(query: dict | None = None):
        params = {"limit": 500}
        if query:
            params.update(query)
        try:
            async with authed_client(timeout=30) as client:
                r = await client.get(f"{backend_url}/api/alloys", params=params)
                r.raise_for_status()
                alloys = r.json()
        except Exception as e:
            table_container.clear()
            with table_container:
                ui.label(f"Error: {e}").classes("text-red-500")
            return

        rows = []
        for a in alloys:
            if a.get("is_custom"):
                source_label = "Custom"
            elif a.get("is_imported"):
                source_label = "Imported"
            else:
                source_label = "Curated"

            rows.append({
                "id": a["id"],
                "designation": a["designation"],
                "alloy_class": a["alloy_class"],
                "manufacturing_method": a["manufacturing_method"],
                "source": source_label,
                "service_temp_max_c": (
                    f"{a['service_temp_max_c']:.0f}"
                    if a.get("service_temp_max_c") else "?"
                ),
                "density_g_cm3": (
                    f"{a['density_g_cm3']:.2f}"
                    if a.get("density_g_cm3") else "?"
                ),
                "md_gamma": f"{a['md_gamma']:.4f}" if a.get("md_gamma") else "?",
                "bo_gamma": f"{a['bo_gamma']:.4f}" if a.get("bo_gamma") else "?",
            })

        results_count_label.text = f"{len(rows)} alloy(s) found"

        table_container.clear()
        with table_container:
            tbl = ui.table(
                columns=columns,
                rows=rows,
                row_key="id",
                pagination={"rowsPerPage": 25, "sortBy": "designation"},
            ).classes("w-full").props("dense flat")

            # NiceGUI 2.x correct event handler:
            # The "rowClick" event is emitted with (event, row, index)
            # but we receive it as e.args list
            def handle_row_click(e):
                # e.args is [evt, row_dict, row_idx]
                if len(e.args) >= 2:
                    row = e.args[1]
                    if row and "id" in row:
                        selected_alloy_id[0] = row["id"]
                        ui.timer(0.05, lambda: show_detail(row["id"]), once=True)

            tbl.on("rowClick", handle_row_click)

    async def show_detail(alloy_id: int):
        detail_container.clear()
        with detail_container:
            with ui.row().classes("items-center"):
                ui.spinner(size="md")
                ui.label("Loading details...").classes("text-sm text-slate-500 q-ml-sm")

        try:
            async with authed_client(timeout=30) as client:
                r = await client.get(f"{backend_url}/api/alloys/{alloy_id}")
                r.raise_for_status()
                a = r.json()

                phr = await client.post(
                    f"{backend_url}/api/phacomp/check",
                    json={"composition_wt": a["composition_wt"], "base": "Ni"},
                )
                ph = phr.json() if phr.status_code == 200 else None

                cr = await client.post(
                    f"{backend_url}/api/cost/calculate",
                    json={"composition_wt": a["composition_wt"], "base": "Ni"},
                )
                cost_data = cr.json() if cr.status_code == 200 else None
        except Exception as e:
            detail_container.clear()
            with detail_container:
                ui.label(f"Error: {e}").classes("text-red-500")
            return

        detail_container.clear()
        with detail_container:
            with ui.card().classes("w-full"):
                # Header
                with ui.row().classes("w-full items-center"):
                    with ui.column().classes("col-grow"):
                        ui.label(a["designation"]).classes("text-xl text-weight-bold")
                        with ui.row().classes("q-gutter-sm items-baseline"):
                            ui.label(a["alloy_class"]).classes(
                                "text-sm text-slate-600"
                            )
                            ui.label("·").classes("text-sm text-slate-400")
                            ui.label(a["manufacturing_method"]).classes(
                                "text-sm text-slate-600"
                            )
                            if a.get("generation"):
                                ui.label("·").classes("text-sm text-slate-400")
                                ui.label(a["generation"]).classes(
                                    "text-sm text-slate-600"
                                )
                    if a.get("is_custom"):
                        ui.badge("Custom", color="primary")
                    elif a.get("is_imported"):
                        ui.badge("Imported", color="secondary")

                if a.get("alt_designations"):
                    ui.label(f"Also known as: {a['alt_designations']}").classes(
                        "text-xs text-slate-500 q-mt-xs"
                    )
                if a.get("notes"):
                    ui.label(a["notes"]).classes(
                        "text-sm text-slate-700 q-mt-xs"
                    ).style("font-style: italic")
                if a.get("reference_source"):
                    ui.label(f"Reference: {a['reference_source']}").classes(
                        "text-xs text-slate-500"
                    )

                ui.separator().classes("q-my-sm")

                # Three-column layout, wraps on mobile
                with ui.row().classes("w-full q-col-gutter-md").style("flex-wrap: wrap"):

                    # Composition
                    with ui.column().classes("col-12 col-md-4"):
                        ui.label("Composition (wt%)").classes("text-sm text-weight-bold")
                        comp_rows = [
                            {"sym": s, "wt": f"{w:.2f}"}
                            for s, w in sorted(
                                a["composition_wt"].items(),
                                key=lambda x: -x[1],
                            )
                        ]
                        ui.table(
                            columns=[
                                {"name": "sym", "label": "Element", "field": "sym"},
                                {"name": "wt",  "label": "wt%", "field": "wt", "align": "right"},
                            ],
                            rows=comp_rows,
                            row_key="sym",
                        ).classes("w-full").props("dense flat")

                    # PHACOMP + Properties
                    if ph:
                        with ui.column().classes("col-12 col-md-4"):
                            ui.label("Engineering estimates").classes(
                                "text-sm text-weight-bold"
                            )
                            props = ph.get("properties") or {}
                            if props:
                                ui.label(
                                    f"Max service T: {props['max_service_temperature_c']:.0f} °C"
                                ).classes("text-sm")
                                if props.get("creep_strength_100h_mpa"):
                                    ui.label(
                                        f"Creep σ_100h: {props['creep_strength_100h_mpa']:.0f} MPa"
                                    ).classes("text-sm")
                                ui.label(
                                    f"Castability: {props['castability_score']}/5"
                                ).classes("text-sm")
                                ui.label(
                                    f"Stability: {props['long_term_stability']}"
                                ).classes("text-sm")

                            ui.separator().classes("q-my-xs")
                            ui.label("PHACOMP values").classes(
                                "text-xs text-slate-500"
                            )
                            ui.label(f"Md_γ = {ph['md_gamma']:.4f}").classes(
                                "text-sm"
                            ).style("font-family: monospace")
                            ui.label(f"Bo_γ = {ph['bo_gamma']:.4f}").classes(
                                "text-sm"
                            ).style("font-family: monospace")
                            ui.label(f"f_γ' = {ph['gamma_prime_volume_fraction']:.2f}").classes(
                                "text-sm"
                            ).style("font-family: monospace")
                            ui.label(f"ρ ≈ {ph['estimated_density_g_cm3']:.2f} g/cm³").classes(
                                "text-sm"
                            ).style("font-family: monospace")

                    # Cost
                    if cost_data:
                        with ui.column().classes("col-12 col-md-4"):
                            ui.label("Estimated cost").classes("text-sm text-weight-bold")
                            ui.label(f"${cost_data['total_cost_usd_kg']:.0f} / kg").classes(
                                "text-2xl text-weight-bold"
                            )
                            ui.label("(based on current LME snapshot)").classes(
                                "text-xs text-slate-500"
                            )

                            if cost_data.get("missing_prices"):
                                ui.label(
                                    f"Missing prices: "
                                    f"{', '.join(cost_data['missing_prices'])}"
                                ).classes("text-xs text-amber-600 q-mt-xs")

                            with ui.expansion(
                                "Cost breakdown by element",
                                icon="receipt",
                            ).classes("w-full q-mt-sm"):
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
                                        {"name": "sym",   "label": "El.",   "field": "sym"},
                                        {"name": "wt",    "label": "wt%",   "field": "wt"},
                                        {"name": "price", "label": "$/kg",  "field": "price"},
                                        {"name": "cost",  "label": "$/kg-alloy", "field": "cost"},
                                    ],
                                    rows=br_rows,
                                    row_key="sym",
                                ).classes("w-full").props("dense flat")

                                ui.label(
                                    "Cost is calculated as Σ (wt% × price). Element prices "
                                    "are stored in the database (April 2026 LME snapshot). "
                                    "Click below to update prices manually."
                                ).classes("text-xs text-slate-500 q-mt-xs")

                                edit_prices_btn = ui.button(
                                    "Edit element prices",
                                    icon="edit",
                                ).props("dense outline").classes("q-mt-sm")

                                # Capture the symbols used in this breakdown for the dialog
                                used_symbols = [b["symbol"] for b in cost_data["breakdown"]]
                                used_prices = {
                                    b["symbol"]: b["price_usd_kg"]
                                    for b in cost_data["breakdown"]
                                }
                                edit_prices_btn.on_click(
                                    lambda used_symbols=used_symbols,
                                           used_prices=used_prices,
                                           alloy_id=alloy_id:
                                    open_price_editor(used_symbols, used_prices, alloy_id)
                                )

                # Delete button — only for custom/imported alloys
                if a.get("is_custom") or a.get("is_imported"):
                    ui.separator().classes("q-my-sm")
                    delete_dialog = ui.dialog()
                    with delete_dialog, ui.card():
                        ui.label(
                            f"Delete alloy '{a['designation']}'?"
                        ).classes("text-base text-weight-bold")
                        ui.label(
                            "This action cannot be undone."
                        ).classes("text-sm text-slate-600")
                        with ui.row().classes("q-gutter-sm justify-end q-mt-md"):
                            ui.button("Cancel", on_click=delete_dialog.close).props("flat")

                            async def confirm_delete():
                                try:
                                    async with authed_client(timeout=10) as client:
                                        r = await client.delete(
                                            f"{backend_url}/api/alloys/{alloy_id}"
                                        )
                                        if r.status_code == 200:
                                            ui.notify("Alloy deleted", type="positive")
                                            delete_dialog.close()
                                            detail_container.clear()
                                            with detail_container:
                                                ui.label(
                                                    "(deleted — refresh list)"
                                                ).classes("text-sm text-slate-500")
                                            await load({})
                                        else:
                                            ui.notify(
                                                f"Failed: {r.status_code} {r.text[:100]}",
                                                type="negative",
                                            )
                                except Exception as e:
                                    ui.notify(f"Error: {e}", type="negative")

                            ui.button(
                                "Delete", on_click=confirm_delete
                            ).props("color=negative")

                    ui.button(
                        "Delete this alloy", icon="delete", on_click=delete_dialog.open
                    ).props("flat color=negative dense")

    # ─── Price editor dialog ──────────────────────────────────────────
    price_editor_dialog = ui.dialog()
    price_editor_inputs: dict[str, ui.number] = {}
    price_editor_state = {"symbols": [], "alloy_id": None}

    with price_editor_dialog, ui.card().classes("q-pa-md").style("min-width: 420px; max-width: 600px"):
        ui.label("Edit element prices").classes("text-lg text-weight-bold q-mb-sm")
        ui.label(
            "Update prices for the elements present in this alloy. "
            "Prices are stored as $/kg and used for all cost calculations."
        ).classes("text-sm text-slate-600 q-mb-md")

        price_editor_source = ui.input(
            label="Source / note (optional)",
            placeholder="e.g. LME 2026-Q2, Strategic Metal Investments",
        ).classes("w-full q-mb-md").props("outlined dense")

        price_editor_grid = ui.column().classes("w-full q-gutter-xs")

        with ui.row().classes("q-gutter-sm justify-end q-mt-md"):
            ui.button("Cancel", on_click=price_editor_dialog.close).props("flat")
            save_prices_btn = ui.button("Save & refresh").props("color=primary")

    def open_price_editor(symbols: list[str], current_prices: dict[str, float], alloy_id: int):
        """Open dialog for editing prices of the listed symbols."""
        price_editor_state["symbols"] = symbols
        price_editor_state["alloy_id"] = alloy_id
        price_editor_grid.clear()
        price_editor_inputs.clear()
        with price_editor_grid:
            for sym in symbols:
                with ui.row().classes("items-center w-full no-wrap"):
                    ui.label(sym).classes(
                        "text-base text-weight-bold col-2"
                    ).style("font-family: monospace; min-width: 50px")
                    inp = ui.number(
                        value=current_prices.get(sym, 0.0),
                        min=0,
                        step=1,
                        format="%.2f",
                        label="$/kg",
                    ).classes("col-grow").props("dense outlined")
                    price_editor_inputs[sym] = inp
        price_editor_source.value = ""
        price_editor_dialog.open()

    async def do_save_prices():
        source = price_editor_source.value or "manual"
        updates = []
        for sym, inp in price_editor_inputs.items():
            try:
                new_price = float(inp.value)
                if new_price > 0:
                    updates.append((sym, new_price))
            except (TypeError, ValueError):
                continue

        if not updates:
            ui.notify("No valid prices to save", type="warning")
            return

        try:
            async with authed_client(timeout=20) as client:
                for sym, price in updates:
                    r = await client.post(
                        f"{backend_url}/api/elements/price",
                        json={"symbol": sym, "price_usd_kg": price, "source": source},
                    )
                    if r.status_code != 200:
                        ui.notify(
                            f"Failed to update {sym}: {r.status_code}",
                            type="negative",
                        )
                        return
            ui.notify(
                f"Updated prices for {len(updates)} element(s). Refreshing...",
                type="positive",
            )
            price_editor_dialog.close()
            # Reload the alloy detail with new prices
            alloy_id = price_editor_state["alloy_id"]
            if alloy_id:
                await show_detail(alloy_id)
        except Exception as e:
            ui.notify(f"Error: {type(e).__name__}: {e}", type="negative")

    save_prices_btn.on_click(do_save_prices)

    # Filter handlers
    async def apply_filters():
        params: dict = {}
        if search_input.value:
            params["search"] = search_input.value
        if class_select.value and class_select.value != "any":
            params["alloy_class"] = class_select.value
        if mfg_select.value and mfg_select.value != "any":
            params["manufacturing_method"] = mfg_select.value
        if source_select.value and source_select.value != "any":
            params["source"] = source_select.value
        if min_temp.value:
            params["min_temp_c"] = min_temp.value
        await load(params)

    def reset_filters():
        search_input.value = ""
        class_select.value = "any"
        mfg_select.value = "any"
        source_select.value = "any"
        min_temp.value = None
        ui.timer(0.05, lambda: load({}), once=True)

    apply_btn.on_click(apply_filters)
    reset_btn.on_click(reset_filters)

    ui.timer(0.1, lambda: load({}), once=True)
