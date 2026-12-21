from __future__ import annotations


def format_number(value) -> str:
    return f"{int(value or 0):,}"


def format_timestamp(value: str | None) -> str:
    if not value:
        return "-"
    return str(value)[:19].replace("T", " ")
