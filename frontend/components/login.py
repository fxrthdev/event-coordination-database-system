from nicegui import app, ui

from .api_client import api_request


def show_login() -> None:
    with ui.column().classes("w-full min-h-screen items-center justify-center p-6"):
        with ui.card().classes("w-full max-w-md rounded-2xl p-8 gap-4"):
            ui.label("Event Coordination").classes("text-2xl font-bold")
            ui.label("Sign in with your administrator account").classes(
                "text-sm text-gray-500"
            )
            email = ui.input("Email").props(
                "outlined autocomplete=username"
            ).classes("w-full")
            password = ui.input("Password").props(
                "outlined type=password autocomplete=current-password"
            ).classes("w-full")

            def sign_in() -> None:
                result = api_request(
                    "POST",
                    "/auth/login",
                    {
                        "email": email.value or "",
                        "password": password.value or "",
                    },
                    authenticated=False,
                )
                if isinstance(result, dict) and result.get("access_token"):
                    app.storage.user["access_token"] = result["access_token"]
                    ui.navigate.reload()

            password.on("keydown.enter", lambda _: sign_in())
            ui.button("Sign in", on_click=sign_in).props(
                "unelevated color=primary"
            ).classes("w-full")
