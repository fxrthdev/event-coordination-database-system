from datetime import datetime, time
from typing import Any

def _format_time_12h(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, (int, float)) or (
        isinstance(val, str) and val.strip().replace(".", "", 1).isdigit()
    ):
        total_seconds = int(float(val)) % 86400
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        return time(hour=hours, minute=minutes).strftime("%I:%M %p")

    text = str(val).strip()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%I:%M %p")
        except ValueError:
            continue
    return text


def _normalize_input_date(val: Any) -> str:
    if val is None or val == "":
        return ""
    return str(val).strip()[:10]


def _normalize_input_time(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, (int, float)) or (
        isinstance(val, str) and val.strip().replace(".", "", 1).isdigit()
    ):
        total_seconds = int(float(val)) % 86400
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        return f"{hours:02d}:{minutes:02d}"

    text = str(val).strip()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return text[:5] if len(text) >= 5 else text


def _format_peso(val: Any) -> str:
    if val is None or val == "":
        return ""
    try:
        return f"₱{float(val):,.2f}"
    except (ValueError, TypeError):
        return str(val)

