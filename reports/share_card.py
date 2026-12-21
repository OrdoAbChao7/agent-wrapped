from __future__ import annotations

from pathlib import Path
import textwrap


def export_share_card(summary: dict, output: str | Path = "agent_wrapped_share.png", theme: str = "Aurora") -> Path:
    output = Path(output)
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("导出 PNG 需要 Pillow，请先安装 requirements.txt") from exc
    colors = {
        "Aurora": ((8, 11, 18), (101, 246, 232), (155, 123, 255), (255, 102, 196)),
        "Cyber": ((6, 8, 13), (51, 220, 255), (255, 213, 79), (255, 82, 148)),
        "Nebula": ((14, 9, 24), (196, 137, 255), (112, 179, 255), (255, 143, 209)),
    }
    bg, cyan, purple, pink = colors.get(theme, colors["Aurora"])
    width, height = 1080, 1920
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    for y in range(0, height, 80):
        draw.line((0, y, width, y), fill=tuple(min(255, c + 8) for c in bg), width=1)
    for x in range(0, width, 80):
        draw.line((x, 0, x, height), fill=tuple(min(255, c + 8) for c in bg), width=1)
    for box, color in [((80, 70, 1000, 690), purple), ((120, 1120, 960, 1490), cyan), ((120, 1510, 960, 1840), pink)]:
        draw.rounded_rectangle(box, radius=36, outline=color, width=2)
    try:
        font_path = next((p for p in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/YaHei.ttf", "DejaVuSans.ttf") if Path(p).exists()), "DejaVuSans.ttf")
        bold_path = next((p for p in ("C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/YaHei-Bold.ttf", "DejaVuSans-Bold.ttf") if Path(p).exists()), font_path)
        font_b = ImageFont.truetype(bold_path, 64)
        font_xl = ImageFont.truetype(bold_path, 120)
        font_l = ImageFont.truetype(bold_path, 48)
        font_m = ImageFont.truetype(font_path, 34)
        font_s = ImageFont.truetype(font_path, 28)
    except OSError:
        font_b = font_xl = font_l = font_m = font_s = ImageFont.load_default()
    draw.text((120, 120), "AGENT WRAPPED", fill=cyan, font=font_b)
    draw.text((120, 220), str(summary.get("year", "2026")), fill=(244, 247, 250), font=font_xl)
    draw.text((120, 390), summary.get("personality", "灵感捕手"), fill=pink, font=font_l)
    headline_lines = textwrap.wrap(
        str(summary.get("headline", "本地 AI 使用年度报告")),
        width=28,
        break_long_words=True,
        replace_whitespace=False,
    )
    for index, line in enumerate(headline_lines[:3]):
        draw.text((120, 470 + index * 48), line, fill=(220, 226, 235), font=font_m)
    metrics = [("AGENTS", summary.get("agent_count", 0)), ("CONVERSATIONS", summary.get("conversation_count", 0)), ("TOKENS", f"{summary.get('total_tokens', 0):,}"), ("ACTIVE DAYS", summary.get("active_days", 0))]
    y = 710
    for label, value in metrics:
        draw.text((140, y), label, fill=(158, 169, 190), font=font_s)
        draw.text((140, y + 42), str(value), fill=(244, 247, 250), font=font_l)
        y += 90
    draw.text((150, 1180), "MOST USED AGENT", fill=(158, 169, 190), font=font_s)
    draw.text((150, 1240), summary.get("top_agent", "暂无"), fill=cyan, font=font_l)
    draw.text((150, 1360), "TOPIC", fill=(158, 169, 190), font=font_s)
    topics = summary.get("topics", {})
    draw.text((150, 1410), max(topics, key=topics.get) if topics else "其他", fill=(244, 247, 250), font=font_l)
    draw.text((150, 1570), "YEARLY ACHIEVEMENTS", fill=(158, 169, 190), font=font_s)
    for index, item in enumerate(summary.get("achievements", [])[:4]):
        draw.text((150, 1620 + index * 48), f"-  {item}", fill=(244, 247, 250), font=font_m)
    draw.text((120, 1870), "Local-first · No uploads · Agent Wrapped", fill=(158, 169, 190), font=font_s)
    image.save(output, "PNG")
    return output
from .share_card_new import export_share_card
