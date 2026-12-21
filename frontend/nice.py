import os

from nicegui import app, ui

from components.admin_views import build_admin_views
from components.api_client import api_request, fetch_dashboard_snapshot
from components.assignments_dialog import build_event_assignments_dialog
from components.config import CRUD_RESOURCES
from components.dashboard_view import build_dashboard
from components.dialogs import build_event_details_dialog
from components.login import show_login
from components.resource_page import render_resource_page
from components.state import DashboardState


def configure_theme() -> None:
    ui.colors(primary="#111111", secondary="#525252", accent="#737373")
    ui.query("body").style("background-color: #f5f5f5; color: #111111;")


@ui.page("/")
@ui.page("/{_:path}")
def main_page():
    configure_theme()

    user_storage = app.storage.user
    if not user_storage.get("access_token"):
        show_login()
        return

    current_admin = api_request("GET", "/auth/me")
    if not isinstance(current_admin, dict):
        user_storage.pop("access_token", None)
        show_login()
        return

    snapshot = fetch_dashboard_snapshot()
    state = DashboardState(
        events=snapshot["events"],
        finance=snapshot["finance"],
    )

    health = api_request("GET", "/health") or {}
    db_connected = health.get("db") == "connected"
    show_assignments = build_event_assignments_dialog()
    show_event_details = build_event_details_dialog(show_assignments)
    dashboard_view, reload_dashboard = build_dashboard(
        state,
        show_event_details,
    )
    admin_accounts_view, audit_logs_view = build_admin_views()

    def navigate_to(path: str, section: str) -> None:
        state.section = section
        back_button.set_visibility(section != "dashboard")
        ui.navigate.to(path)

    sub_routes = {"/": lambda: dashboard_view()}
    for section in CRUD_RESOURCES:
        sub_routes[f"/{section}"] = lambda s=section: render_resource_page(
            s,
            reload_dashboard,
            state.resource_records,
            on_event_select=show_event_details,
            on_assignments_select=show_assignments,
        )
    sub_routes["/admins"] = lambda: admin_accounts_view()
    sub_routes["/audit-logs"] = lambda: audit_logs_view()

    with ui.header().classes(
        "bg-white text-gray-950 border-b border-gray-200 px-6 py-4 "
        "justify-between items-center"
    ):
        with ui.row().classes("items-center gap-3"):
            ui.label("Event Management").classes("text-xl font-semibold tracking-tight")
            ui.label(current_admin["email"]).classes("text-sm text-gray-500")
            ui.badge(
                "DB: CONNECTED" if db_connected else "DB: DISCONNECTED",
                color="positive" if db_connected else "negative",
            ).classes("rounded-full px-3 py-1")

        back_button = ui.button(
            "Home",
            on_click=lambda _: navigate_to("/", "dashboard"),
        ).props("outline color=primary")
        back_button.set_visibility(False)

        ui.button(
            "Sign out",
            on_click=lambda: (
                user_storage.pop("access_token", None),
                ui.navigate.reload(),
            ),
        ).props("outline")
        
    with ui.row().classes("w-full flex-nowrap items-start gap-6 p-6"):
        with ui.column().classes("grow min-w-0"):
            ui.sub_pages(sub_routes).classes("w-full")

        with ui.card().classes(
            "w-72 shrink-0 rounded-2xl bg-white border border-gray-200 shadow-sm p-5"
        ):
            def nav_item(section: str, label: str) -> None:
                ui.button(
                    label,
                    on_click=lambda _, s=section: navigate_to(f"/{s}", s),
                ).props("flat align=left").classes(
                    "w-full rounded-lg text-left text-gray-700 hover:bg-gray-100"
                )

            ui.label("CORE OPERATIONS").classes(
                "text-xs font-semibold tracking-wider text-gray-500 mb-2"
            )
            nav_item("events", "Events")
            nav_item("venues", "Venues")
            nav_item("clients", "Clients")

            ui.separator().classes("my-3 bg-gray-200")
            ui.label("LOGISTICS & CREW").classes(
                "text-xs font-semibold tracking-wider text-gray-500 mb-2"
            )
            nav_item("services", "Services")
            nav_item("equipment", "Equipment")
            nav_item("staff", "Staff")
            nav_item("vendors", "Vendors")

            ui.separator().classes("my-3 bg-gray-200")
            ui.label("FINANCE").classes(
                "text-xs font-semibold tracking-wider text-gray-500 mb-2"
            )
            nav_item("payments", "Client Payments")
            nav_item("expenses", "Expenses")

            ui.separator().classes("my-3 bg-gray-200")
            ui.label("ADMINISTRATION").classes(
                "text-xs font-semibold tracking-wider text-gray-500 mb-2"
            )
            nav_item("admins", "Administrators")
            nav_item("audit-logs", "Audit Log")


app.native.window_args["maximized"] = True
storage_secret = os.getenv("UI_STORAGE_SECRET", "")
if len(storage_secret) < 32:
    raise RuntimeError("UI_STORAGE_SECRET must contain at least 32 characters")

ui.run(
    title="Event Coordination System",
    host="127.0.0.1",
    reload=False,
    dark=False,
    storage_secret=storage_secret,
)
