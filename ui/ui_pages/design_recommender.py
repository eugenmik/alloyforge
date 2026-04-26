"""Design recommender page — main demo for clients."""

from __future__ import annotations

import httpx
from nicegui import ui


def render(backend_url: str):
    ui.label("Design Recommender").classes("text-2xl font-bold m-4")
    ui.label(
        "Specify your application requirements. AlloyForge will rank candidate "
        "alloys from the database, run live PHACOMP, calculate cost, and provide a "
        "trade-off analysis with literature citations."
    ).classes("text-sm text-slate-600 mx-4 mb-4 max-w-3xl")

    # ─── Input form ───────────────────────────────────────────────────────
    with ui.card().classes("mx-4 mb-4 max-w-4xl"):
        ui.label("Requirements").classes("text-lg font-bold mb-2")

        with ui.row().classes("gap-3 w-full flex-wrap"):
            t_input = ui.number(
                label="Service temperature (°C)",
                value=1050,
                min=400, max=1300, step=10,
                format="%.0f",
            ).classes("w-52")
            strength_input = ui.number(
                label="Target strength σ_100h (MPa, optional)",
                value=200,
                min=0, step=10,
                format="%.0f",
            ).classes("w-72")
            mfg_input = ui.select(
                options=["any", "SC", "DS", "EQ", "Wrought"],
                value="any",
                label="Manufacturing method",
            ).classes("w-44")

        with ui.row().classes("gap-3 w-full flex-wrap mt-2"):
            class_input = ui.select(
                options=["any", "Ni-base", "Co-base", "Fe-Ni-base"],
                value="any",
                label="Alloy class",
            ).classes("w-44")
            cost_input = ui.number(
                label="Max cost ($/kg, optional)",
                value=200,
                min=0, step=10,
                format="%.0f",
            ).classes("w-52")

        notes_input = ui.textarea(
            label="Additional notes (e.g. environment, exposure time)",
            placeholder="High-pressure turbine blade, jet engine, "
                        "marine environment exposure, 30,000 hr lifetime...",
        ).classes("w-full mt-2").props("rows=2")

        with ui.row().classes("gap-2 mt-3 items-center"):
            search_btn = ui.button("Find candidates", icon="search").props("color=primary")
            spinner = ui.spinner(size="md")
            spinner.set_visibility(False)

    # ─── Results ──────────────────────────────────────────────────────────
    results_container = ui.element("div").classes("mx-4")

    async def do_search():
        spinner.set_visibility(True)
        results_container.clear()
        with results_container:
            ui.label("Searching...").classes("text-slate-500")

        try:
            payload = {
                "service_temperature_c": float(t_input.value or 1050),
                "target_strength_mpa": float(strength_input.value) if strength_input.value else None,
                "manufacturing_method": mfg_input.value if mfg_input.value != "any" else None,
                "alloy_class": class_input.value if class_input.value != "any" else None,
                "max_cost_usd_kg": float(cost_input.value) if cost_input.value else None,
                "notes": notes_input.value or None,
            }
            async with httpx.AsyncClient(timeout=120) as client:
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
            ui.label(f"Top {len(candidates)} candidates").classes("text-xl font-bold mb-2")

            # LLM summary box
            if data.get("llm_summary"):
                with ui.card().classes("w-full bg-blue-50 mb-4"):
                    ui.label("AI Trade-off Analysis").classes("font-bold text-blue-800 mb-1")
                    ui.markdown(data["llm_summary"]).classes("text-sm")
                    if data.get("sources"):
                        with ui.expansion("Cited sources", icon="library_books").classes("mt-2"):
                            for s in data["sources"]:
                                ui.label(
                                    f"• {s.get('title', 'unknown')}"
                                    + (f", p.{s['page']}" if s.get("page") else "")
                                    + f"  (relevance: {s.get('score', 0):.2f})"
                                ).classes("text-xs")

            # Candidate cards
            for i, c in enumerate(candidates, 1):
                a = c["alloy"]
                with ui.card().classes("w-full mb-3"):
                    with ui.row().classes("items-center w-full"):
                        ui.label(f"#{i}").classes("text-3xl font-bold text-slate-300 w-12")
                        with ui.column().classes("flex-1"):
                            with ui.row().classes("items-baseline gap-3"):
                                ui.label(a["designation"]).classes("text-xl font-bold")
                                ui.label(
                                    f"{a['alloy_class']} · {a['manufacturing_method']}"
                                    + (f" · {a['generation']}" if a.get("generation") else "")
                                ).classes("text-sm text-slate-500")
                            if a.get("notes"):
                                ui.label(a["notes"]).classes("text-sm italic text-slate-700")

                        # Score gauge
                        with ui.column().classes("items-center"):
                            score = c.get("score", 0)
                            color = "green" if score >= 80 else "orange" if score >= 60 else "red"
                            ui.label(f"{score:.0f}").classes(
                                f"text-3xl font-bold text-{color}-600"
                            )
                            ui.label("score / 100").classes("text-xs text-slate-500")

                    ui.separator().classes("my-2")

                    with ui.row().classes("gap-4 w-full"):
                        # Pros
                        with ui.column().classes("flex-1"):
                            ui.label("✓ Strengths").classes("font-bold text-green-700 text-sm")
                            for pro in c.get("pros", []):
                                ui.label(f"• {pro}").classes("text-xs ml-2")
                            if not c.get("pros"):
                                ui.label("(none listed)").classes("text-xs text-slate-400 italic")

                        # Cons
                        with ui.column().classes("flex-1"):
                            ui.label("✗ Concerns").classes("font-bold text-red-700 text-sm")
                            for con in c.get("cons", []):
                                ui.label(f"• {con}").classes("text-xs ml-2")
                            if not c.get("cons"):
                                ui.label("(none listed)").classes("text-xs text-slate-400 italic")

                        # Quick stats
                        with ui.column().classes("flex-1"):
                            ui.label("Key metrics").classes("font-bold text-sm")
                            if a.get("service_temp_max_c"):
                                ui.label(
                                    f"T_max: {a['service_temp_max_c']:.0f} °C"
                                ).classes("text-xs font-mono")
                            if c.get("estimated_cost_usd_kg"):
                                ui.label(
                                    f"Cost: ${c['estimated_cost_usd_kg']:.0f}/kg"
                                ).classes("text-xs font-mono")
                            if a.get("md_gamma"):
                                ui.label(
                                    f"Md_γ: {a['md_gamma']:.4f}"
                                ).classes("text-xs font-mono")
                            if c.get("phacomp"):
                                ph = c["phacomp"]
                                tcp_color = {
                                    "low": "green", "moderate": "orange", "high": "red"
                                }.get(ph["tcp_risk"], "grey")
                                ui.badge(
                                    f"TCP: {ph['tcp_risk']}", color=tcp_color
                                ).classes("text-xs mt-1")

    search_btn.on_click(do_search)
