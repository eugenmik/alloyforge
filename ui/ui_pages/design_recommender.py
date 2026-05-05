"""Design Recommender - flagship page for client demos."""

from __future__ import annotations

import httpx
from ui_pages._http import authed_client
from nicegui import ui


def render(backend_url: str):
    with ui.column().classes("w-full q-pa-md"):
        ui.label("Design Recommender").classes("text-2xl text-weight-bold")
        ui.label(
            "Specify your application requirements. AlloyForge will rank "
            "candidate alloys, run live PHACOMP, calculate cost, and provide "
            "a trade-off analysis with literature citations."
        ).classes("text-sm text-slate-600 q-mb-md")

        # ─── Input form ────────────────────────────────────────────────
        with ui.card().classes("w-full q-mb-md"):
            ui.label("Requirements").classes("text-base text-weight-bold q-mb-sm")

            with ui.row().classes("w-full q-col-gutter-sm").style("flex-wrap: wrap"):
                t_input = ui.number(
                    label="Service temperature (°C)",
                    value=1050,
                    min=400, max=1300, step=10,
                    format="%.0f",
                ).classes("col-12 col-sm-6 col-md-4").props("dense outlined")

                strength_input = ui.number(
                    label="Target strength (MPa, optional)",
                    value=200,
                    min=0, step=10,
                    format="%.0f",
                ).classes("col-12 col-sm-6 col-md-4").props("dense outlined")

                mfg_input = ui.select(
                    options=["any", "SC", "DS", "EQ", "Wrought"],
                    value="any",
                    label="Manufacturing",
                ).classes("col-12 col-sm-6 col-md-4").props("dense outlined")

            with ui.row().classes("w-full q-col-gutter-sm q-mt-sm"):
                cost_input = ui.number(
                    label="Max cost ($/kg, optional)",
                    value=200,
                    min=0, step=10,
                    format="%.0f",
                ).classes("col-12 col-sm-6 col-md-4").props("dense outlined")

                class_input = ui.select(
                    options=["any", "Ni-base", "Co-base", "Fe-Ni-base"],
                    value="any",
                    label="Alloy class",
                ).classes("col-12 col-sm-6 col-md-4").props("dense outlined")

            notes_input = ui.textarea(
                label="Additional notes for AI analysis",
                placeholder="e.g. high-pressure turbine blade, jet engine, "
                            "marine environment, 30000 hr lifetime...",
            ).classes("w-full q-mt-sm").props("rows=2 dense outlined")

            with ui.row().classes("q-gutter-sm q-mt-md items-center"):
                search_btn = ui.button("Find candidates", icon="search").props(
                    "color=primary"
                )
                spinner = ui.spinner(size="md")
                spinner.set_visibility(False)

        # ─── Results ───────────────────────────────────────────────────
        results_container = ui.element("div").classes("w-full")

    # ─── Detail dialog (shared) ───────────────────────────────────────────
    detail_dialog = ui.dialog().props("maximized")
    with detail_dialog, ui.card().classes("q-pa-md").style("max-width: 1000px"):
        with ui.row().classes("w-full items-center q-mb-sm"):
            ui.label("Alloy details").classes("text-lg text-weight-bold")
            ui.space()
            ui.button(icon="close", on_click=detail_dialog.close).props("flat round dense")
        detail_dialog_content = ui.element("div").classes("w-full")

    async def show_alloy_details(alloy_id: int, designation: str):
        detail_dialog.open()
        detail_dialog_content.clear()
        with detail_dialog_content:
            with ui.row().classes("items-center"):
                ui.spinner(size="md")
                ui.label(f"Loading {designation}...").classes("q-ml-sm")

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
            detail_dialog_content.clear()
            with detail_dialog_content:
                ui.label(f"Error: {e}").classes("text-red-500")
            return

        detail_dialog_content.clear()
        with detail_dialog_content:
            ui.label(a["designation"]).classes("text-2xl text-weight-bold")
            with ui.row().classes("q-gutter-sm items-baseline q-mb-sm"):
                ui.label(a["alloy_class"]).classes("text-sm text-slate-600")
                ui.label("·").classes("text-slate-400")
                ui.label(a["manufacturing_method"]).classes("text-sm text-slate-600")
                if a.get("generation"):
                    ui.label("·").classes("text-slate-400")
                    ui.label(a["generation"]).classes("text-sm text-slate-600")

            if a.get("notes"):
                ui.label(a["notes"]).classes(
                    "text-sm text-slate-700"
                ).style("font-style: italic")

            ui.separator().classes("q-my-sm")

            with ui.row().classes("w-full q-col-gutter-md").style("flex-wrap: wrap"):
                # Composition
                with ui.column().classes("col-12 col-md-4"):
                    ui.label("Composition (wt%)").classes("text-sm text-weight-bold")
                    comp_rows = [
                        {"sym": s, "wt": f"{w:.2f}"}
                        for s, w in sorted(
                            a["composition_wt"].items(), key=lambda x: -x[1]
                        )
                    ]
                    ui.table(
                        columns=[
                            {"name": "sym", "label": "Element", "field": "sym"},
                            {"name": "wt", "label": "wt%", "field": "wt", "align": "right"},
                        ],
                        rows=comp_rows,
                        row_key="sym",
                    ).classes("w-full").props("dense flat")

                # Engineering estimates
                if ph and ph.get("properties"):
                    props = ph["properties"]
                    with ui.column().classes("col-12 col-md-4"):
                        ui.label("Engineering estimates").classes(
                            "text-sm text-weight-bold"
                        )
                        ui.label(
                            f"Max service T: {props['max_service_temperature_c']:.0f} °C "
                            f"(±{props['max_service_temperature_uncertainty_c']:.0f})"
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
                        ui.label(
                            f"Manufacturing: {props['recommended_manufacturing']}"
                        ).classes("text-sm")
                        ui.label(props.get("manufacturing_explanation", "")).classes(
                            "text-xs text-slate-500 q-mt-xs"
                        )

                # Cost
                if cost_data:
                    with ui.column().classes("col-12 col-md-4"):
                        ui.label("Cost estimate").classes("text-sm text-weight-bold")
                        ui.label(f"${cost_data['total_cost_usd_kg']:.0f} / kg").classes(
                            "text-2xl text-weight-bold"
                        )
                        ui.label("based on LME snapshot prices").classes(
                            "text-xs text-slate-500"
                        )

                        with ui.expansion("Cost breakdown", icon="receipt").classes(
                            "w-full q-mt-sm"
                        ):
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
                                    {"name": "sym", "label": "El.", "field": "sym"},
                                    {"name": "wt", "label": "wt%", "field": "wt"},
                                    {"name": "price", "label": "$/kg", "field": "price"},
                                    {"name": "cost", "label": "$/kg-alloy", "field": "cost"},
                                ],
                                rows=br_rows,
                                row_key="sym",
                            ).classes("w-full").props("dense flat")

    async def do_search():
        spinner.set_visibility(True)
        results_container.clear()
        with results_container:
            ui.label("Searching... (this may take 10-30 seconds with AI analysis)") \
                .classes("text-slate-500")

        try:
            payload = {
                "service_temperature_c": float(t_input.value or 1050),
                "target_strength_mpa": float(strength_input.value)
                    if strength_input.value else None,
                "manufacturing_method": mfg_input.value if mfg_input.value != "any" else None,
                "alloy_class": class_input.value if class_input.value != "any" else None,
                "max_cost_usd_kg": float(cost_input.value) if cost_input.value else None,
                "notes": notes_input.value or None,
            }
            async with authed_client(timeout=180) as client:
                r = await client.post(f"{backend_url}/api/recommend", json=payload)
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPStatusError as e:
            results_container.clear()
            with results_container:
                ui.label(f"Backend error: {e.response.status_code}").classes("text-red-500")
                ui.label(e.response.text[:500]).classes("text-xs text-slate-500")
            return
        except Exception as e:
            results_container.clear()
            with results_container:
                ui.label(f"Error: {type(e).__name__}: {e}").classes("text-red-500")
            return
        finally:
            spinner.set_visibility(False)

        candidates = data.get("candidates", [])
        results_container.clear()
        with results_container:
            ui.label(f"Top {len(candidates)} candidates").classes(
                "text-xl text-weight-bold q-mb-sm"
            )

            with ui.card().classes("w-full q-mb-sm bg-slate-50 q-pa-sm"):
                with ui.row().classes("items-center q-mb-xs"):
                    ui.icon("info", size="1.2em").classes("text-slate-600")
                    ui.label("How to read the TCP badge").classes(
                        "text-sm text-weight-bold q-ml-sm"
                    )
                ui.markdown(
                    "**TCP** = Topologically Close-Packed phases (σ, μ, P, R) — "
                    "brittle intermetallic precipitates that form in the γ matrix "
                    "during long-term service at high temperature. They concentrate "
                    "stresses at grain boundaries and can reduce blade life by 5-10×.\n\n"
                    "- **TCP: low** (green) — γ matrix is thermodynamically stable, "
                    "Md_γ < 0.92 eV. Safe for long-term service.\n"
                    "- **TCP: moderate** (orange) — borderline composition, σ-phase "
                    "may form after 5000+ hours at 1100 °C. Monitor during qualification.\n"
                    "- **TCP: high** (red) — composition needs revision; reduce Cr, Mo, "
                    "W content or add Ru to suppress TCP nucleation."
                ).classes("text-xs")

            if data.get("llm_summary"):
                with ui.card().classes("w-full bg-blue-50 q-mb-md"):
                    with ui.row().classes("items-center q-mb-xs"):
                        ui.icon("auto_awesome", size="1.4em").classes("text-blue-700")
                        ui.label("AI Trade-off Analysis").classes(
                            "text-weight-bold text-blue-800 q-ml-sm"
                        )
                    ui.markdown(data["llm_summary"]).classes("text-sm")

                    if data.get("sources"):
                        with ui.expansion(
                            "Cited sources", icon="library_books"
                        ).classes("q-mt-sm"):
                            for s in data["sources"]:
                                ui.label(
                                    f"·  {s.get('title', 'unknown')}"
                                    + (f", p.{s['page']}" if s.get("page") else "")
                                    + f"  (relevance: {s.get('score', 0):.2f})"
                                ).classes("text-xs")

            for i, c in enumerate(candidates, 1):
                a = c["alloy"]
                with ui.card().classes("w-full q-mb-sm"):
                    with ui.row().classes("w-full items-center"):
                        ui.label(f"#{i}").classes(
                            "text-3xl text-weight-bold text-slate-300 q-mr-md"
                        )

                        with ui.column().classes("col-grow"):
                            with ui.row().classes("items-baseline q-gutter-sm"):
                                ui.label(a["designation"]).classes(
                                    "text-lg text-weight-bold"
                                )
                                ui.label(
                                    f"{a['alloy_class']} · {a['manufacturing_method']}"
                                    + (f" · {a['generation']}" if a.get("generation") else "")
                                ).classes("text-xs text-slate-500")
                            if a.get("notes"):
                                ui.label(a["notes"][:150]).classes(
                                    "text-xs text-slate-700"
                                ).style("font-style: italic")

                        score = c.get("score", 0)
                        color = "green" if score >= 80 else "orange" if score >= 60 else "red"
                        with ui.column().classes("items-center q-ml-md"):
                            ui.label(f"{score:.0f}").classes(
                                f"text-2xl text-weight-bold text-{color}-600"
                            )
                            ui.label("/ 100").classes("text-xs text-slate-500")

                    ui.separator().classes("q-my-sm")

                    with ui.row().classes("w-full q-col-gutter-md").style("flex-wrap: wrap"):
                        # Pros
                        with ui.column().classes("col-12 col-sm-4"):
                            ui.label("Strengths").classes(
                                "text-sm text-weight-bold text-green-700"
                            )
                            for pro in c.get("pros", []):
                                ui.label(f"·  {pro}").classes("text-xs")
                            if not c.get("pros"):
                                ui.label("(none listed)").classes(
                                    "text-xs text-slate-400"
                                ).style("font-style: italic")

                        # Cons
                        with ui.column().classes("col-12 col-sm-4"):
                            ui.label("Concerns").classes(
                                "text-sm text-weight-bold text-red-700"
                            )
                            for con in c.get("cons", []):
                                ui.label(f"·  {con}").classes("text-xs")
                            if not c.get("cons"):
                                ui.label("(none listed)").classes(
                                    "text-xs text-slate-400"
                                ).style("font-style: italic")

                        # Quick metrics
                        with ui.column().classes("col-12 col-sm-4"):
                            ui.label("Key metrics").classes("text-sm text-weight-bold")
                            if a.get("service_temp_max_c"):
                                ui.label(
                                    f"T_max: {a['service_temp_max_c']:.0f} °C"
                                ).classes("text-xs").style("font-family: monospace")
                            if c.get("estimated_cost_usd_kg"):
                                ui.label(
                                    f"Cost: ${c['estimated_cost_usd_kg']:.0f}/kg"
                                ).classes("text-xs").style("font-family: monospace")
                            if a.get("md_gamma"):
                                ui.label(
                                    f"Md_γ: {a['md_gamma']:.4f}"
                                ).classes("text-xs").style("font-family: monospace")
                            if c.get("phacomp"):
                                ph = c["phacomp"]
                                tcp_color = {
                                    "low": "green", "moderate": "orange", "high": "red"
                                }.get(ph["tcp_risk"], "grey")
                                tcp_explanation = {
                                    "low":
                                        "Low TCP risk: γ matrix is thermodynamically "
                                        "stable, brittle σ/μ phases unlikely to form "
                                        "during long-term service",
                                    "moderate":
                                        "Moderate TCP risk: σ/μ phases may form after "
                                        "5000+ hours at high T. Monitor with "
                                        "metallography during qualification testing.",
                                    "high":
                                        "High TCP risk! Brittle σ-phase or μ-phase "
                                        "likely to precipitate, can reduce blade life "
                                        "5-10× via grain boundary cracking. "
                                        "Composition needs revision."
                                }.get(ph["tcp_risk"], "Unknown TCP risk level")
                                tcp_badge = ui.badge(
                                    f"TCP: {ph['tcp_risk']}", color=tcp_color
                                ).classes("text-xs q-mt-xs cursor-help")
                                with tcp_badge:
                                    ui.tooltip(tcp_explanation).classes(
                                        "bg-slate-800 text-white text-xs"
                                    ).style("max-width: 300px")

                    ui.separator().classes("q-my-sm")

                    # View details button
                    with ui.row().classes("justify-end"):
                        def make_handler(alloy_id=a["id"], designation=a["designation"]):
                            return lambda: ui.timer(
                                0.05,
                                lambda: show_alloy_details(alloy_id, designation),
                                once=True,
                            )

                        ui.button(
                            "View full details",
                            icon="info",
                            on_click=make_handler(),
                        ).props("dense outline")

    search_btn.on_click(do_search)
