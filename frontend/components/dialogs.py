from typing import Any

from nicegui import ui

from .formatters import _format_peso, _format_time_12h

def build_event_details_dialog(on_manage_assignments=None):
    field_labels: dict[str, Any] = {}
    current_event: dict[str, Any] = {"row": None}
    manage_assignments_button: Any | None = None

    def open_assignments() -> None:
        row = current_event["row"]
        if row and callable(on_manage_assignments):
            on_manage_assignments(row)

    with ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-lg rounded-2xl p-6 gap-4 bg-white text-gray-900 border border-gray-200 shadow-xl"
    ):
        title_lbl = ui.label("").classes("text-lg font-bold text-gray-950")
        ui.separator().classes("bg-gray-200")

        detail_rows = [
            ("status", "Status"),
            ("date", "Date"),
            ("time", "Time"),
            ("client", "Client"),
            ("venue", "Venue"),
            ("location", "Location"),
            ("rate", "Base Rate"),
        ]

        with ui.grid(columns="110px 1fr").classes("w-full gap-y-2 gap-x-3 items-start text-sm"):
            for k, label_text in detail_rows:
                ui.label(label_text).classes("font-semibold text-gray-500")
                field_labels[k] = ui.label("—").classes("text-gray-900 break-words")

        ui.separator().classes("bg-gray-200")

        with ui.column().classes("w-full gap-1"):
            ui.label("Description").classes("text-xs font-semibold uppercase text-gray-500")
            desc_card = ui.card().classes(
                "w-full bg-gray-50 border border-gray-200 shadow-none p-3"
            )
            with desc_card:
                desc_lbl = ui.label("").classes("text-sm text-gray-700 whitespace-pre-wrap break-words")

        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Close", on_click=dlg.close).props("color=primary")
            if callable(on_manage_assignments):
                manage_assignments_button = ui.button(
                    "Manage assignments",
                    on_click=open_assignments,
                ).props("unelevated color=primary")

    def show_event(row: dict[str, Any], ref_maps: dict[str, dict[int, str]] | None = None) -> None:
        current_event["row"] = row
        title_lbl.text = str(row.get("title") or "Untitled Event")
        if manage_assignments_button is not None:
            if str(row.get("status") or "").casefold() == "scheduled":
                manage_assignments_button.enable()
            else:
                manage_assignments_button.disable()

        client_display = row.get("client")
        if not client_display and ref_maps and row.get("client_id") is not None:
            try:
                client_display = ref_maps.get("client", {}).get(int(row["client_id"]), str(row["client_id"]))
            except (ValueError, TypeError):
                client_display = str(row["client_id"])

        venue_display = row.get("venue")
        if not venue_display and ref_maps and row.get("venue_id") is not None:
            try:
                venue_display = ref_maps.get("venue", {}).get(int(row["venue_id"]), str(row["venue_id"]))
            except (ValueError, TypeError):
                venue_display = str(row["venue_id"])

        start_fmt = _format_time_12h(row.get("start_time"))
        end_fmt = _format_time_12h(row.get("end_time"))
        if start_fmt and end_fmt:
            time_display = f"{start_fmt} – {end_fmt}"
        else:
            time_display = start_fmt or end_fmt or "—"

        raw_rate = row.get("base_rate")
        rate_display = (
            _format_peso(raw_rate)
            if raw_rate is not None and str(raw_rate).strip() != ""
            else "—"
        )

        field_labels["status"].text = str(row.get("status") or "—")
        field_labels["date"].text = str(row.get("event_date") or "—")
        field_labels["time"].text = time_display
        field_labels["client"].text = str(client_display) if client_display else "—"
        field_labels["venue"].text = str(venue_display) if venue_display else "—"
        field_labels["location"].text = str(row.get("location") or "—")
        field_labels["rate"].text = rate_display

        raw_desc = (row.get("description") or "").strip()
        desc_lbl.text = raw_desc if raw_desc else "No description provided."
        dlg.open()

    return show_event
