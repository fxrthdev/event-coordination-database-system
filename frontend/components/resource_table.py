from typing import Any, Callable

from nicegui import ui

from .api_client import _matches_filters
from .config import EVENT_STATUSES, MONEY_KEYS, REFERENCE_SOURCES
from .formatters import _format_peso, _format_time_12h
from .state import FilterState


def render_resource_table(
    section: str,
    resource: dict[str, Any],
    fields: list[dict[str, Any]],
    get_records: Callable[[], list[dict[str, Any]]],
    ref_maps: dict[str, dict[int, str]],
    open_form: Any,
    edit_handler: Any,
    delete_handler: Any,
    select_event_handler: Any,
    assignments_handler: Any,
) -> Callable[[], None]:
    filter_state = FilterState()

    @ui.refreshable
    def table_section() -> None:
        filtered = [
            row
            for row in get_records()
            if _matches_filters(
                row,
                filter_state.search,
                filter_state.status if section == "events" else None,
            )
        ]
        if not filtered:
            ui.label("No matching records.").classes("text-gray-500")
            return

        grid_columns = (
            "70px "
            + " ".join("minmax(150px, 1fr)" for _ in fields)
            + " 220px"
        )
        row_style = (
            "display: grid; "
            f"grid-template-columns: {grid_columns}; "
            "align-items: center;"
        )

        with ui.element("div").classes(
            "w-full overflow-x-auto rounded-xl border border-gray-200 bg-white shadow-sm"
        ):
            with ui.element("div").style("min-width: 920px"):
                with ui.element("div").style(
                    row_style + "background: #f5f5f5; color: #525252; font-weight: 600;"
                ):
                    ui.label("ID").classes("px-2 py-3")
                    for field in fields:
                        ui.label(field["label"]).classes("px-2 py-3")
                    ui.label("Actions").classes("px-2 py-3")

                for record in filtered:
                    with ui.element("div").style(
                        row_style + "border-top: 1px solid #e5e5e5; color: #171717;"
                    ):
                        record_id = ui.label(
                            str(record.get(resource["id_key"], ""))
                        ).classes("px-2 py-3")
                        if section == "events":
                            record_id.on("click", select_event_handler(record))

                        for field in fields:
                            value = record.get(field["key"])
                            kind = field["kind"]
                            if kind in REFERENCE_SOURCES and value is not None:
                                try:
                                    display = ref_maps.get(kind, {}).get(int(value), str(value))
                                except (ValueError, TypeError):
                                    display = str(value)
                            elif kind == "time":
                                display = _format_time_12h(value)
                            elif kind == "number" or field["key"] in MONEY_KEYS:
                                display = _format_peso(value)
                            else:
                                display = str(value if value is not None else "")
                            cell = ui.label(display).classes("px-2 py-3 break-words")
                            if section == "events":
                                cell.on("click", select_event_handler(record))

                        with ui.row().classes("items-center gap-2 px-2"):
                            if section == "events":
                                ui.button(
                                    icon="assignment",
                                    on_click=assignments_handler(record),
                                ).props("flat round dense").tooltip("Manage assignments")
                            ui.button(
                                icon="edit",
                                on_click=edit_handler(record),
                            ).props("flat round dense").tooltip("Edit")
                            ui.button(
                                icon="delete_outline",
                                on_click=delete_handler(record),
                            ).props("flat round dense").tooltip("Delete")

    with ui.row().classes("w-full items-center justify-between gap-3 my-3"):
        ui.button(
            f'Add {resource["label"].rstrip("s")}',
            on_click=open_form,
        ).props("color=primary")
        with ui.row().classes("items-center gap-2"):
            search = ui.input("Search").props("dense outlined clearable").classes("w-56")

            def on_search(event: Any) -> None:
                filter_state.search = event.value or ""
                table_section.refresh()

            search.on_value_change(on_search)
            if section == "events":
                status = ui.select(
                    ["All"] + EVENT_STATUSES,
                    value="All",
                    label="Status",
                ).props("dense outlined").classes("w-36")

                def on_status(event: Any) -> None:
                    filter_state.status = event.value or "All"
                    table_section.refresh()

                status.on_value_change(on_status)

    table_section()
    return table_section.refresh
