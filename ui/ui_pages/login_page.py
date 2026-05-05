"""Login page — entry point when user is not authenticated."""

from __future__ import annotations

import httpx
from nicegui import ui, app


def render(backend_url: str):
    with ui.column().classes("w-full items-center q-pa-md"):
        with ui.card().classes("q-pa-lg").style("max-width: 420px; width: 100%"):
            with ui.row().classes("items-center q-mb-md"):
                ui.icon("science", size="2.5em").classes("text-blue-700")
                with ui.column().classes("q-ml-sm"):
                    ui.label("AlloyForge").classes("text-h5 text-weight-bold")
                    ui.label("Heat-Resistant Alloy Design Assistant").classes(
                        "text-xs text-slate-600"
                    )

            ui.separator().classes("q-mb-md")

            ui.label("Sign in to continue").classes("text-base q-mb-sm")

            email_input = ui.input("Email").props("dense outlined autocomplete=email").classes("w-full q-mb-sm")
            password_input = ui.input("Password", password=True, password_toggle_button=True) \
                .props("dense outlined autocomplete=current-password").classes("w-full q-mb-md")

            error_label = ui.label("").classes("text-red-600 text-sm q-mb-sm")
            error_label.set_visibility(False)

            login_btn = ui.button("Sign in", icon="login").props("color=primary").classes("w-full")
            spinner = ui.spinner(size="md")
            spinner.set_visibility(False)

            ui.label("Accounts are created by the administrator. "
                    "Contact your admin if you need access.") \
                .classes("text-xs text-slate-500 q-mt-md text-center")

        async def attempt_login():
            email = (email_input.value or "").strip()
            password = password_input.value or ""
            if not email or not password:
                error_label.text = "Please enter both email and password"
                error_label.set_visibility(True)
                return

            error_label.set_visibility(False)
            login_btn.props(add="disabled")
            spinner.set_visibility(True)

            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    r = await client.post(
                        f"{backend_url}/api/auth/login",
                        json={"email": email, "password": password},
                    )
                    if r.status_code == 401:
                        error_label.text = "Invalid email or password"
                        error_label.set_visibility(True)
                        return
                    if r.status_code == 403:
                        error_label.text = "Account is deactivated"
                        error_label.set_visibility(True)
                        return
                    if r.status_code != 200:
                        error_label.text = f"Server error ({r.status_code})"
                        error_label.set_visibility(True)
                        return
                    data = r.json()
                    token = data.get("access_token")
                    user = data.get("user", {})
                    if not token:
                        error_label.text = "No token received"
                        error_label.set_visibility(True)
                        return

                    # Store in app.storage.user (per-browser session)
                    app.storage.user["auth_token"] = token
                    app.storage.user["user_email"] = user.get("email", "")
                    app.storage.user["user_role"] = user.get("role", "user")
                    app.storage.user["user_full_name"] = user.get("full_name", "")

                    ui.notify(f"Welcome, {user.get('full_name') or user.get('email')}!",
                              type="positive", timeout=2000)
                    ui.navigate.to("/")
            except Exception as e:
                error_label.text = f"Connection error: {e}"
                error_label.set_visibility(True)
            finally:
                login_btn.props(remove="disabled")
                spinner.set_visibility(False)

        login_btn.on_click(attempt_login)
        password_input.on("keydown.enter", attempt_login)
        email_input.on("keydown.enter", lambda: password_input.run_method("focus"))
