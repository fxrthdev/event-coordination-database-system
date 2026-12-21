from datetime import date, time
from typing import Optional
from pydantic import BaseModel
from fastapi import HTTPException

from .assignments import EventAssignments, sync_completed_event_payments
from .data_protection import protect_values, reveal_record
from .security import decrypt_sensitive_value, sensitive_lookup
from .crud import CrudResource
from .payment_status import PaymentStatus


def _get_updates(model_obj: BaseModel) -> dict:
    if hasattr(model_obj, "model_dump"):
        return model_obj.model_dump(exclude_unset=True)
    return model_obj.dict(exclude_unset=True)


def _extract_id(row, key: str) -> int:
    if isinstance(row, dict):
        return row[key]
    return row[0]


def _execute_patch(
    database_connection,
    table: str,
    pk_col: str,
    record_id: int,
    updates: dict,
):
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided for update")

    protected_updates = protect_values(table, updates)
    set_clause = ", ".join(f"{col} = %s" for col in protected_updates.keys())
    values = list(protected_updates.values()) + [record_id]

    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"UPDATE {table} SET {set_clause} WHERE {pk_col} = %s;", values)
            conn.commit()
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail=f"{table} record not found")
        return {pk_col: record_id, **updates}
    finally:
        conn.close()


def _execute_delete(
    database_connection,
    table: str,
    pk_col: str,
    record_id: int,
):
    conn = database_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"DELETE FROM {table} WHERE {pk_col} = %s;", (record_id,))
            conn.commit()
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail=f"{table} record not found")
        return {pk_col: record_id}
    finally:
        conn.close()


# VENUES

class VenueInput(BaseModel):
    name: str
    capacity: int
    location: str
    base_rate: float


class VenuePatch(BaseModel):
    name: Optional[str] = None
    capacity: Optional[int] = None
    location: Optional[str] = None
    base_rate: Optional[float] = None


class Venue(VenueInput):
    @staticmethod
    def list_venues(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM venues;")
                return [reveal_record("venues", row) for row in cursor.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_venue(venue_input: VenueInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO venues (name, capacity, location, base_rate)
                    VALUES (%s, %s, %s, %s);
                """
                protected_venue = protect_values("venues", _get_updates(venue_input))
                cursor.execute(sql, (
                    venue_input.name,
                    venue_input.capacity,
                    protected_venue["location"],
                    protected_venue["base_rate"],
                ))
                conn.commit()
                return {"venue_id": cursor.lastrowid, "base_rate": venue_input.base_rate, **_get_updates(venue_input)}
        finally:
            conn.close()

    @staticmethod
    def update_venue(venue_id: int, venue_patch: VenuePatch, database_connection):
        return _execute_patch(
            database_connection, "venues", "venue_id", venue_id, _get_updates(venue_patch)
        )

    @staticmethod
    def delete_venue(venue_id: int, database_connection):
        return _execute_delete(database_connection, "venues", "venue_id", venue_id)


# CLIENTS

class ClientInput(BaseModel):
    name: str
    email: str
    phone: str


class ClientPatch(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class Client(ClientInput):
    @staticmethod
    def list_clients(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM clients;")
                return [reveal_record("clients", row) for row in cursor.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_client(client_input: ClientInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO clients
                        (name, email, phone, name_lookup, email_lookup)
                    VALUES (%s, %s, %s, %s, %s);
                """
                protected_client = protect_values("clients", _get_updates(client_input))
                cursor.execute(sql, (
                    protected_client["name"],
                    protected_client["email"],
                    protected_client["phone"],
                    protected_client["name_lookup"],
                    protected_client["email_lookup"],
                ))
                conn.commit()
                return {"client_id": cursor.lastrowid, **_get_updates(client_input)}
        finally:
            conn.close()

    @staticmethod
    def update_client(client_id: int, client_patch: ClientPatch, database_connection):
        return _execute_patch(
            database_connection, "clients", "client_id", client_id, _get_updates(client_patch)
        )

    @staticmethod
    def delete_client(client_id: int, database_connection):
        return _execute_delete(database_connection, "clients", "client_id", client_id)


# EVENTS

class EventInput(BaseModel):
    title: str
    venue_id: int
    client_id: int
    event_date: date
    start_time: time
    end_time: time
    status: str = "Scheduled"
    description: Optional[str] = None


class EventQuickInput(BaseModel):
    title: str
    client_name: str
    venue_name: str
    location: str = ""
    event_date: date
    start_time: time
    end_time: time
    status: str = "Scheduled"
    description: Optional[str] = None
    base_rate: float = 0.0
    update_existing_rate: bool = False


class EventPatch(BaseModel):
    title: Optional[str] = None
    venue_id: Optional[int] = None
    client_id: Optional[int] = None
    event_date: Optional[date] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    status: Optional[str] = None
    description: Optional[str] = None


class Event(EventInput):
    @staticmethod
    def list_events(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sync_completed_event_payments(cursor)
                cursor.execute(
                    """
                    SELECT
                        e.client_id,
                        e.venue_id,
                        e.event_id,
                        e.title,
                        e.description,
                        c.name AS client,
                        v.name AS venue,
                        v.location,
                        v.base_rate,
                        e.event_date,
                        e.start_time,
                        e.end_time,
                        e.status
                    FROM events e
                    JOIN clients c ON c.client_id = e.client_id
                    JOIN venues v ON v.venue_id = e.venue_id
                    ORDER BY e.event_id DESC
                    """
                )
                rows = cursor.fetchall()
                for row in rows:
                    row.update(reveal_record("events", row))
                    row["client"] = decrypt_sensitive_value(row["client"], "clients.name")
                    row["venue"] = decrypt_sensitive_value(row["venue"], "venues.name")
                    row["location"] = decrypt_sensitive_value(
                        row["location"], "venues.location"
                    )
                    row["base_rate"] = decrypt_sensitive_value(
                        row["base_rate"], "venues.base_rate"
                    )
                return rows
        finally:
            conn.close()

    @staticmethod
    def create_event(event_input: EventInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO events (title, venue_id, client_id, event_date, start_time, end_time, status, description)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                """
                protected_event = protect_values("events", _get_updates(event_input))
                cursor.execute(sql, (
                    protected_event["title"],
                    event_input.venue_id,
                    event_input.client_id,
                    protected_event["event_date"],
                    protected_event["start_time"],
                    protected_event["end_time"],
                    event_input.status,
                    protected_event["description"],
                ))
                if event_input.status == "Completed":
                    sync_completed_event_payments(cursor, cursor.lastrowid)
                conn.commit()
                return {"event_id": cursor.lastrowid, **_get_updates(event_input)}
        finally:
            conn.close()

    @staticmethod
    def create_event_from_names(event_data: EventQuickInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                client_name = event_data.client_name.strip()
                venue_name = event_data.venue_name.strip()
                location = (event_data.location or "").strip() or venue_name

                client_lookup = sensitive_lookup("clients", "name", client_name)
                cursor.execute(
                    "SELECT client_id, name FROM clients "
                    "WHERE name_lookup = %s LIMIT 1;",
                    (client_lookup,),
                )
                client_row = cursor.fetchone()
                if client_row:
                    client_id = _extract_id(client_row, "client_id")
                else:
                    protected_client = protect_values(
                        "clients",
                        {"name": client_name, "email": "", "phone": ""},
                    )
                    cursor.execute(
                        "INSERT INTO clients "
                        "(name, email, phone, name_lookup, email_lookup) "
                        "VALUES (%s, %s, %s, %s, %s);",
                        (
                            protected_client["name"],
                            protected_client["email"],
                            protected_client["phone"],
                            protected_client["name_lookup"],
                            protected_client["email_lookup"],
                        ),
                    )
                    client_id = cursor.lastrowid

                venue_lookup = venue_name.strip()
                cursor.execute(
                    "SELECT venue_id, name, location, base_rate FROM venues "
                    "WHERE name = %s LIMIT 1;",
                    (venue_lookup,),
                )
                venue_row = cursor.fetchone()

                if venue_row:
                    venue_id = _extract_id(venue_row, "venue_id")

                    if event_data.update_existing_rate:
                        base_rate = event_data.base_rate
                        protected_venue = protect_values(
                            "venues",
                            {"location": location, "base_rate": base_rate},
                        )
                        cursor.execute(
                            "UPDATE venues SET location = %s, base_rate = %s "
                            "WHERE venue_id = %s;",
                            (
                                protected_venue["location"],
                                protected_venue["base_rate"],
                                venue_id,
                            ),
                        )
                    else:
                        base_rate = float(
                            decrypt_sensitive_value(
                                _extract_id(venue_row, "base_rate"),
                                "venues.base_rate",
                            )
                        )
                        if location:
                            cursor.execute(
                                "UPDATE venues SET location = %s WHERE venue_id = %s;",
                                (
                                    protect_values("venues", {"location": location})[
                                        "location"
                                    ],
                                    venue_id,
                                ),
                            )
                else:
                    base_rate = event_data.base_rate
                    protected_venue = protect_values(
                        "venues",
                        {
                            "location": location,
                            "base_rate": base_rate,
                        },
                    )
                    cursor.execute(
                        "INSERT INTO venues "
                        "(name, capacity, location, base_rate) "
                        "VALUES (%s, %s, %s, %s);",
                        (
                            venue_name,
                            0,
                            protected_venue["location"],
                            protected_venue["base_rate"],
                        ),
                    )
                    venue_id = cursor.lastrowid

                sql = """
                    INSERT INTO events (title, venue_id, client_id, event_date, start_time, end_time, status, description)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                """
                protected_event = protect_values("events", _get_updates(event_data))
                cursor.execute(sql, (
                    protected_event["title"],
                    venue_id,
                    client_id,
                    protected_event["event_date"],
                    protected_event["start_time"],
                    protected_event["end_time"],
                    event_data.status,
                    protected_event["description"],
                ))
                event_id = cursor.lastrowid
                if event_data.status == "Completed":
                    sync_completed_event_payments(cursor, event_id)
                conn.commit()

                return {
                    "event_id": event_id,
                    "title": event_data.title,
                    "venue_id": venue_id,
                    "client_id": client_id,
                    "client_name": client_name,
                    "venue_name": venue_name,
                    "location": location,
                    "event_date": str(event_data.event_date),
                    "start_time": str(event_data.start_time),
                    "end_time": str(event_data.end_time),
                    "status": event_data.status,
                    "description": event_data.description,
                }
        finally:
            conn.close()

    @staticmethod
    def update_event(event_id: int, event_patch: EventPatch, database_connection):
        return EventAssignments.update_event(
            event_id=event_id,
            updates=_get_updates(event_patch),
            database_connection=database_connection,
        )

    @staticmethod
    def delete_event(event_id: int, database_connection):
        return _execute_delete(database_connection, "events", "event_id", event_id)


# SERVICES

class ServiceInput(BaseModel):
    service_name: str
    unit_price: float


class ServicePatch(BaseModel):
    service_name: Optional[str] = None
    unit_price: Optional[float] = None


class Service(ServiceInput):
    @staticmethod
    def list_services(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM services;")
                return [reveal_record("services", row) for row in cursor.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_service(service_input: ServiceInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO services (service_name, unit_price)
                    VALUES (%s, %s);
                """
                cursor.execute(sql, (
                    service_input.service_name,
                    protect_values("services", {"unit_price": service_input.unit_price})[
                        "unit_price"
                    ],
                ))
                conn.commit()
                return {"service_id": cursor.lastrowid, **_get_updates(service_input)}
        finally:
            conn.close()

    @staticmethod
    def update_service(service_id: int, service_patch: ServicePatch, database_connection):
        return _execute_patch(
            database_connection, "services", "service_id", service_id, _get_updates(service_patch)
        )

    @staticmethod
    def delete_service(service_id: int, database_connection):
        return _execute_delete(database_connection, "services", "service_id", service_id)


# STAFF

class StaffInput(BaseModel):
    name: str
    role: str
    phone: str


class StaffPatch(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    phone: Optional[str] = None


class Staff(StaffInput):
    @staticmethod
    def list_staff(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM staff;")
                return [reveal_record("staff", row) for row in cursor.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_staff(staff_input: StaffInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO staff (name, role, phone)
                    VALUES (%s, %s, %s);
                """
                cursor.execute(sql, (
                    protect_values("staff", _get_updates(staff_input))["name"],
                    staff_input.role,
                    protect_values("staff", _get_updates(staff_input))["phone"],
                ))
                conn.commit()
                return {"staff_id": cursor.lastrowid, **_get_updates(staff_input)}
        finally:
            conn.close()

    @staticmethod
    def update_staff(staff_id: int, staff_patch: StaffPatch, database_connection):
        return _execute_patch(
            database_connection, "staff", "staff_id", staff_id, _get_updates(staff_patch)
        )

    @staticmethod
    def delete_staff(staff_id: int, database_connection):
        return _execute_delete(database_connection, "staff", "staff_id", staff_id)


# VENDORS

class VendorInput(BaseModel):
    company_name: str
    service_type: str
    contact_person: str
    phone: str


class VendorPatch(BaseModel):
    company_name: Optional[str] = None
    service_type: Optional[str] = None
    contact_person: Optional[str] = None
    phone: Optional[str] = None


class Vendor(VendorInput):
    @staticmethod
    def list_vendors(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM vendors;")
                return [reveal_record("vendors", row) for row in cursor.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_vendor(vendor_input: VendorInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO vendors (company_name, service_type, contact_person, phone)
                    VALUES (%s, %s, %s, %s);
                """
                cursor.execute(sql, (
                    vendor_input.company_name,
                    vendor_input.service_type,
                    protect_values("vendors", _get_updates(vendor_input))["contact_person"],
                    protect_values("vendors", _get_updates(vendor_input))["phone"],
                ))
                conn.commit()
                return {"vendor_id": cursor.lastrowid, **_get_updates(vendor_input)}
        finally:
            conn.close()

    @staticmethod
    def update_vendor(vendor_id: int, vendor_patch: VendorPatch, database_connection):
        return _execute_patch(
            database_connection, "vendors", "vendor_id", vendor_id, _get_updates(vendor_patch)
        )

    @staticmethod
    def delete_vendor(vendor_id: int, database_connection):
        return _execute_delete(database_connection, "vendors", "vendor_id", vendor_id)


# EQUIPMENT

class EquipmentInput(BaseModel):
    item_name: str
    total_stock: int
    condition_status: str = "Good"


class EquipmentPatch(BaseModel):
    item_name: Optional[str] = None
    total_stock: Optional[int] = None
    condition_status: Optional[str] = None


class Equipment(EquipmentInput):
    @staticmethod
    def list_equipment(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM equipment;")
                return cursor.fetchall()
        finally:
            conn.close()

    @staticmethod
    def create_equipment(equipment_input: EquipmentInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO equipment (item_name, total_stock, condition_status)
                    VALUES (%s, %s, %s);
                """
                cursor.execute(sql, (
                    equipment_input.item_name,
                    equipment_input.total_stock,
                    equipment_input.condition_status,
                ))
                conn.commit()
                return {"equipment_id": cursor.lastrowid, **_get_updates(equipment_input)}
        finally:
            conn.close()

    @staticmethod
    def update_equipment(equipment_id: int, equipment_patch: EquipmentPatch, database_connection):
        return _execute_patch(
            database_connection,
            "equipment",
            "equipment_id",
            equipment_id,
            _get_updates(equipment_patch),
        )

    @staticmethod
    def delete_equipment(equipment_id: int, database_connection):
        return _execute_delete(database_connection, "equipment", "equipment_id", equipment_id)


# PAYMENTS

class PaymentInput(BaseModel):
    event_id: int
    total_amount: float
    amount_paid: float = 0.00
    payment_status: PaymentStatus = "Pending"
    payment_date: Optional[date] = None


class PaymentPatch(BaseModel):
    event_id: Optional[int] = None
    total_amount: Optional[float] = None
    amount_paid: Optional[float] = None
    payment_status: Optional[PaymentStatus] = None
    payment_date: Optional[date] = None


class Payment(PaymentInput):
    @staticmethod
    def list_payments(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM client_payments;")
                return [
                    reveal_record("client_payments", row) for row in cursor.fetchall()
                ]
        finally:
            conn.close()

    @staticmethod
    def create_payment(payment_input: PaymentInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO client_payments (event_id, total_amount, amount_paid, payment_status, payment_date)
                    VALUES (%s, %s, %s, %s, %s);
                """
                protected = protect_values(
                    "client_payments",
                    _get_updates(payment_input),
                )
                cursor.execute(sql, (
                    payment_input.event_id,
                    protected["total_amount"],
                    protected["amount_paid"],
                    protected["payment_status"],
                    protected["payment_date"],
                ))
                conn.commit()
                return {"payment_id": cursor.lastrowid, **_get_updates(payment_input)}
        finally:
            conn.close()

    @staticmethod
    def update_payment(payment_id: int, payment_patch: PaymentPatch, database_connection):
        return _execute_patch(
            database_connection,
            "client_payments",
            "payment_id",
            payment_id,
            _get_updates(payment_patch),
        )

    @staticmethod
    def delete_payment(payment_id: int, database_connection):
        return _execute_delete(database_connection, "client_payments", "payment_id", payment_id)


# EXPENSES

class ExpenseInput(BaseModel):
    event_id: Optional[int] = None
    vendor_id: Optional[int] = None
    expense_category: str
    amount: float
    payment_date: Optional[date] = None
    description: Optional[str] = None


class ExpensePatch(BaseModel):
    event_id: Optional[int] = None
    vendor_id: Optional[int] = None
    expense_category: Optional[str] = None
    amount: Optional[float] = None
    payment_date: Optional[date] = None
    description: Optional[str] = None


class Expense(ExpenseInput):
    @staticmethod
    def list_expenses(database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM expenses;")
                return [reveal_record("expenses", row) for row in cursor.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_expense(expense_input: ExpenseInput, database_connection):
        conn = database_connection()
        try:
            with conn.cursor() as cursor:
                sql = """
                    INSERT INTO expenses (event_id, vendor_id, expense_category, amount, payment_date, description)
                    VALUES (%s, %s, %s, %s, %s, %s);
                """
                cursor.execute(sql, (
                    expense_input.event_id,
                    expense_input.vendor_id,
                    *protect_values("expenses", _get_updates(expense_input)).values(),
                ))
                conn.commit()
                return {"expense_id": cursor.lastrowid, **_get_updates(expense_input)}
        finally:
            conn.close()

    @staticmethod
    def update_expense(expense_id: int, expense_patch: ExpensePatch, database_connection):
        return _execute_patch(
            database_connection, "expenses", "expense_id", expense_id, _get_updates(expense_patch)
        )

    @staticmethod
    def delete_expense(expense_id: int, database_connection):
        return _execute_delete(database_connection, "expenses", "expense_id", expense_id)


VenueResource = CrudResource(
    "venues", "venue_id", "venues", VenueInput, VenuePatch
)
ClientResource = CrudResource(
    "clients", "client_id", "clients", ClientInput, ClientPatch
)
ServiceResource = CrudResource(
    "services", "service_id", "services", ServiceInput, ServicePatch
)
StaffResource = CrudResource(
    "staff", "staff_id", "staff", StaffInput, StaffPatch
)
VendorResource = CrudResource(
    "vendors", "vendor_id", "vendors", VendorInput, VendorPatch
)
EquipmentResource = CrudResource(
    "equipment", "equipment_id", "equipment", EquipmentInput, EquipmentPatch
)
PaymentResource = CrudResource(
    "client_payments",
    "payment_id",
    "client_payments",
    PaymentInput,
    PaymentPatch,
)
ExpenseResource = CrudResource(
    "expenses", "expense_id", "expenses", ExpenseInput, ExpensePatch
)