from __future__ import annotations

from datetime import datetime


def format_number(value) -> str:
    return f"{int(value or 0):,}"


def format_timestamp(value: str | None) -> str:
    if not value:
        return "-"
    text = str(value).strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return text[:19].replace("T", " ")
