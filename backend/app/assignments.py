from datetime import date, datetime, time, timedelta
from typing import Optional, Sequence

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .data_protection import protect_values, reveal_record
from .security import decrypt_sensitive_value


def sync_completed_event_payments(cursor, event_id: int | None = None) -> int:
    """Create a pending billed payment for completed events that do not have one."""
    params = ()
    event_filter = ""
    if event_id is not None:
        event_filter = " AND e.event_id = %s"
        params = (event_id,)

    cursor.execute(
        """
        SELECT e.event_id, v.base_rate
        FROM events e
        JOIN venues v ON v.venue_id = e.venue_id
        WHERE e.status = 'Completed'
        """ + event_filter + ";",
        params,
    )
    created = 0
    for event in cursor.fetchall():
        current_event_id = int(event["event_id"])
        cursor.execute(
            "SELECT payment_id FROM client_payments WHERE event_id = %s LIMIT 1;",
            (current_event_id,),
        )
        if cursor.fetchone() is not None:
            continue

        base_rate = decrypt_sensitive_value(
            event["base_rate"],
            "venues.base_rate",
        )
        protected = protect_values(
            "client_payments",
            {
                "event_id": current_event_id,
                "total_amount": float(base_rate or 0),
                "amount_paid": 0.0,
                "payment_status": "Pending",
                "payment_date": None,
            },
        )
        cursor.execute(
            """
            INSERT INTO client_payments
                (event_id, total_amount, amount_paid, payment_status, payment_date)
            VALUES (%s, %s, %s, %s, %s);
            """,
            (
                protected["event_id"],
                protected["total_amount"],
                protected["amount_paid"],
                protected["payment_status"],
                protected["payment_date"],
            ),
        )
        created += 1
    return created


class EquipmentAllocation(BaseModel):
    equipment_id: int = Field(gt=0)
    quantity_allocated: int = Field(gt=0)


class ServiceAllocation(BaseModel):
    service_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class StaffAllocation(BaseModel):
    staff_id: int = Field(gt=0)
    shift_role: str = Field(min_length=1, max_length=50)


class EventAllocationUpdate(BaseModel):
    equipment: Optional[list[EquipmentAllocation]] = None
    services: Optional[list[ServiceAllocation]] = None
    staff: Optional[list[StaffAllocation]] = None


def _provided_fields(update: EventAllocationUpdate) -> set[str]:
    if hasattr(update, "model_fields_set"):
        return update.model_fields_set
    return update.__fields_set__


def _event_interval(event: dict) -> tuple[datetime, datetime]:
    event_date = event["event_date"]
    start_time = event["start_time"]
    end_time = event["end_time"]
    if isinstance(event_date, str):
        event_date = date.fromisoformat(event_date)
    if isinstance(start_time, str):
        start_time = time.fromisoformat(start_time)
    elif isinstance(start_time, timedelta):
        start_time = (datetime.min + start_time).time()
    if isinstance(end_time, str):
        end_time = time.fromisoformat(end_time)
    elif isinstance(end_time, timedelta):
        end_time = (datetime.min + end_time).time()

    start = datetime.combine(event_date, start_time)
    end = datetime.combine(event_date, end_time)
    if end <= start:
        end += timedelta(days=1)
    return start, end


def _overlaps(
    first: tuple[datetime, datetime],
    second: tuple[datetime, datetime],
) -> bool:
    return first[0] < second[1] and second[0] < first[1]


def _ensure_unique_ids(rows: Sequence[BaseModel], id_key: str, label: str) -> None:
    ids = [getattr(row, id_key) for row in rows]
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=422, detail=f"Duplicate {label} IDs are not allowed")


def _query_ids(cursor, table: str, id_column: str, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    placeholders = ", ".join(["%s"] * len(ids))
    cursor.execute(
        f"SELECT {id_column} FROM {table} "
        f"WHERE {id_column} IN ({placeholders}) ORDER BY {id_column} FOR UPDATE;",
        ids,
    )
    return cursor.fetchall()


def _validate_equipment_availability(
    cursor,
    event_id: int,
    event: dict,
    requested_quantities: dict[int, int],
) -> None:
    equipment_ids = sorted(requested_quantities)
    if not equipment_ids:
        return

    placeholders = ", ".join(["%s"] * len(equipment_ids))
    cursor.execute(
        f"""
        SELECT equipment_id, total_stock, damaged_qty
        FROM equipment
        WHERE equipment_id IN ({placeholders})
        ORDER BY equipment_id
        FOR UPDATE;
        """,
        equipment_ids,
    )
    stock_rows = cursor.fetchall()
    stock_by_id = {row["equipment_id"]: row for row in stock_rows}
    if len(stock_by_id) != len(equipment_ids):
        raise HTTPException(
            status_code=404,
            detail="One or more equipment records were not found",
        )

    cursor.execute(
        f"""
        SELECT ee.equipment_id, ee.quantity_allocated,
               e.event_date, e.start_time, e.end_time
        FROM event_equipment ee
        JOIN events e ON e.event_id = ee.event_id
        WHERE ee.equipment_id IN ({placeholders})
          AND ee.event_id <> %s
          AND e.status = 'Scheduled'
        FOR UPDATE;
        """,
        equipment_ids + [event_id],
    )
    event_interval = _event_interval(event)
    for row in cursor.fetchall():
        row = reveal_record("events", row)
        if _overlaps(event_interval, _event_interval(row)):
            stock = stock_by_id[row["equipment_id"]]
            stock["reserved"] = stock.get("reserved", 0) + int(
                row["quantity_allocated"] or 0
            )

    for equipment_id, quantity in requested_quantities.items():
        stock = stock_by_id[equipment_id]
        available = (
            int(stock["total_stock"])
            - int(stock["damaged_qty"] or 0)
            - int(stock.get("reserved", 0))
        )
        if quantity > available:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Not enough available stock for equipment {equipment_id}: "
                    f"{available} available"
                ),
            )


def _validate_staff_availability(
    cursor,
    event_id: int,
    event: dict,
    staff_ids: list[int],
) -> None:
    staff_ids = sorted(staff_ids)
    if not staff_ids:
        return

    staff_rows = _query_ids(cursor, "staff", "staff_id", staff_ids)
    if len(staff_rows) != len(staff_ids):
        raise HTTPException(
            status_code=404,
            detail="One or more staff records were not found",
        )

    placeholders = ", ".join(["%s"] * len(staff_ids))
    cursor.execute(
        f"""
        SELECT es.staff_id, e.event_date, e.start_time, e.end_time
        FROM event_staff es
        JOIN events e ON e.event_id = es.event_id
        WHERE es.staff_id IN ({placeholders})
          AND es.event_id <> %s
          AND e.status = 'Scheduled'
        FOR UPDATE;
        """,
        staff_ids + [event_id],
    )
    event_interval = _event_interval(event)
    for row in cursor.fetchall():
        row = reveal_record("events", row)
        if _overlaps(event_interval, _event_interval(row)):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Staff member {row['staff_id']} is already assigned "
                    "to an overlapping scheduled event"
                ),
            )


class EventAssignments:
    @staticmethod
    def get(event_id: int, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT event_id FROM events WHERE event_id = %s;",
                    (event_id,),
                )
                if cursor.fetchone() is None:
                    raise HTTPException(status_code=404, detail="Event not found")

                cursor.execute(
                    """
                    SELECT ee.equipment_id, e.item_name, ee.quantity_allocated
                    FROM event_equipment ee
                    JOIN equipment e ON e.equipment_id = ee.equipment_id
                    WHERE ee.event_id = %s
                    ORDER BY e.item_name;
                    """,
                    (event_id,),
                )
                equipment = cursor.fetchall()

                cursor.execute(
                    """
                    SELECT es.service_id, s.service_name, es.quantity
                    FROM event_services es
                    JOIN services s ON s.service_id = es.service_id
                    WHERE es.event_id = %s
                    ORDER BY s.service_name;
                    """,
                    (event_id,),
                )
                services = cursor.fetchall()

                cursor.execute(
                    """
                    SELECT es.staff_id, s.name, es.shift_role
                    FROM event_staff es
                    JOIN staff s ON s.staff_id = es.staff_id
                    WHERE es.event_id = %s;
                    """,
                    (event_id,),
                )
                staff = list(cursor.fetchall())
                for row in staff:
                    row["name"] = decrypt_sensitive_value(row["name"], "staff.name")
                staff.sort(key=lambda row: row["name"].casefold())

            return {
                "event_id": event_id,
                "equipment": equipment,
                "services": services,
                "staff": staff,
            }
        finally:
            conn.close()

    @staticmethod
    def replace(
        event_id: int,
        update: EventAllocationUpdate,
        database_connection,
    ) -> dict:
        provided = _provided_fields(update)
        if not provided:
            raise HTTPException(
                status_code=400,
                detail="Provide at least one of equipment, services, or staff",
            )
        if any(getattr(update, field) is None for field in provided):
            raise HTTPException(
                status_code=422,
                detail="Use an empty list to remove all allocations in a category",
            )

        equipment = update.equipment or []
        services = update.services or []
        staff = update.staff or []
        _ensure_unique_ids(equipment, "equipment_id", "equipment")
        _ensure_unique_ids(services, "service_id", "service")
        _ensure_unique_ids(staff, "staff_id", "staff")

        for assignment in staff:
            assignment.shift_role = assignment.shift_role.strip()
            if not assignment.shift_role:
                raise HTTPException(
                    status_code=422,
                    detail="Staff shift_role cannot be blank",
                )

        conn = database_connection()
        try:
            conn.begin()
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT event_id, event_date, start_time, end_time, status
                    FROM events
                    WHERE event_id = %s
                    FOR UPDATE;
                    """,
                    (event_id,),
                )
                event = cursor.fetchone()
                if event is None:
                    raise HTTPException(status_code=404, detail="Event not found")
                event = reveal_record("events", event)
                if event.get("status") != "Scheduled":
                    raise HTTPException(
                        status_code=409,
                        detail="Only scheduled events can have their allocations changed",
                    )

                service_ids = sorted(row.service_id for row in services)
                staff_ids = sorted(row.staff_id for row in staff)

                if "equipment" in provided:
                    _validate_equipment_availability(
                        cursor,
                        event_id,
                        event,
                        {
                            row.equipment_id: row.quantity_allocated
                            for row in equipment
                        },
                    )

                if "services" in provided and len(
                    _query_ids(cursor, "services", "service_id", service_ids)
                ) != len(service_ids):
                    raise HTTPException(
                        status_code=404,
                        detail="One or more service records were not found",
                    )

                if "staff" in provided:
                    _validate_staff_availability(cursor, event_id, event, staff_ids)

                if "equipment" in provided:
                    cursor.execute(
                        "DELETE FROM event_equipment WHERE event_id = %s;",
                        (event_id,),
                    )
                    if equipment:
                        cursor.executemany(
                            """
                            INSERT INTO event_equipment
                                (event_id, equipment_id, quantity_allocated)
                            VALUES (%s, %s, %s);
                            """,
                            [
                                (event_id, row.equipment_id, row.quantity_allocated)
                                for row in equipment
                            ],
                        )

                if "services" in provided:
                    cursor.execute(
                        "DELETE FROM event_services WHERE event_id = %s;",
                        (event_id,),
                    )
                    if services:
                        cursor.executemany(
                            """
                            INSERT INTO event_services (event_id, service_id, quantity)
                            VALUES (%s, %s, %s);
                            """,
                            [(event_id, row.service_id, row.quantity) for row in services],
                        )

                if "staff" in provided:
                    cursor.execute(
                        "DELETE FROM event_staff WHERE event_id = %s;",
                        (event_id,),
                    )
                    if staff:
                        cursor.executemany(
                            """
                            INSERT INTO event_staff (event_id, staff_id, shift_role)
                            VALUES (%s, %s, %s);
                            """,
                            [
                                (event_id, row.staff_id, row.shift_role)
                                for row in staff
                            ],
                        )

            conn.commit()
            return {"event_id": event_id, "updated": sorted(provided)}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def update_event(event_id: int, updates: dict, database_connection) -> dict:
        if not updates:
            raise HTTPException(status_code=400, detail="No fields provided for update")

        allowed_columns = {
            "title",
            "venue_id",
            "client_id",
            "event_date",
            "start_time",
            "end_time",
            "status",
            "description",
        }
        if not set(updates).issubset(allowed_columns):
            raise ValueError("Unexpected event update field")

        conn = database_connection()
        try:
            conn.begin()
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT event_id, event_date, start_time, end_time, status
                    FROM events
                    WHERE event_id = %s
                    FOR UPDATE;
                    """,
                    (event_id,),
                )
                event = cursor.fetchone()
                if event is None:
                    raise HTTPException(status_code=404, detail="Event not found")
                event = reveal_record("events", event)

                updated_event = {**event, **updates}
                schedule_fields = {"event_date", "start_time", "end_time", "status"}
                if (
                    set(updates).intersection(schedule_fields)
                    and updated_event.get("status") == "Scheduled"
                ):
                    cursor.execute(
                        """
                        SELECT equipment_id, SUM(quantity_allocated) AS quantity_allocated
                        FROM event_equipment
                        WHERE event_id = %s
                        GROUP BY equipment_id;
                        """,
                        (event_id,),
                    )
                    equipment_quantities = {
                        row["equipment_id"]: int(row["quantity_allocated"] or 0)
                        for row in cursor.fetchall()
                    }
                    _validate_equipment_availability(
                        cursor,
                        event_id,
                        updated_event,
                        equipment_quantities,
                    )

                    cursor.execute(
                        "SELECT staff_id FROM event_staff WHERE event_id = %s;",
                        (event_id,),
                    )
                    staff_ids = [row["staff_id"] for row in cursor.fetchall()]
                    _validate_staff_availability(
                        cursor,
                        event_id,
                        updated_event,
                        staff_ids,
                    )

                protected_updates = protect_values("events", updates)
                set_clause = ", ".join(
                    f"{column} = %s" for column in protected_updates
                )
                cursor.execute(
                    f"UPDATE events SET {set_clause} WHERE event_id = %s;",
                    list(protected_updates.values()) + [event_id],
                )
                sync_completed_event_payments(cursor, event_id)

            conn.commit()
            return {"event_id": event_id, **updates}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
