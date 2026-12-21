from typing import Any

from nicegui import ui

from .api_client import api_request
from .state import AdminResetState


def build_admin_views() -> tuple[Any, Any]:
    reset_state = AdminResetState()

    @ui.refreshable
    def admin_accounts_view() -> None:
        ui.label("Administrator Accounts").classes("text-xl font-semibold text-gray-950")
        ui.label("Every active administrator has full access to the system.").classes(
            "text-sm text-gray-500 mb-3"
        )
        response = api_request("GET", "/admins")
        if not isinstance(response, dict):
            ui.label("Could not load administrator accounts.").classes("text-gray-500")
            return

        with ui.column().classes("w-full gap-3"):
            for record in response.get("admins", []):
                with ui.card().classes(
                    "w-full rounded-xl p-4 bg-white border border-gray-200 shadow-sm"
                ):
                    with ui.row().classes("w-full items-center justify-between"):
                        with ui.column().classes("gap-1"):
                            ui.label(record["name"]).classes("font-semibold")
                            ui.label(record["email"]).classes("text-sm text-gray-500")
                            ui.label("Active" if record["is_active"] else "Inactive").classes(
                                "text-xs text-gray-500"
                            )
                        with ui.row().classes("gap-2"):
                            ui.button(
                                "Deactivate" if record["is_active"] else "Activate",
                                on_click=lambda _, r=record: set_active(
                                    r,
                                    not bool(r["is_active"]),
                                ),
                            ).props("outline")
                            ui.button(
                                "Reset password",
                                on_click=lambda _, r=record: open_password_reset(r),
                            ).props("outline")

    @ui.refreshable
    def audit_logs_view() -> None:
        ui.label("Audit Log").classes("text-xl font-semibold text-gray-950")
        ui.label("Recent administrator sign-ins and successful changes.").classes(
            "text-sm text-gray-500 mb-3"
        )
        response = api_request("GET", "/audit-logs?limit=100")
        if not isinstance(response, dict):
            ui.label("Could not load audit records.").classes("text-gray-500")
            return
        columns = [
            {"name": "created_at", "label": "Time", "field": "created_at", "align": "left"},
            {"name": "admin_email", "label": "Admin", "field": "admin_email", "align": "left"},
            {"name": "action", "label": "Action", "field": "action", "align": "left"},
            {"name": "resource", "label": "Resource", "field": "resource", "align": "left"},
            {"name": "record_id", "label": "Record ID", "field": "record_id", "align": "left"},
            {"name": "ip_address", "label": "IP fingerprint", "field": "ip_address", "align": "left"},
        ]
        ui.table(
            columns=columns,
            rows=response.get("audit_logs", []),
            row_key="log_id",
        ).props("flat bordered").classes("w-full bg-white text-gray-900")

    with ui.dialog() as create_dialog, ui.card().classes("w-full max-w-md p-6 gap-3"):
        ui.label("Add administrator").classes("text-lg font-semibold")
        name = ui.input("Name").props("outlined").classes("w-full")
        email = ui.input("Email").props("outlined").classes("w-full")
        password = ui.input("Temporary password (12+ characters)").props(
            "outlined type=password"
        ).classes("w-full")

        def create_admin() -> None:
            result = api_request(
                "POST",
                "/admins",
                {
                    "name": name.value or "",
                    "email": email.value or "",
                    "password": password.value or "",
                },
            )
            if result is not None:
                name.value = ""
                email.value = ""
                password.value = ""
                create_dialog.close()
                admin_accounts_view.refresh()

        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=create_dialog.close).props("flat")
            ui.button("Create account", on_click=create_admin).props(
                "unelevated color=primary"
            )

    with ui.dialog() as reset_dialog, ui.card().classes(
        "w-full max-w-md p-6 gap-3"
    ):
        ui.label("Reset administrator password").classes("text-lg font-semibold")
        reset_password = ui.input("New password (12+ characters)").props(
            "outlined type=password"
        ).classes("w-full")

        def reset_admin_password() -> None:
            if reset_state.admin_id is None:
                return
            result = api_request(
                "PUT",
                f"/admins/{reset_state.admin_id}/password",
                {"password": reset_password.value or ""},
            )
            if result is not None:
                reset_password.value = ""
                reset_dialog.close()
                ui.notify("Password updated", type="positive")

        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=reset_dialog.close).props("flat")
            ui.button("Save password", on_click=reset_admin_password).props(
                "unelevated color=primary"
            )

    def open_password_reset(record: dict) -> None:
        reset_state.admin_id = int(record["admin_id"])
        reset_password.value = ""
        reset_dialog.open()

    def set_active(record: dict, is_active: bool) -> None:
        result = api_request(
            "PATCH",
            f'/admins/{record["admin_id"]}',
            {"is_active": is_active},
        )
        if result is not None:
            admin_accounts_view.refresh()

    return admin_accounts_view, audit_logs_view
