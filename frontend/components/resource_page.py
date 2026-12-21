import asyncio
from datetime import date, time
from typing import Any

import httpx
from nicegui import ui

from .api_client import api_request, load_reference_options, _extract_created_id, _invalidate_caches
from .config import CRUD_RESOURCES, EVENT_STATUSES, REFERENCE_OPTIONS_CACHE, REFERENCE_SOURCES
from .formatters import _normalize_input_date, _normalize_input_time
from .resource_table import render_resource_table
from .state import DeleteState, FormState, SavingState

def render_resource_page(
    section: str,
    on_data_changed: Any,
    records_cache: dict[str, list[dict[str, Any]]],
    on_event_select: Any = None,
    on_assignments_select: Any = None,
) -> None:
    resource = CRUD_RESOURCES[section]
    fields = resource["fields"]
    ref_kinds = list(
        dict.fromkeys(
            field["kind"]
            for field in fields
            if field["kind"] in REFERENCE_SOURCES
        )
    )

    ui.label(resource["label"]).classes("text-xl font-semibold text-gray-950")
    cached_rows = records_cache.get(section)

    if cached_rows is None:
        response = api_request("GET", resource["endpoint"])
        if response is None:
            ui.label("Could not load records. Check the API connection.").classes("text-gray-500")
            return
        raw_rows = response.get(resource["response_key"], [])
        records: list[dict[str, Any]] = list(raw_rows) if isinstance(raw_rows, list) else []
        records_cache[section] = records
    else:
        records = list(cached_rows)

    ref_maps: dict[str, dict[int, str]] = {}
    for kind in ref_kinds:
        if kind in REFERENCE_OPTIONS_CACHE:
            ref_maps[kind] = REFERENCE_OPTIONS_CACHE[kind]
        else:
            _, resp_key, id_key, label_key = REFERENCE_SOURCES[kind]
            res = api_request("GET", REFERENCE_SOURCES[kind][0])
            rows = res.get(resp_key, []) if isinstance(res, dict) else []
            ref_maps[kind] = {
                int(r[id_key]): str(r[label_key])
                for r in rows
                if r.get(id_key) is not None
            }
            REFERENCE_OPTIONS_CACHE[kind] = ref_maps[kind]

    form_mode = FormState()
    saving = SavingState()
    controls: dict[str, Any] = {}
    dom_ids: dict[str, str] = {}
    event_subforms: dict[str, Any] = {}

    def _build_field_control(field: dict[str, Any], custom_label: str | None = None) -> Any:
        key = field["key"]
        kind = field["kind"]
        default = field.get("default")
        label = custom_label or field["label"]

        if kind in REFERENCE_SOURCES:
            ctrl = ui.select(
                options={},
                label=label,
                with_input=True,
                clearable=True,
            ).props("outlined dense").classes("w-full")
        elif kind == "status":
            options = field.get("options", EVENT_STATUSES)
            ctrl = ui.select(
                options,
                label=label,
                value=default or options[0],
            ).props("outlined dense").classes("w-full")
        elif kind == "date":
            dom_id = f"inp-{section}-{key}"
            dom_ids[key] = dom_id
            with ui.column().classes("w-full gap-1"):
                ui.label(label).classes("text-xs text-gray-500")
                ctrl = ui.html(
                    f'<input id="{dom_id}" type="date" style="color-scheme: light;" '
                    f'class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white text-gray-900" />'
                ).classes("w-full")
        elif kind == "time":
            dom_id = f"inp-{section}-{key}"
            dom_ids[key] = dom_id
            with ui.column().classes("w-full gap-1"):
                ui.label(label).classes("text-xs text-gray-500")
                ctrl = ui.html(
                    f'<input id="{dom_id}" type="time" step="60" style="color-scheme: light;" '
                    f'class="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white text-gray-900" />'
                ).classes("w-full")
        elif kind in ("number", "integer"):
            ctrl = ui.number(
                label,
                value=float(default or 0),
                min=0,
                step=1 if kind == "integer" else 0.01,
            ).props("outlined dense").classes("w-full")
        elif key == "description" or kind == "textarea":
            ctrl = ui.textarea(
                label,
                value=str(default or ""),
            ).props("outlined autogrow rows=3").classes("w-full [&_textarea]:min-h-[72px]")
        else:
            ctrl = ui.input(
                label,
                value=str(default or ""),
            ).props("outlined dense").classes("w-full")

        controls[key] = ctrl
        return ctrl

    field_by_key = {f["key"]: f for f in fields}
    dialog_width = "max-w-2xl" if section == "events" else "max-w-lg"

    with ui.dialog() as form_dialog, ui.card().classes(
        f"w-full {dialog_width} rounded-2xl p-6 gap-4 bg-white text-gray-900 border border-gray-200 shadow-xl max-h-[90vh] overflow-y-auto"
    ):
        form_title = ui.label(f'Add {resource["label"].rstrip("s")}').classes(
            "text-lg font-bold text-gray-950"
        )

        if section == "events":
            with ui.card().classes("w-full rounded-xl p-4 gap-2 bg-gray-50 border border-gray-200 shadow-none"):
                ui.label("EVENT DETAILS").classes("text-xs font-semibold tracking-wider text-gray-500")
                with ui.grid(columns="2fr 1fr").classes("w-full gap-2"):
                    _build_field_control(field_by_key["title"])
                    _build_field_control(field_by_key["status"])
                _build_field_control(field_by_key["description"])

            with ui.card().classes("w-full rounded-xl p-4 gap-2 bg-gray-50 border border-gray-200 shadow-none"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("CLIENT").classes("text-xs font-semibold tracking-wider text-gray-500")
                    client_mode = ui.toggle(
                        {"existing": "Existing Client", "new": "New Client"},
                        value="existing",
                    ).props("dense unelevated toggle-color=primary color=white text-color=gray-700")

                existing_client_box = ui.column().classes("w-full")
                with existing_client_box:
                    _build_field_control(field_by_key["client_id"], custom_label="Select Client")

                new_client_box = ui.column().classes("w-full gap-2 hidden")
                with new_client_box:
                    new_client_name = ui.input("Client Name").props("outlined dense").classes("w-full")
                    with ui.grid(columns=2).classes("w-full gap-2"):
                        new_client_phone = ui.input("Phone Number").props("outlined dense").classes("w-full")
                        new_client_email = ui.input("Email Address").props("outlined dense").classes("w-full")

                def _on_client_mode_change(e: Any) -> None:
                    is_new = e.value == "new"
                    existing_client_box.set_visibility(not is_new)
                    if is_new:
                        new_client_box.classes(remove="hidden")
                    else:
                        new_client_box.classes(add="hidden")

                client_mode.on_value_change(_on_client_mode_change)
                event_subforms["client"] = {
                    "mode": client_mode,
                    "existing_box": existing_client_box,
                    "new_box": new_client_box,
                    "name": new_client_name,
                    "phone": new_client_phone,
                    "email": new_client_email,
                }

            with ui.card().classes("w-full rounded-xl p-4 gap-2 bg-gray-50 border border-gray-200 shadow-none"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("VENUE").classes("text-xs font-semibold tracking-wider text-gray-500")
                    venue_mode = ui.toggle(
                        {"existing": "Existing Venue", "new": "New Venue"},
                        value="existing",
                    ).props("dense unelevated toggle-color=primary color=white text-color=gray-700")

                existing_venue_box = ui.column().classes("w-full")
                with existing_venue_box:
                    _build_field_control(field_by_key["venue_id"], custom_label="Select Venue")

                new_venue_box = ui.column().classes("w-full gap-2 hidden")
                with new_venue_box:
                    with ui.grid(columns="2fr 1fr").classes("w-full gap-2"):
                        new_venue_name = ui.input("Venue Name").props("outlined dense").classes("w-full")
                        new_venue_capacity = ui.number("Capacity", value=0, min=0, step=1).props(
                            "outlined dense"
                        ).classes("w-full")
                    with ui.grid(columns="2fr 1fr").classes("w-full gap-2"):
                        new_venue_location = ui.input("Location").props("outlined dense").classes("w-full")
                        new_venue_rate = ui.number("Base Rate", value=0, min=0, step=0.01).props(
                            "outlined dense"
                        ).classes("w-full")

                def _on_venue_mode_change(e: Any) -> None:
                    is_new = e.value == "new"
                    existing_venue_box.set_visibility(not is_new)
                    if is_new:
                        new_venue_box.classes(remove="hidden")
                    else:
                        new_venue_box.classes(add="hidden")

                venue_mode.on_value_change(_on_venue_mode_change)
                event_subforms["venue"] = {
                    "mode": venue_mode,
                    "existing_box": existing_venue_box,
                    "new_box": new_venue_box,
                    "name": new_venue_name,
                    "capacity": new_venue_capacity,
                    "location": new_venue_location,
                    "base_rate": new_venue_rate,
                }

            with ui.card().classes("w-full rounded-xl p-4 gap-2 bg-gray-50 border border-gray-200 shadow-none"):
                ui.label("SCHEDULE").classes("text-xs font-semibold tracking-wider text-gray-500")
                with ui.grid(columns=3).classes("w-full gap-2"):
                    _build_field_control(field_by_key["event_date"])
                    _build_field_control(field_by_key["start_time"])
                    _build_field_control(field_by_key["end_time"])
        else:
            for field in fields:
                _build_field_control(field)

        async def _set_html_input_value(dom_id: str, val: str) -> None:
            safe_val = val.replace("\\", "\\\\").replace("'", "\\'")
            await ui.run_javascript(
                f"const el = document.getElementById('{dom_id}'); if (el) el.value = '{safe_val}';"
            )

        async def _get_html_input_value(dom_id: str) -> str:
            res = await ui.run_javascript(
                f"const el = document.getElementById('{dom_id}'); return el ? el.value : '';"
            )
            return str(res or "")

        async def open_form(record: dict[str, Any] | None = None) -> None:
            form_mode.record = record
            form_title.text = (
                f'Edit {resource["label"].rstrip("s")}'
                if record
                else f'Add {resource["label"].rstrip("s")}'
            )

            if section == "events":
                c_sub = event_subforms["client"]
                c_sub["mode"].value = "existing"
                c_sub["existing_box"].set_visibility(True)
                c_sub["new_box"].classes(add="hidden")
                c_sub["name"].value = ""
                c_sub["phone"].value = ""
                c_sub["email"].value = ""

                v_sub = event_subforms["venue"]
                v_sub["mode"].value = "existing"
                v_sub["existing_box"].set_visibility(True)
                v_sub["new_box"].classes(add="hidden")
                v_sub["name"].value = ""
                v_sub["capacity"].value = 0
                v_sub["location"].value = ""
                v_sub["base_rate"].value = 0

            for field in fields:
                key = field["key"]
                kind = field["kind"]
                value = record.get(key) if record else field.get("default")

                if kind in ("number", "integer"):
                    controls[key].value = float(value or 0)
                elif kind in REFERENCE_SOURCES:
                    controls[key].options = REFERENCE_OPTIONS_CACHE.get(kind, {})
                    controls[key].value = int(value) if value is not None else None
                elif kind in ("date", "time"):
                    pass
                else:
                    controls[key].value = str(value or "")

            form_dialog.open()
            await asyncio.sleep(0.05)

            for field in fields:
                key = field["key"]
                kind = field["kind"]
                if kind in ("date", "time"):
                    value = record.get(key) if record else field.get("default")
                    formatted = (
                        _normalize_input_date(value)
                        if kind == "date"
                        else _normalize_input_time(value)
                    )
                    await _set_html_input_value(dom_ids[key], formatted)

            if ref_kinds:
                try:
                    options_by_kind = await load_reference_options(ref_kinds)
                except httpx.HTTPError as exc:
                    ui.notify(f"Unable to load dropdown options: {exc}", type="negative")
                    return

                for field in fields:
                    key = field["key"]
                    kind = field["kind"]
                    if kind in options_by_kind:
                        value = record.get(key) if record else field.get("default")
                        controls[key].options = options_by_kind[kind]
                        controls[key].value = int(value) if value is not None else None
                        controls[key].update()

        async def _create_or_match_reference(
            kind: str,
            endpoint: str,
            id_key: str,
            match_name: str,
            create_payload: dict[str, Any],
            cache_section: str,
            notify_label: str,
        ) -> int | None:
            ref_map = REFERENCE_OPTIONS_CACHE.get(kind)
            if not ref_map:
                loaded = await load_reference_options([kind])
                ref_map = loaded.get(kind, {})

            for existing_id, existing_name in ref_map.items():
                if str(existing_name).strip().lower() == match_name.lower():
                    return int(existing_id)

            created = api_request("POST", endpoint, create_payload)
            if created is None:
                return None

            new_id = _extract_created_id(created, id_key)
            if new_id is None:
                refreshed = await load_reference_options([kind], force_refresh=True)
                for rid, rname in refreshed.get(kind, {}).items():
                    if str(rname).strip().lower() == match_name.lower():
                        new_id = int(rid)
                        break
            else:
                new_id = int(new_id)
                REFERENCE_OPTIONS_CACHE.setdefault(kind, {})[new_id] = match_name

            if new_id is None:
                ui.notify(f"{notify_label} was created, but could not determine its new ID.", type="warning")
                return None

            ref_maps[kind] = REFERENCE_OPTIONS_CACHE.get(kind, {})
            records_cache.pop(cache_section, None)
            ui.notify(f'Added new {notify_label.lower()} "{match_name}".', type="positive")
            return new_id

        async def _resolve_event_client_id(raw_value: Any) -> int | None:
            c_sub = event_subforms["client"]
            if c_sub["mode"].value == "new":
                typed_name = str(c_sub["name"].value or "").strip()
                if not typed_name:
                    ui.notify("Client Name is required.", type="warning")
                    return None
                phone_val = str(c_sub["phone"].value or "").strip()
                email_val = str(c_sub["email"].value or "").strip()
                return await _create_or_match_reference(
                    kind="client",
                    endpoint="/clients",
                    id_key="client_id",
                    match_name=typed_name,
                    create_payload={"name": typed_name, "email": email_val, "phone": phone_val},
                    cache_section="clients",
                    notify_label="Client",
                )

            if raw_value is None or raw_value == "":
                ui.notify("Select a client.", type="warning")
                return None
            return int(raw_value)

        async def _resolve_event_venue_id(raw_value: Any) -> int | None:
            v_sub = event_subforms["venue"]
            if v_sub["mode"].value == "new":
                typed_name = str(v_sub["name"].value or "").strip()
                if not typed_name:
                    ui.notify("Venue Name is required.", type="warning")
                    return None
                capacity_val = int(v_sub["capacity"].value or 0)
                location_val = str(v_sub["location"].value or "").strip()
                rate_val = float(v_sub["base_rate"].value or 0)
                return await _create_or_match_reference(
                    kind="venue",
                    endpoint="/venues",
                    id_key="venue_id",
                    match_name=typed_name,
                    create_payload={
                        "name": typed_name,
                        "capacity": capacity_val,
                        "location": location_val,
                        "base_rate": rate_val,
                    },
                    cache_section="venues",
                    notify_label="Venue",
                )

            if raw_value is None or raw_value == "":
                ui.notify("Select a venue.", type="warning")
                return None
            return int(raw_value)

        def _reload_current_section_table() -> None:
            nonlocal records
            fresh = api_request("GET", resource["endpoint"])
            if isinstance(fresh, dict):
                raw_rows = fresh.get(resource["response_key"])
                records = list(raw_rows) if isinstance(raw_rows, list) else []
                records_cache[section] = records
            refresh_table()

        async def save_record() -> None:
            if saving.active:
                return

            payload: dict[str, Any] = {}

            for field in fields:
                key = field["key"]
                kind = field["kind"]
                optional = bool(field.get("optional", False))

                if kind in ("date", "time"):
                    raw = await _get_html_input_value(dom_ids[key])
                    text = raw.strip()
                    if not text:
                        if not optional:
                            ui.notify(f'{field["label"]} is required.', type="warning")
                            return
                        payload[key] = None
                    elif kind == "date":
                        try:
                            date.fromisoformat(text)
                        except ValueError:
                            ui.notify("Enter a valid date in YYYY-MM-DD format.", type="warning")
                            return
                        payload[key] = text
                    else:
                        try:
                            time.fromisoformat(text)
                        except ValueError:
                            ui.notify("Enter a valid time (e.g. 09:00).", type="warning")
                            return
                        payload[key] = text
                    continue

                value = controls[key].value

                if section == "events" and key == "client_id":
                    resolved_client_id = await _resolve_event_client_id(value)
                    if resolved_client_id is None:
                        return
                    payload[key] = resolved_client_id
                elif section == "events" and key == "venue_id":
                    resolved_venue_id = await _resolve_event_venue_id(value)
                    if resolved_venue_id is None:
                        return
                    payload[key] = resolved_venue_id
                elif kind in REFERENCE_SOURCES:
                    if value is None or value == "":
                        if not optional:
                            ui.notify(f'{field["label"]} is required.', type="warning")
                            return
                        payload[key] = None
                    else:
                        try:
                            payload[key] = int(value)
                        except (ValueError, TypeError):
                            ui.notify(
                                f'Select a matching {field["label"].lower()} from the list.',
                                type="warning",
                            )
                            return
                elif kind == "integer":
                    payload[key] = int(value or 0)
                elif kind == "number":
                    payload[key] = float(value or 0)
                elif kind == "status":
                    options = field.get("options", EVENT_STATUSES)
                    if value not in options:
                        ui.notify(
                            f'Select a valid {field["label"].lower()}.',
                            type="warning",
                        )
                        return
                    payload[key] = value
                else:
                    text = str(value or "").strip()
                    if not text and not optional:
                        ui.notify(f'{field["label"]} is required.', type="warning")
                        return
                    payload[key] = text or None if optional else text

            record = form_mode.record
            now = asyncio.get_running_loop().time()
            sig = (not record, resource["endpoint"], tuple(sorted(payload.items())))
            if not record and saving.last_sig == sig and (now - saving.last_ts) < 3.0:
                return

            saving.active = True
            save_btn.disable()
            try:
                if record:
                    path = f'{resource["endpoint"]}/{record[resource["id_key"]]}'
                    result = api_request("PATCH", path, payload)
                else:
                    result = api_request("POST", resource["endpoint"], payload)

                if result is not None:
                    if not record:
                        saving.last_sig = sig
                        saving.last_ts = asyncio.get_running_loop().time()
                    ui.notify("Saved.", type="positive")
                    form_dialog.close()
                    _invalidate_caches(section, records_cache)
                    _reload_current_section_table()
                    on_data_changed()
            finally:
                saving.active = False
                save_btn.enable()

        with ui.row().classes("w-full justify-end gap-2 mt-1"):
            ui.button("Cancel", on_click=form_dialog.close).props("flat")
            save_btn = ui.button("Save", on_click=save_record).props("color=primary")

    pending_delete = DeleteState()

    with ui.dialog() as delete_dialog, ui.card().classes(
        "rounded-2xl p-5 bg-white text-gray-900 border border-gray-200 shadow-xl"
    ):
        ui.label("Delete this record?").classes("text-gray-900")
        with ui.row().classes("justify-end gap-2 mt-3"):
            ui.button("Cancel", on_click=delete_dialog.close).props("flat")

            def confirm_delete() -> None:
                record = pending_delete.record
                if not record:
                    return
                path = f'{resource["endpoint"]}/{record[resource["id_key"]]}'
                result = api_request("DELETE", path)
                if result is not None:
                    ui.notify("Deleted.", type="positive")
                    delete_dialog.close()
                    _invalidate_caches(section, records_cache)
                    _reload_current_section_table()
                    on_data_changed()

            ui.button("Delete", on_click=confirm_delete).props("color=negative")

    def ask_delete(record: dict[str, Any]) -> None:
        pending_delete.record = record
        delete_dialog.open()

    def edit_handler(row: dict[str, Any]):
        async def handle():
            await open_form(row)
        return handle

    def delete_handler(row: dict[str, Any]):
        def handle():
            ask_delete(row)
        return handle

    def select_event_handler(row: dict[str, Any]):
        def handle(_: Any = None) -> None:
            if callable(on_event_select):
                on_event_select(row, ref_maps)
        return handle

    def assignments_handler(row: dict[str, Any]):
        def handle(_: Any = None) -> None:
            if callable(on_assignments_select):
                on_assignments_select(row)
        return handle

    refresh_table = render_resource_table(
        section=section,
        resource=resource,
        fields=fields,
        get_records=lambda: records,
        ref_maps=ref_maps,
        open_form=open_form,
        edit_handler=edit_handler,
        delete_handler=delete_handler,
        select_event_handler=select_event_handler,
        assignments_handler=assignments_handler,
    )
