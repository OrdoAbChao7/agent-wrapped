"""Batch export helpers for the featured 4:5 (1080x1350) Agent Wrapped share cards."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from PIL import Image, ImageDraw, ImageFont

from .share_card_new import FEATURED_THEMES, THEMES, export_share_card


def export_all_themes(
    report: Mapping[str, Any],
    output_dir: str | Path,
    stem: str = "agent_wrapped_share",
    themes: Iterable[str] | None = None,
    contact_sheet_path: str | Path | None = None,
) -> dict[str, Path]:
    """Render selected (default: Editorial, Receipt, BentoLight) styles and optional contact sheet."""
    selected = tuple(themes) if themes is not None else FEATURED_THEMES
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    result: dict[str, Path] = {}
    for theme in selected:
        path = directory / f"{stem}_{theme.lower()}.png"
        export_share_card(report, path, theme=theme)
        result[theme] = path

    if contact_sheet_path is not None:
        build_contact_sheet(result, contact_sheet_path)
    return result


def build_contact_sheet(cards: Mapping[str, Path], output_path: str | Path) -> Path:
    """Create a crisp 1x3 (or 2x2) side-by-side comparison contact sheet."""
    count = len(cards)
    cols = 3 if count == 3 else 2
    rows = (count + cols - 1) // cols
    tw, th = (520, 650) if cols == 3 else (540, 675)
    pad = 36
    label_h = 44
    cw = pad + cols * (tw + pad)
    ch = pad + rows * (th + label_h + pad)
    sheet = Image.new("RGB", (cw, ch), (20, 22, 26))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", 20)
    except OSError:
        font = ImageFont.load_default()

    cn_labels = {
        "Editorial": "Editorial · 瑞士印艺典藏版",
        "Receipt": "Receipt · 复古热敏小票版",
        "BentoLight": "BentoLight · 苹果极简卡片版",
        "MinimalDark": "MinimalDark · 极简暗色版",
    }
    for idx, (name, path) in enumerate(cards.items()):
        r, c = divmod(idx, cols)
        x = pad + c * (tw + pad)
        y = pad + r * (th + label_h + pad)
        img = Image.open(path).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(img, (x, y))
        draw.text((x, y + th + 10), cn_labels.get(name, name), fill=(235, 238, 244), font=font)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "PNG", optimize=True)
    return out


__all__ = ["FEATURED_THEMES", "THEMES", "build_contact_sheet", "export_all_themes"]
