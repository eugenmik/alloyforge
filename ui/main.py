"""AlloyForge NiceGUI frontend — responsive multi-page app."""

from __future__ import annotations

import os

from nicegui import ui, app

from ui_pages import (
    alloy_database,
    bo_md_diagram,
    calphad_analysis,
    composition_checker,
    design_recommender,
    help_page,
    login_page,
    rag_chat,
)


PUBLIC_BACKEND_URL = os.getenv(
    "PUBLIC_BACKEND_URL", os.getenv("BACKEND_URL", "http://localhost:8000")
)
INTERNAL_BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")


def _require_login() -> bool:
    """Check that user is authenticated. If not, redirect to /login.

    Returns True if logged in (page should render), False if redirected.
    """
    token = app.storage.user.get("auth_token")
    if not token:
        ui.navigate.to("/login")
        return False
    return True


async def _logout():
    """Clear the session and go to login."""
    import httpx
    token = app.storage.user.get("auth_token")
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            await client.post(
                f"{INTERNAL_BACKEND_URL}/api/auth/logout",
                headers={"Authorization": f"Bearer {token}"} if token else {},
            )
    except Exception:
        pass
    app.storage.user.clear()
    ui.navigate.to("/login")


NAV_ITEMS = [
    ("/",          "science",       "Composition Checker"),
    ("/database",  "storage",       "Alloy Database"),
    ("/recommend", "auto_awesome",  "Design Recommender"),
    ("/calphad",   "biotech",       "CALPHAD Analysis"),
    ("/diagram",   "scatter_plot",  "Bo-Md Diagram"),
    ("/chat",      "forum",         "Knowledge Chat"),
    ("/help",      "help_outline",  "Help & User Guide"),
]


def setup_layout(active_path: str = "/"):
    """Set up header + drawer + footer.

    Drawer:
      - Persistent (always visible) on desktop ≥ 1024px
      - Toggleable via hamburger button on mobile/tablet
    """
    drawer = None

    with ui.header(elevated=True).classes("bg-slate-800 text-white items-center q-pa-sm"):
        # Hamburger — visible only on small screens
        with ui.button(
            icon="menu",
            on_click=lambda: drawer.toggle()
        ).props("flat round dense color=white").classes("q-mr-sm lt-md"):
            pass

        ui.icon("science", size="1.6em")
        ui.label("AlloyForge").classes("text-xl font-bold q-ml-sm")
        ui.label("Heat-Resistant Alloy Design Assistant").classes(
            "text-xs opacity-70 q-ml-md gt-xs"
        )

        ui.space()

        # User info + logout
        user_email = app.storage.user.get("user_email", "")
        if user_email:
            with ui.row().classes("items-center q-gutter-sm"):
                ui.icon("account_circle").classes("text-white")
                ui.label(user_email).classes("text-xs gt-xs")
                ui.button(icon="logout", on_click=_logout) \
                    .props("flat round dense color=white") \
                    .tooltip("Sign out")

    # Persistent on desktop, toggleable on mobile.
    # value=True = drawer is open by default. On mobile, the JS below
    # closes it after the page has rendered. On desktop, JS does nothing.
    drawer = ui.left_drawer(value=True, fixed=True, top_corner=True, bottom_corner=True)
    drawer.props("width=260 breakpoint=1024 bordered behavior=desktop").classes(
        "bg-slate-50"
    )

    with drawer:
        with ui.column().classes("w-full q-pa-md no-wrap"):
            ui.label("NAVIGATION").classes("text-xs text-slate-500 q-mb-sm")

            for path, icon, label in NAV_ITEMS:
                is_active = path == active_path
                with ui.link(target=path).classes(
                    "no-underline w-full q-mb-xs nav-link-mobile-close"
                ):
                    with ui.row().classes(
                        "items-center q-pa-sm w-full rounded-borders no-wrap "
                        + ("bg-slate-200 text-slate-900 text-weight-medium"
                           if is_active else
                           "text-slate-700")
                    ).style(
                        "transition: background-color 0.15s; "
                        + ("" if is_active else "hover: background-color: #e2e8f0;")
                    ):
                        ui.icon(icon, size="1.2em").classes("q-mr-md")
                        ui.label(label).classes("text-sm")

    # Footer:
    #   - Desktop (≥sm):  single line, items inline
    #   - Mobile (<sm):   row wraps to 2 lines automatically
    with ui.footer().classes("bg-slate-100 text-slate-600 q-pa-sm"):
        with ui.row().classes(
            "w-full justify-center items-center q-gutter-sm"
        ).style("flex-wrap: wrap"):
            ui.label(
                "AlloyForge v0.9.0  ·  Heat-Resistant Alloy Design Assistant"
            ).classes("text-xs text-center")
            ui.label("·").classes("text-xs gt-xs")
            ui.label(
                "Author: Eugen Miknevic  ·  © 2026"
            ).classes("text-xs text-slate-500 text-center")

    # Mobile drawer auto-close.
    # Strategy 1: on initial page mount on mobile, close the drawer (it
    # starts open by default for desktop persistence).
    # Strategy 2: attach click handlers to all nav links so they close
    # the drawer when tapped on mobile.
    def _mobile_drawer_setup():
        ui.run_javascript("""
        (function setup() {
          function closeDrawerIfMobile() {
            if (window.innerWidth >= 1024) return;
            const backdrop = document.querySelector('.q-drawer__backdrop');
            if (backdrop && getComputedStyle(backdrop).display !== 'none') {
              backdrop.click();
            }
          }

          // 1. Close drawer immediately if we're on mobile (it starts open).
          //    Try a few times because Quasar may not have rendered backdrop yet.
          let attempts = 0;
          const closeOnMount = setInterval(() => {
            attempts++;
            if (window.innerWidth >= 1024) {
              clearInterval(closeOnMount);
              return;
            }
            const backdrop = document.querySelector('.q-drawer__backdrop');
            if (backdrop && getComputedStyle(backdrop).display !== 'none') {
              backdrop.click();
              clearInterval(closeOnMount);
            } else if (attempts > 30) {
              clearInterval(closeOnMount);
            }
          }, 50);

          // 2. Attach close handler to nav links for subsequent navigations.
          //    Need to retry if DOM links not yet present.
          function attachLinkHandlers() {
            const links = document.querySelectorAll('.nav-link-mobile-close');
            if (links.length === 0) {
              setTimeout(attachLinkHandlers, 100);
              return;
            }
            links.forEach(link => {
              if (link.dataset.mobileCloseBound) return;
              link.dataset.mobileCloseBound = '1';
              link.addEventListener('click', closeDrawerIfMobile);
            });
          }
          attachLinkHandlers();
        })();
        """)

    ui.timer(0.3, _mobile_drawer_setup, once=True)


# ─── Pages ─────────────────────────────────────────────────────────────

@ui.page("/login")
def page_login():
    login_page.render(INTERNAL_BACKEND_URL)


@ui.page("/")
def page_home():
    if not _require_login():
        return
    setup_layout("/")
    composition_checker.render(INTERNAL_BACKEND_URL)


@ui.page("/diagram")
def page_diagram():
    if not _require_login():
        return
    setup_layout("/diagram")
    bo_md_diagram.render(INTERNAL_BACKEND_URL)


@ui.page("/database")
def page_db():
    if not _require_login():
        return
    setup_layout("/database")
    alloy_database.render(INTERNAL_BACKEND_URL)


@ui.page("/recommend")
def page_recommend():
    if not _require_login():
        return
    setup_layout("/recommend")
    design_recommender.render(INTERNAL_BACKEND_URL)


@ui.page("/calphad")
def page_calphad():
    if not _require_login():
        return
    setup_layout("/calphad")
    calphad_analysis.render(INTERNAL_BACKEND_URL)


@ui.page("/chat")
def page_chat():
    if not _require_login():
        return
    setup_layout("/chat")
    rag_chat.render(INTERNAL_BACKEND_URL)


@ui.page("/help")
def page_help():
    if not _require_login():
        return
    setup_layout("/help")
    help_page.render(PUBLIC_BACKEND_URL)


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        host="0.0.0.0",
        port=int(os.getenv("UI_PORT", "8080")),
        title="AlloyForge",
        favicon="A",
        reload=os.getenv("UI_RELOAD", "false").lower() == "true",
        show=False,
        storage_secret=os.getenv("UI_SECRET", "alloyforge-mvp-secret-change-me"),
    )
