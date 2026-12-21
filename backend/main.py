import logging
import os
import sys
from pathlib import Path

import pymysql
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import database_connection, initialize_database
from app.assignments import EventAllocationUpdate, EventAssignments
from app.auth import authenticate_token, record_audit_log, router as auth_router
from app.models import (
    Event,
    EventInput,
    EventPatch,
    EventQuickInput,
    VenueResource,
    ClientResource,
    ServiceResource,
    StaffResource,
    VendorResource,
    EquipmentResource,
    PaymentResource,
    ExpenseResource,
)
from app.security import validate_security_settings

logger = logging.getLogger(__name__)
ENABLE_API_DOCS = os.getenv("ENABLE_API_DOCS", "").strip().lower() == "true"

app = FastAPI(
    title="Event Coordination Information System API",
    description="Manages venues, clients, events, and operational resources with MySQL.",
    docs_url="/docs" if ENABLE_API_DOCS else None,
    redoc_url="/redoc" if ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_API_DOCS else None,
)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    schema.setdefault("components", {}).setdefault("securitySchemes", {})[
        "BearerAuth"
    ] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }

    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            if (path, method.upper()) in {
                ("/health", "GET"),
                ("/auth/login", "POST"),
            }:
                operation["security"] = []
            else:
                operation["security"] = [{"BearerAuth": []}]

    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://127.0.0.1:8080,http://localhost:8080",
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def require_admin_and_audit(request: Request, call_next):
    public_paths = {"/health", "/auth/login"}
    if ENABLE_API_DOCS:
        public_paths.update({"/docs", "/redoc", "/openapi.json"})
    if request.method == "OPTIONS" or request.url.path in public_paths:
        return await call_next(request)

    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    admin = authenticate_token(token) if scheme.lower() == "bearer" and token else None
    if admin is None:
        return JSONResponse(
            status_code=401,
            content={"detail": "Admin authentication required"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    request.state.admin = admin
    response = await call_next(request)
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and response.status_code < 400:
        parts = [part for part in request.url.path.split("/") if part]
        resource = parts[0] if parts else "root"
        record_id = parts[1] if len(parts) > 1 and parts[1].isdigit() else None
        try:
            record_audit_log(
                admin_id=admin["admin_id"],
                action=request.method,
                resource=resource,
                record_id=record_id,
                ip_address=request.client.host if request.client else None,
            )
        except pymysql.MySQLError:
            logger.exception(
                "Audit log write failed after %s %s",
                request.method,
                request.url.path,
            )
    return response


app.include_router(auth_router)


@app.on_event("startup")
def on_startup():
    validate_security_settings()
    initialize_database()


@app.get("/health")
def health_check():
    try:
        conn = database_connection()
        conn.close()
        return {"status": "ok", "db": "connected"}
    except pymysql.MySQLError:
        logger.exception("Database health check failed")
        return JSONResponse(
            status_code=503,
            content={"status": "error", "db": "unavailable"},
        )


@app.get("/")
def home():
    return {"message": "Welcome! Visit /docs to try the API."}


def register_crud_resource(resource, prefix: str) -> None:
    def list_records():
        rows = resource.list(database_connection=database_connection)
        return {resource.response_key: rows}

    def create_record(payload):
        record = resource.create(
            data=payload,
            database_connection=database_connection,
        )
        return {resource.response_key.rstrip("s"): record}

    create_record.__annotations__["payload"] = resource.input_model

    def update_record(record_id: int, payload):
        record = resource.patch(
            record_id,
            payload,
            database_connection=database_connection,
        )
        return {resource.response_key.rstrip("s"): record}

    update_record.__annotations__["payload"] = resource.patch_model

    def delete_record(record_id: int):
        record = resource.delete(
            record_id,
            database_connection=database_connection,
        )
        return {"deleted": True, resource.response_key.rstrip("s"): record}

    app.get(prefix)(list_records)
    app.post(prefix, status_code=201)(create_record)
    app.patch(f"{prefix}/{{record_id}}")(update_record)
    app.delete(f"{prefix}/{{record_id}}")(delete_record)


for _crud_prefix, _crud_resource in (
    ("venues", VenueResource),
    ("clients", ClientResource),
    ("services", ServiceResource),
    ("staff", StaffResource),
    ("vendors", VendorResource),
    ("equipment", EquipmentResource),
    ("payments", PaymentResource),
    ("expenses", ExpenseResource),
):
    register_crud_resource(_crud_resource, f"/{_crud_prefix}")


@app.get("/events")
def get_events():
    return {"events": Event.list_events(database_connection=database_connection)}


@app.post("/events", status_code=201)
def create_event(event: EventInput):
    return {"event": Event.create_event(event, database_connection)}


@app.post("/events/quick", status_code=201)
def create_event_quick(event: EventQuickInput):
    return {
        "event": Event.create_event_from_names(
            event,
            database_connection=database_connection,
        )
    }


@app.get("/events/{event_id}/allocations")
def get_event_allocations(event_id: int):
    return {
        "allocations": EventAssignments.get(
            event_id,
            database_connection=database_connection,
        )
    }


@app.put("/events/{event_id}/allocations")
def update_event_allocations(event_id: int, update: EventAllocationUpdate):
    return {
        "allocations": EventAssignments.replace(
            event_id,
            update,
            database_connection=database_connection,
        )
    }


@app.patch("/events/{event_id}")
def update_event(event_id: int, event: EventPatch):
    return {
        "event": Event.update_event(
            event_id,
            event,
            database_connection=database_connection,
        )
    }


@app.delete("/events/{event_id}")
def delete_event(event_id: int):
    return {
        "deleted": True,
        "event": Event.delete_event(
            event_id,
            database_connection=database_connection,
        ),
    }
