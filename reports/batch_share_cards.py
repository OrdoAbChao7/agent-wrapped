"""Batch export helpers for the three offline Agent Wrapped visual themes."""

from pathlib import Path
from typing import Any, Mapping

from .share_card_new import export_share_card


THEMES = ("Aurora", "Cyber", "Nebula")


def export_all_themes(
    report: Mapping[str, Any],
    output_dir: str | Path,
    stem: str = "agent_wrapped_share",
) -> dict[str, Path]:
    """Render all built-in themes into one directory and return their paths."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    result: dict[str, Path] = {}
    for theme in THEMES:
        path = directory / f"{stem}_{theme.lower()}.png"
        export_share_card(report, path, theme=theme)
        result[theme] = path
    return result


__all__ = ["THEMES", "export_all_themes"]
