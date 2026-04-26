"""RAG chat page — ask questions, get answers grounded in the book library."""

from __future__ import annotations

import httpx
from nicegui import ui


def render(backend_url: str):
    ui.label("Knowledge Base Chat").classes("text-2xl font-bold m-4")
    ui.label(
        "Ask any question about heat-resistant alloys. AlloyForge searches your indexed "
        "book library (Reed, Sims/Hagel, Khimushin, Kishkin, Aliofkhazraei, ASM) "
        "and uses DeepSeek to compose answers with literature citations."
    ).classes("text-sm text-slate-600 mx-4 mb-3 max-w-3xl")

    # Suggested queries
    with ui.row().classes("gap-2 mx-4 mb-3 flex-wrap"):
        ui.label("Try:").classes("text-sm text-slate-500 self-center")
        for example in [
            "What's the difference between γ' and γ'' precipitation?",
            "Why is Re added to nickel superalloys?",
            "What is the typical Md_γ value for CMSX-4?",
            "Какова роль гафния в литейных жаропрочных сплавах?",
        ]:
            btn = ui.button(example).props("flat dense").classes("text-xs")

            def make_handler(text=example):
                def h():
                    query_input.value = text
                return h

            btn.on_click(make_handler())

    # Conversation area
    conversation = ui.column().classes("mx-4 max-w-4xl")

    # Input area
    with ui.row().classes("mx-4 gap-2 w-full max-w-4xl items-end mt-3"):
        query_input = ui.textarea(
            label="Your question",
            placeholder="e.g. What is the optimal Cr content for a single-crystal alloy?",
        ).classes("flex-1").props("rows=2 outlined")
        send_btn = ui.button("Ask", icon="send").props("color=primary")
        spinner = ui.spinner(size="md")
        spinner.set_visibility(False)

    async def ask():
        query = (query_input.value or "").strip()
        if len(query) < 3:
            ui.notify("Question too short", type="warning")
            return

        # Add user message to conversation
        with conversation:
            with ui.card().classes("w-full bg-slate-50 self-end max-w-[85%]"):
                ui.label("You").classes("text-xs text-slate-500 font-bold")
                ui.label(query).classes("text-sm")

        query_input.value = ""
        spinner.set_visibility(True)

        try:
            async with httpx.AsyncClient(timeout=120) as client:
                r = await client.post(
                    f"{backend_url}/api/rag/query",
                    json={"query": query, "top_k": 8},
                )
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPStatusError as e:
            with conversation:
                with ui.card().classes("w-full bg-red-50"):
                    ui.label(f"Backend error: {e.response.status_code}").classes(
                        "text-red-700 text-sm"
                    )
                    ui.label(e.response.text[:500]).classes("text-xs")
            return
        except Exception as e:
            with conversation:
                with ui.card().classes("w-full bg-red-50"):
                    ui.label(f"Error: {type(e).__name__}: {e}").classes("text-red-700 text-sm")
            return
        finally:
            spinner.set_visibility(False)

        # Add assistant response
        with conversation:
            with ui.card().classes("w-full bg-blue-50 max-w-[85%]"):
                ui.label("AlloyForge").classes("text-xs text-blue-700 font-bold")
                ui.markdown(data.get("answer", "(empty)")).classes("text-sm")

                sources = data.get("sources", [])
                if sources:
                    with ui.expansion(
                        f"📚 {len(sources)} source(s) used",
                        icon="library_books",
                    ).classes("mt-2"):
                        for s in sources:
                            with ui.card().classes("w-full mb-1 bg-white"):
                                title = s.get("book_title") or "Unknown"
                                page = f", p.{s['page_num']}" if s.get("page_num") else ""
                                ui.label(f"{title}{page}").classes(
                                    "text-xs font-bold"
                                )
                                ui.label(f"Relevance: {s.get('score', 0):.2f}").classes(
                                    "text-xs text-slate-500"
                                )
                                ui.label(s.get("chunk_text", "")[:400] + "...").classes(
                                    "text-xs text-slate-700 italic mt-1"
                                )

                ui.label(
                    f"({data.get('elapsed_ms', '?')} ms)"
                ).classes("text-xs text-slate-400 mt-1")

        # Auto-scroll
        ui.run_javascript("window.scrollTo(0, document.body.scrollHeight)")

    send_btn.on_click(ask)
    query_input.on("keydown.enter.shift", lambda _: None)  # allow newline with shift+enter
    query_input.on("keydown.enter", lambda _: ask() if not _.args.get("shiftKey") else None)
