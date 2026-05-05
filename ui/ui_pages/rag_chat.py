"""Knowledge Base Chat — RAG over indexed books."""

from __future__ import annotations

import httpx
from ui_pages._http import authed_client
from nicegui import ui


def render(backend_url: str):
    with ui.column().classes("w-full q-pa-md"):
        ui.label("Knowledge Base Chat").classes("text-2xl text-weight-bold")
        ui.label(
            "Ask any question about metals and alloys. The knowledge base covers "
            "heat-resistant superalloys plus a broad collection of metals and alloys "
            "from European, CIS, Korean, Japanese, and US standards — steels, "
            "stainless and corrosion-resistant alloys, copper alloys, brazing/welding "
            "alloys, precision alloys, and more. AlloyForge searches your indexed "
            "library and uses an AI assistant to compose answers with literature citations."
        ).classes("text-sm text-slate-600 q-mb-md")

        # Suggested queries
        ui.label("Try one of these example questions:").classes(
            "text-xs text-slate-500"
        )
        with ui.row().classes("q-gutter-xs q-mb-md").style("flex-wrap: wrap"):
            for example in [
                "What is the difference between γ' and γ'' precipitation?",
                "Why is Re added to nickel superalloys?",
                "What is the typical Md_γ value for CMSX-4?",
                "How does Hf improve creep performance?",
                "What causes TCP phase formation?",
            ]:
                btn = ui.button(example).props("flat dense size=sm").classes("text-xs")

                def make_handler(text=example):
                    def h():
                        query_input.value = text
                    return h

                btn.on_click(make_handler())

        conversation = ui.column().classes("w-full q-mb-md")

        with ui.row().classes("w-full items-end q-gutter-sm"):
            query_input = ui.textarea(
                label="Your question",
                placeholder="e.g. What is the optimal Cr content for a single-crystal alloy?",
            ).classes("col-grow").props("rows=2 dense outlined")

            with ui.column().classes("q-gutter-xs"):
                send_btn = ui.button("Ask", icon="send").props("color=primary")
                spinner = ui.spinner(size="md")
                spinner.set_visibility(False)

    async def ask():
        query = (query_input.value or "").strip()
        if len(query) < 3:
            ui.notify("Question too short", type="warning")
            return

        with conversation:
            with ui.card().classes("w-full bg-slate-50").style("max-width: 90%; align-self: flex-end"):
                ui.label("You").classes("text-xs text-slate-500 text-weight-bold")
                ui.label(query).classes("text-sm")

        query_input.value = ""
        spinner.set_visibility(True)

        try:
            async with authed_client(timeout=180) as client:
                r = await client.post(
                    f"{backend_url}/api/rag/query",
                    json={"query": query, "top_k": 8},
                )
                # The backend now wraps RAG errors and returns 200 with error
                # message in the answer field — so we don't expect 500 here.
                if r.status_code != 200:
                    with conversation:
                        with ui.card().classes("w-full bg-red-50"):
                            ui.label(f"Backend error: {r.status_code}").classes(
                                "text-red-700 text-sm"
                            )
                            ui.label(r.text[:500]).classes("text-xs")
                    return
                data = r.json()
        except Exception as e:
            with conversation:
                with ui.card().classes("w-full bg-red-50"):
                    ui.label(
                        f"Could not reach backend: {type(e).__name__}: {e}"
                    ).classes("text-red-700 text-sm")
            return
        finally:
            spinner.set_visibility(False)

        with conversation:
            with ui.card().classes("w-full bg-blue-50").style("max-width: 90%"):
                ui.label("AlloyForge").classes(
                    "text-xs text-blue-700 text-weight-bold"
                )
                ui.markdown(data.get("answer", "(empty)")).classes("text-sm")

                sources = data.get("sources", [])
                if sources:
                    with ui.expansion(
                        f"{len(sources)} source(s) used",
                        icon="library_books",
                    ).classes("q-mt-sm"):
                        for s in sources:
                            with ui.card().classes("w-full bg-white q-mb-xs"):
                                title = s.get("book_title") or "Unknown"
                                page = f", p.{s['page_num']}" if s.get("page_num") else ""
                                ui.label(f"{title}{page}").classes(
                                    "text-xs text-weight-bold"
                                )
                                ui.label(
                                    f"Relevance: {s.get('score', 0):.2f}"
                                ).classes("text-xs text-slate-500")
                                ui.label(
                                    s.get("chunk_text", "")[:400] + "..."
                                ).classes(
                                    "text-xs text-slate-700"
                                ).style("font-style: italic")

                ui.label(f"({data.get('elapsed_ms', '?')} ms)").classes(
                    "text-xs text-slate-400"
                )

        ui.run_javascript("window.scrollTo(0, document.body.scrollHeight)")

    send_btn.on_click(ask)
