import asyncio
from typing import Any

import httpx
from nicegui import app, ui

from .config import API_URL, REFERENCE_OPTIONS_CACHE, REFERENCE_SOURCES


def authorization_headers() -> dict[str, str]:
    try:
        token = app.storage.user.get("access_token")
    except RuntimeError:
        token = None
    return {"Authorization": f"Bearer {token}"} if token else {}


def expire_session() -> None:
    try:
        storage = app.storage.user
    except RuntimeError:
        return
    if storage.pop("access_token", None):
        ui.notify("Your admin session expired. Please sign in again.", type="warning")
        ui.navigate.reload()


def api_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    authenticated: bool = True,
) -> Any:
    try:
        headers = authorization_headers() if authenticated else {}
        response = httpx.request(
            method,
            f"{API_URL}{path}",
            json=payload,
            headers=headers,
            timeout=3.0,
        )
        response.raise_for_status()
        if response.content:
            return response.json()
        return {}
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 401 and authenticated:
            expire_session()
            return None
        try:
            body = exc.response.json()
            detail = body.get("detail", str(exc)) if isinstance(body, dict) else str(body)
        except ValueError:
            detail = str(exc)
        ui.notify(f"API error: {detail}", type="negative")
    except httpx.HTTPError as exc:
        ui.notify(f"Could not connect to API: {exc}", type="negative")
    return None


def fetch_events() -> list[dict[str, Any]]:
    response = api_request("GET", "/events")
    return response.get("events", []) if isinstance(response, dict) else []


def fetch_finance_totals() -> dict[str, float]:
    totals = {"billed": 0.0, "paid": 0.0, "expenses": 0.0}
    payments_res = api_request("GET", "/payments")
    if isinstance(payments_res, dict):
        for row in payments_res.get("client_payments", []):
            totals["billed"] += float(row.get("total_amount") or 0)
            totals["paid"] += float(row.get("amount_paid") or 0)

    expenses_res = api_request("GET", "/expenses")
    if isinstance(expenses_res, dict):
        for row in expenses_res.get("expenses", []):
            totals["expenses"] += float(row.get("amount") or 0)

    return totals


def fetch_dashboard_snapshot() -> dict[str, Any]:
    return {
        "events": fetch_events(),
        "finance": fetch_finance_totals(),
    }


async def fetch_dashboard_snapshot_async() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=3.0) as client:
        event_response, payments_response, expenses_response = await asyncio.gather(
            client.get(f"{API_URL}/events", headers=authorization_headers()),
            client.get(f"{API_URL}/payments", headers=authorization_headers()),
            client.get(f"{API_URL}/expenses", headers=authorization_headers()),
        )

    if any(
        response.status_code == 401
        for response in (event_response, payments_response, expenses_response)
    ):
        expire_session()
        return {}

    snapshot: dict[str, Any] = {"events": [], "finance": {
        "billed": 0.0,
        "paid": 0.0,
        "expenses": 0.0,
    }}
    if event_response.status_code < 400:
        snapshot["events"] = event_response.json().get("events", [])

    if payments_response.status_code < 400:
        for row in payments_response.json().get("client_payments", []):
            snapshot["finance"]["billed"] += float(row.get("total_amount") or 0)
            snapshot["finance"]["paid"] += float(row.get("amount_paid") or 0)

    if expenses_response.status_code < 400:
        for row in expenses_response.json().get("expenses", []):
            snapshot["finance"]["expenses"] += float(row.get("amount") or 0)
    return snapshot


async def load_reference_options(
    kinds: list[str],
    force_refresh: bool = False,
) -> dict[str, dict[int, str]]:
    if force_refresh:
        for kind in kinds:
            REFERENCE_OPTIONS_CACHE.pop(kind, None)

    missing = [kind for kind in kinds if kind not in REFERENCE_OPTIONS_CACHE]
    if missing:
        async with httpx.AsyncClient(timeout=3.0) as client:
            responses = await asyncio.gather(
                *(
                    client.get(
                        f"{API_URL}{REFERENCE_SOURCES[kind][0]}",
                        headers=authorization_headers(),
                    )
                    for kind in missing
                )
            )

        for kind, response in zip(missing, responses):
            response.raise_for_status()
            _, response_key, id_key, label_key = REFERENCE_SOURCES[kind]
            rows = response.json().get(response_key, [])
            REFERENCE_OPTIONS_CACHE[kind] = {
                int(row[id_key]): str(row[label_key])
                for row in rows
                if row.get(id_key) is not None
            }

    return {kind: REFERENCE_OPTIONS_CACHE.get(kind, {}) for kind in kinds}


def _extract_created_id(result: Any, id_key: str) -> int | None:
    if not isinstance(result, dict):
        return None
    for candidate_key in (id_key, "id", "created_id", "insert_id"):
        val = result.get(candidate_key)
        if val is not None:
            try:
                return int(val)
            except (ValueError, TypeError):
                pass
    for nested_key in ("client", "venue", "data", "record"):
        nested = result.get(nested_key)
        if isinstance(nested, dict):
            found = _extract_created_id(nested, id_key)
            if found is not None:
                return found
    return None


def _invalidate_caches(section: str, records_cache: dict[str, list[dict[str, Any]]]) -> None:
    records_cache.pop(section, None)
    if section in ("events", "venues", "clients", "vendors"):
        REFERENCE_OPTIONS_CACHE.clear()


def _matches_filters(
    row: dict[str, Any],
    search_text: str,
    status_filter: str | None,
) -> bool:
    if status_filter and status_filter != "All":
        if str(row.get("status") or "").lower() != status_filter.lower():
            return False

    query = search_text.strip().lower()
    if not query:
        return True

    return any(query in str(val or "").lower() for val in row.values())
