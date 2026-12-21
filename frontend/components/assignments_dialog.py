from typing import Any

from nicegui import ui

from .api_client import api_request
from .formatters import _format_peso


def build_event_assignments_dialog():
    event_state: dict[str, Any] = {"event_id": None}
    editable_state = {"value": False}
    rows_by_kind: dict[str, list[dict[str, Any]]] = {
        "services": [],
        "equipment": [],
        "staff": [],
    }
    options_by_kind: dict[str, dict[int, str]] = {
        "services": {},
        "equipment": {},
        "staff": {},
    }
    staff_roles_by_id: dict[int, str] = {}
    row_containers: dict[str, Any] = {}
    row_definitions = {
        "services": ("Service", "service_id", "quantity"),
        "equipment": ("Equipment", "equipment_id", "quantity_allocated"),
        "staff": ("Crew member", "staff_id", "shift_role"),
    }

    with ui.dialog() as dialog, ui.card().classes(
        "w-full max-w-3xl rounded-2xl p-6 gap-4 bg-white text-gray-900 "
        "border border-gray-200 shadow-xl max-h-[90vh] overflow-y-auto"
    ):
        title = ui.label("Event assignments").classes("text-lg font-bold text-gray-950")
        ui.label(
            "Choose the services, equipment, and crew assigned to this event. "
            "Availability is checked when you save."
        ).classes("text-sm text-gray-500")

        for kind, (label, _, _) in row_definitions.items():
            with ui.card().classes(
                "w-full rounded-xl p-4 gap-3 bg-gray-50 border border-gray-200 shadow-none"
            ):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label(label).classes("font-semibold text-gray-800")
                    ui.button(
                        f"Add {label.lower()}",
                        on_click=lambda _, k=kind: add_row(k),
                    ).props("flat dense color=primary")
                row_containers[kind] = ui.column().classes("w-full gap-2")

        with ui.row().classes("w-full justify-end gap-2 mt-1"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            save_button = ui.button("Save assignments").props("unelevated color=primary")

    def render_rows(kind: str) -> None:
        container = row_containers[kind]
        container.clear()
        label, id_key, value_key = row_definitions[kind]
        rows = rows_by_kind[kind]
        can_edit = editable_state["value"]

        with container:
            if not rows:
                ui.label(f"No {label.lower()}s assigned.").classes("text-sm text-gray-500")
            for index, row in enumerate(rows):
                with ui.row().classes("w-full items-center gap-2"):
                    select = ui.select(
                        options=options_by_kind[kind],
                        value=row.get(id_key),
                        label=label,
                        with_input=True,
                        clearable=True,
                    ).props("outlined dense").classes("grow")
                    if not can_edit:
                        select.disable()
                    select.on_value_change(
                        lambda event, target=row, key=id_key: target.update({key: event.value})
                    )

                    if kind != "staff":
                        quantity = ui.number(
                            "Quantity",
                            value=int(row.get(value_key) or 1),
                            min=1,
                            step=1,
                        ).props("outlined dense").classes("w-32")
                        if not can_edit:
                            quantity.disable()
                        quantity.on_value_change(
                            lambda event, target=row, key=value_key: target.update(
                                {key: event.value}
                            )
                        )

                    if can_edit:
                        ui.button(
                            icon="close",
                            on_click=lambda _, k=kind, i=index: remove_row(k, i),
                        ).props("flat round dense").tooltip("Remove")

    def add_row(kind: str) -> None:
        _, id_key, value_key = row_definitions[kind]
        initial_value: Any = "" if kind == "staff" else 1
        rows_by_kind[kind].append({id_key: None, value_key: initial_value})
        render_rows(kind)

    def remove_row(kind: str, index: int) -> None:
        if 0 <= index < len(rows_by_kind[kind]):
            rows_by_kind[kind].pop(index)
            render_rows(kind)

    def save_assignments() -> None:
        event_id = event_state["event_id"]
        if event_id is None:
            ui.notify("Select an event before saving assignments.", type="warning")
            return

        payload: dict[str, list[dict[str, Any]]] = {
            "services": [],
            "equipment": [],
            "staff": [],
        }
        for kind, (label, id_key, value_key) in row_definitions.items():
            seen_ids: set[int] = set()
            for row in rows_by_kind[kind]:
                try:
                    resource_id = int(row.get(id_key))
                except (TypeError, ValueError):
                    ui.notify(f"Choose a {label.lower()} for every row.", type="warning")
                    return

                if resource_id not in options_by_kind[kind]:
                    ui.notify(f"That {label.lower()} is no longer available.", type="warning")
                    return
                if resource_id in seen_ids:
                    ui.notify(f"Do not assign the same {label.lower()} more than once.", type="warning")
                    return
                seen_ids.add(resource_id)

                if kind == "staff":
                    shift_role = staff_roles_by_id.get(resource_id, "").strip()
                    if not shift_role:
                        ui.notify(
                            "Set a role for each crew member in the staff list before assigning them.",
                            type="warning",
                        )
                        return
                    payload[kind].append(
                        {"staff_id": resource_id, "shift_role": shift_role}
                    )
                else:
                    try:
                        quantity = int(row.get(value_key) or 0)
                    except (TypeError, ValueError):
                        quantity = 0
                    if quantity < 1:
                        ui.notify(f"Enter a valid quantity for each {label.lower()}.", type="warning")
                        return
                    payload[kind].append(
                        {id_key: resource_id, value_key: quantity}
                    )

        result = api_request(
            "PUT",
            f'/events/{event_id}/allocations',
            payload,
        )
        if result is not None:
            ui.notify("Event assignments saved.", type="positive")
            dialog.close()

    save_button.on_click(save_assignments)

    def open_for(event: dict[str, Any]) -> None:
        try:
            event_id = int(event["event_id"])
        except (KeyError, TypeError, ValueError):
            ui.notify("Could not identify the selected event.", type="negative")
            return

        catalogs: dict[str, tuple[str, str, str]] = {
            "services": ("/services", "services", "service_id"),
            "equipment": ("/equipment", "equipment", "equipment_id"),
            "staff": ("/staff", "staff", "staff_id"),
        }
        catalog_rows: dict[str, list[dict[str, Any]]] = {}
        for kind, (endpoint, response_key, id_key) in catalogs.items():
            response = api_request("GET", endpoint)
            if response is None:
                return
            if not isinstance(response, dict) or not isinstance(
                response.get(response_key), list
            ):
                ui.notify(f"Could not load the {kind} list.", type="negative")
                return
            catalog_rows[kind] = response[response_key]
            options: dict[int, str] = {}
            for row in catalog_rows[kind]:
                if row.get(id_key) is None:
                    continue
                resource_id = int(row[id_key])
                if kind == "services":
                    label = str(row.get("service_name") or "Service")
                    if row.get("unit_price") is not None:
                        label = f"{label} — {_format_peso(row['unit_price'])}"
                elif kind == "equipment":
                    label = (
                        f"{row.get('item_name') or 'Equipment'} "
                        f"(stock: {row.get('total_stock', 0)})"
                    )
                else:
                    label = str(row.get("name") or "Crew member")
                    role = str(row.get("role") or "").strip()
                    staff_roles_by_id[resource_id] = role
                    if role:
                        label = f"{label} — {role}"
                options[resource_id] = label
            options_by_kind[kind] = options

        allocation_response = api_request(
            "GET",
            f"/events/{event_id}/allocations",
        )
        if allocation_response is None:
            return
        if not isinstance(allocation_response, dict):
            ui.notify("The event assignments could not be loaded.", type="negative")
            return
        allocations = allocation_response.get("allocations")
        if not isinstance(allocations, dict):
            ui.notify("The event assignments could not be loaded.", type="negative")
            return

        event_state["event_id"] = event_id
        editable_state["value"] = str(event.get("status") or "").casefold() == "scheduled"
        title.text = f'Assignments — {event.get("title") or "Event"}'

        for kind, (_, id_key, value_key) in row_definitions.items():
            existing = allocations.get(kind, [])
            rows_by_kind[kind] = [
                {
                    id_key: int(row[id_key]),
                    value_key: row.get(value_key),
                }
                for row in existing
                if isinstance(row, dict) and row.get(id_key) is not None
            ] if isinstance(existing, list) else []
            render_rows(kind)

        if not editable_state["value"]:
            ui.notify(
                "Assignments can only be changed while an event is Scheduled.",
                type="warning",
            )
        if editable_state["value"]:
            save_button.enable()
        else:
            save_button.disable()
        dialog.open()

    return open_for
