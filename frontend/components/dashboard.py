from typing import Any

import httpx

from .api_client import fetch_dashboard_snapshot_async
from .state import DashboardState

async def _refresh_dashboard_async(state: DashboardState | dict[str, Any], refresh_fn: Any) -> None:
    try:
        snapshot = await fetch_dashboard_snapshot_async()
        if not snapshot:
            return
        if isinstance(state, DashboardState):
            state.events = snapshot["events"]
            state.finance = snapshot["finance"]
            is_dashboard = state.section == "dashboard"
        else:
            state["events"] = snapshot["events"]
            state["finance"] = snapshot["finance"]
            is_dashboard = state["section"] == "dashboard"
        if is_dashboard:
            refresh_fn()
    except httpx.HTTPError:
        pass
