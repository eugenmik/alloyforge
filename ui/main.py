"""AlloyForge NiceGUI frontend."""

from __future__ import annotations

import os

from nicegui import app, ui

from ui_pages import (
    composition_checker,
    bo_md_diagram,
    alloy_database,
    design_recommender,
    rag_chat,
)


# Backend URL — points to the FastAPI service
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")


def setup_layout():
    """Set up sidebar + page routing."""
    # Header
    with ui.header().classes("bg-slate-800 text-white items-center"):
        ui.icon("science", size="2em").classes("ml-4")
        ui.label("AlloyForge").classes("text-2xl font-bold")
        ui.label("— Heat-Resistant Alloy Design Assistant").classes("text-sm opacity-70 ml-2")
        ui.space()
        ui.link("API docs", f"{BACKEND_URL}/docs", new_tab=True).classes("text-white mr-4")

    # Sidebar (drawer)
    with ui.left_drawer(value=True, fixed=True).classes("bg-slate-100").props("width=240"):
        ui.label("Navigation").classes("text-xs uppercase text-slate-500 mt-2 ml-3")
        ui.link("🧪 Composition checker", "/").classes("p-2 hover:bg-slate-200 rounded")
        ui.link("📊 Bo-Md diagram", "/diagram").classes("p-2 hover:bg-slate-200 rounded")
        ui.link("📚 Alloy database", "/database").classes("p-2 hover:bg-slate-200 rounded")
        ui.link("🎯 Design recommender", "/recommend").classes("p-2 hover:bg-slate-200 rounded")
        ui.link("💬 Knowledge chat (RAG)", "/chat").classes("p-2 hover:bg-slate-200 rounded")
        ui.separator()
        ui.label("Status").classes("text-xs uppercase text-slate-500 mt-4 ml-3")
        ui.label(f"Backend: {BACKEND_URL}").classes("text-xs ml-3 break-all")

    # Footer
    with ui.footer().classes("bg-slate-100 text-slate-600 text-xs"):
        ui.label("AlloyForge v0.1.0 · MVP · For research use only — not a substitute for "
                 "experimental validation").classes("text-center w-full p-2")


# ─── Pages ───────────────────────────────────────────────────────────────

@ui.page("/")
def page_home():
    setup_layout()
    composition_checker.render(BACKEND_URL)


@ui.page("/diagram")
def page_diagram():
    setup_layout()
    bo_md_diagram.render(BACKEND_URL)


@ui.page("/database")
def page_db():
    setup_layout()
    alloy_database.render(BACKEND_URL)


@ui.page("/recommend")
def page_recommend():
    setup_layout()
    design_recommender.render(BACKEND_URL)


@ui.page("/chat")
def page_chat():
    setup_layout()
    rag_chat.render(BACKEND_URL)


# ─── Run ─────────────────────────────────────────────────────────────────

if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        host="0.0.0.0",
        port=int(os.getenv("UI_PORT", "8080")),
        title="AlloyForge",
        favicon="🔥",
        reload=os.getenv("UI_RELOAD", "false").lower() == "true",
        show=False,
        storage_secret=os.getenv("UI_SECRET", "alloyforge-mvp-secret-change-me"),
    )
