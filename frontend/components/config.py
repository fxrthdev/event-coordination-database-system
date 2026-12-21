from pathlib import Path
import os
import sys
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / 'backend'
load_dotenv(PROJECT_ROOT / ".env")

for folder in (str(BACKEND_DIR), str(PROJECT_ROOT)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

EVENT_STATUSES = ["Scheduled", "Completed", "Cancelled"]
PAYMENT_STATUSES = ["Pending", "Partially Paid", "Paid", "Overdue"]
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
MONEY_KEYS = {"base_rate", "unit_price", "total_amount", "amount_paid", "amount"}

REFERENCE_SOURCES: dict[str, tuple[str, str, str, str]] = {
    "event": ("/events", "events", "event_id", "title"),
    "vendor": ("/vendors", "vendors", "vendor_id", "company_name"),
    "client": ("/clients", "clients", "client_id", "name"),
    "venue": ("/venues", "venues", "venue_id", "name"),
}

REFERENCE_OPTIONS_CACHE: dict[str, dict[int, str]] = {}

CRUD_RESOURCES: dict[str, dict[str, Any]] = {
    "events": {
        "label": "Events",
        "endpoint": "/events",
        "response_key": "events",
        "id_key": "event_id",
        "fields": [
            {"key": "title", "label": "Title", "kind": "text"},
            {"key": "client_id", "label": "Client", "kind": "client"},
            {"key": "venue_id", "label": "Venue", "kind": "venue"},
            {"key": "event_date", "label": "Date", "kind": "date"},
            {"key": "start_time", "label": "Start time", "kind": "time"},
            {"key": "end_time", "label": "End time", "kind": "time"},
            {"key": "status", "label": "Status", "kind": "status", "default": "Scheduled"},
            {"key": "description", "label": "Description", "kind": "textarea", "optional": True},
        ],
    },
    "venues": {
        "label": "Venues",
        "endpoint": "/venues",
        "response_key": "venues",
        "id_key": "venue_id",
        "fields": [
            {"key": "name", "label": "Name", "kind": "text"},
            {"key": "capacity", "label": "Capacity", "kind": "integer"},
            {"key": "location", "label": "Location", "kind": "text"},
            {"key": "base_rate", "label": "Base rate", "kind": "number"},
        ],
    },
    "clients": {
        "label": "Clients",
        "endpoint": "/clients",
        "response_key": "clients",
        "id_key": "client_id",
        "fields": [
            {"key": "name", "label": "Name", "kind": "text"},
            {"key": "email", "label": "Email", "kind": "text"},
            {"key": "phone", "label": "Phone", "kind": "text"},
        ],
    },
    "services": {
        "label": "Services",
        "endpoint": "/services",
        "response_key": "services",
        "id_key": "service_id",
        "fields": [
            {"key": "service_name", "label": "Service name", "kind": "text"},
            {"key": "unit_price", "label": "Unit price", "kind": "number"},
        ],
    },
    "staff": {
        "label": "Staff",
        "endpoint": "/staff",
        "response_key": "staff",
        "id_key": "staff_id",
        "fields": [
            {"key": "name", "label": "Name", "kind": "text"},
            {"key": "role", "label": "Role", "kind": "text"},
            {"key": "phone", "label": "Phone", "kind": "text"},
        ],
    },
    "vendors": {
        "label": "Vendors",
        "endpoint": "/vendors",
        "response_key": "vendors",
        "id_key": "vendor_id",
        "fields": [
            {"key": "company_name", "label": "Company", "kind": "text"},
            {"key": "service_type", "label": "Service type", "kind": "text"},
            {"key": "contact_person", "label": "Contact person", "kind": "text"},
            {"key": "phone", "label": "Phone", "kind": "text"},
        ],
    },
    "equipment": {
        "label": "Equipment",
        "endpoint": "/equipment",
        "response_key": "equipment",
        "id_key": "equipment_id",
        "fields": [
            {"key": "item_name", "label": "Item name", "kind": "text"},
            {"key": "total_stock", "label": "Total stock", "kind": "integer"},
            {"key": "condition_status", "label": "Condition", "kind": "text", "default": "Good"},
        ],
    },
    "payments": {
        "label": "Payments",
        "endpoint": "/payments",
        "response_key": "client_payments",
        "id_key": "payment_id",
        "fields": [
            {"key": "event_id", "label": "Event", "kind": "event"},
            {"key": "total_amount", "label": "Total amount", "kind": "number"},
            {"key": "amount_paid", "label": "Amount paid", "kind": "number", "default": 0},
            {
                "key": "payment_status",
                "label": "Payment status",
                "kind": "status",
                "options": PAYMENT_STATUSES,
                "default": "Pending",
            },
            {"key": "payment_date", "label": "Payment date", "kind": "date", "optional": True},
        ],
    },
    "expenses": {
        "label": "Expenses",
        "endpoint": "/expenses",
        "response_key": "expenses",
        "id_key": "expense_id",
        "fields": [
            {"key": "event_id", "label": "Event", "kind": "event", "optional": True},
            {"key": "vendor_id", "label": "Vendor", "kind": "vendor", "optional": True},
            {"key": "expense_category", "label": "Category", "kind": "text"},
            {"key": "amount", "label": "Amount", "kind": "number"},
            {"key": "payment_date", "label": "Payment date", "kind": "date", "optional": True},
            {"key": "description", "label": "Description", "kind": "textarea", "optional": True},
        ],
    },
}

