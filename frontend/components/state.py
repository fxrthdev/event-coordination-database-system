from dataclasses import dataclass, field
from typing import Any


@dataclass
class DashboardState:
    section: str = "dashboard"
    events: list[dict[str, Any]] = field(default_factory=list)
    finance: dict[str, float] = field(
        default_factory=lambda: {"billed": 0.0, "paid": 0.0, "expenses": 0.0}
    )
    resource_records: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    dash_search: str = ""
    dash_status: str = "All"


@dataclass
class FormState:
    record: dict[str, Any] | None = None


@dataclass
class SavingState:
    active: bool = False
    last_sig: tuple[Any, ...] | None = None
    last_ts: float = 0.0


@dataclass
class FilterState:
    search: str = ""
    status: str = "All"


@dataclass
class DeleteState:
    record: dict[str, Any] | None = None


@dataclass
class AdminResetState:
    admin_id: int | None = None
