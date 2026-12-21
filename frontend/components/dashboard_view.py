import asyncio
from typing import Any

from nicegui import ui

from .dashboard import _refresh_dashboard_async


def build_dashboard(state: Any, show_event_details: Any) -> tuple[Any, Any]:
    @ui.refreshable
    def events_table() -> None:
        search = state.dash_search.strip().lower()
        status = state.dash_status
        filtered = [
            event
            for event in state.events
            if (status == "All" or str(event.get("status", "")).lower() == status.lower())
            and (
                not search
                or any(search in str(value or "").lower() for value in event.values())
            )
        ]
        rows = [
            {
                **event,
                "base_rate": (
                    f'₱{float(event["base_rate"]):,.2f}'
                    if event.get("base_rate") not in (None, "")
                    else ""
                ),
            }
            for event in filtered
        ]
        columns = [
            {"name": "title", "label": "Title", "field": "title", "sortable": True, "align": "left"},
            {"name": "client", "label": "Client", "field": "client", "sortable": True, "align": "left"},
            {"name": "venue", "label": "Venue", "field": "venue", "sortable": True, "align": "left"},
            {"name": "location", "label": "Location", "field": "location", "align": "left"},
            {"name": "base_rate", "label": "Base Rate", "field": "base_rate", "align": "right"},
            {"name": "event_date", "label": "Date", "field": "event_date", "align": "left"},
            {"name": "status", "label": "Status", "field": "status", "align": "left"},
        ]
        table = ui.table(
            columns=columns,
            rows=rows,
            row_key="event_id",
        ).props("flat bordered").classes("w-full bg-white text-gray-900")

        raw_by_id = {
            str(event.get("event_id")): event
            for event in filtered
        }

        def on_row_click(event: Any) -> None:
            args = event.args if isinstance(event.args, list) else []
            row = args[1] if len(args) > 1 and isinstance(args[1], dict) else {}
            show_event_details(raw_by_id.get(str(row.get("event_id"))) or row)

        table.on("rowClick", on_row_click)

    @ui.refreshable
    def dashboard_view() -> None:
        events = state.events
        finance = state.finance

        with ui.grid(columns=3).classes("w-full gap-4 mb-3"):
            for label, value in (
                ("Total Events", str(len(events))),
                ("Scheduled", str(sum(e.get("status") == "Scheduled" for e in events))),
                ("Completed", str(sum(e.get("status") == "Completed" for e in events))),
            ):
                with ui.card().classes("rounded-xl p-5 bg-white border border-gray-200 shadow-sm"):
                    ui.label(label).classes("text-xs uppercase tracking-wide text-gray-500")
                    ui.label(value).classes("text-2xl font-bold text-gray-950")

        with ui.grid(columns=3).classes("w-full gap-4 mb-5"):
            net = finance["paid"] - finance["expenses"]
            for label, value in (
                ("Total Billed", finance["billed"]),
                ("Amount Paid", finance["paid"]),
                ("Net (Paid - Expenses)", net),
            ):
                with ui.card().classes("rounded-xl p-5 bg-white border border-gray-200 shadow-sm"):
                    ui.label(label).classes("text-xs uppercase tracking-wide text-gray-500")
                    ui.label(f"₱{value:,.2f}").classes("text-xl font-bold text-gray-950")

        with ui.row().classes("w-full items-center justify-between mb-2"):
            ui.label("Recent Events").classes("text-base font-semibold text-gray-950")
            with ui.row().classes("items-center gap-2"):
                search = ui.input(
                    "Search events",
                    value=state.dash_search,
                ).props("dense outlined clearable").classes("w-52")
                status = ui.select(
                    ["All", "Scheduled", "Completed", "Cancelled"],
                    value=state.dash_status,
                    label="Status",
                ).props("dense outlined").classes("w-36")

                def apply_filters() -> None:
                    state.dash_search = search.value or ""
                    state.dash_status = status.value or "All"
                    events_table.refresh()

                search.on_value_change(lambda _: apply_filters())
                status.on_value_change(lambda _: apply_filters())

        events_table()

    def reload_dashboard() -> None:
        dashboard_view.refresh()
        asyncio.create_task(_refresh_dashboard_async(state, dashboard_view.refresh))

    return dashboard_view, reload_dashboard
