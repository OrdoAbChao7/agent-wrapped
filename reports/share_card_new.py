"""Editorial share-card renderer for Agent Wrapped.

The layout borrows the pacing of modern annual wrapped reports. It gives one
metric a clear stage, keeps supporting facts compact, and uses the 3D orb and
background as atmosphere instead of turning every section into a neon panel.
"""
from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H = 1080, 1920
ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "assets"
THEMES = {
    "Aurora": ((7, 10, 23), (104, 246, 228), (145, 116, 255), (255, 93, 193)),
    "Cyber": ((5, 8, 18), (54, 224, 255), (91, 121, 255), (255, 54, 183)),
    "Nebula": ((11, 8, 29), (104, 241, 255), (187, 125, 255), (255, 152, 226)),
}


def _font(size: int, bold: bool = False):
    paths = [
        Path("C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for path in paths:
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _get(report: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if report.get(key) is not None:
            return report[key]
    return default


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _pairs(value: Any) -> list[tuple[str, float]]:
    if isinstance(value, Mapping):
        return [(str(k), _num(v)) for k, v in value.items()]
    result: list[tuple[str, float]] = []
    if isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, (list, tuple)) and len(item) > 1:
                result.append((str(item[0]), _num(item[1])))
            elif isinstance(item, Mapping):
                result.append((str(item.get("name", item.get("label", ""))), _num(item.get("value", item.get("count", 0)))))
    return result


def _text(draw: ImageDraw.ImageDraw, xy, value: Any, font, fill, anchor=None):
    draw.text(xy, str(value), font=font, fill=fill, anchor=anchor)


def _fit_text(text: str, font, max_width: int) -> str:
    if not text:
        return ""
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    if probe.textlength(text, font=font) <= max_width:
        return text
    out = text
    while len(out) > 2 and probe.textlength(out + "…", font=font) > max_width:
        out = out[:-1]
    return out + "…"


def _glow(image: Image.Image, box, color, blur=28, alpha=120):
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer, "RGBA").ellipse(box, fill=(*color, alpha))
    image.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur)))


def _fallback(theme):
    bg, cyan, violet, _pink = theme
    image = Image.new("RGBA", (W, H), (*bg, 255))
    _glow(image, (-260, -80, 520, 720), violet, 100, 110)
    _glow(image, (700, 100, 1320, 840), _pink, 120, 95)
    _glow(image, (-160, 1420, 760, 2260), cyan, 130, 95)
    draw = ImageDraw.Draw(image, "RGBA")
    rnd = random.Random(2026)
    for _ in range(500):
        x, y = rnd.randrange(W), rnd.randrange(H)
        r = rnd.choice((1, 1, 1, 2, 3))
        color = cyan if rnd.random() > 0.5 else violet
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(*color, rnd.randrange(30, 130)))
    return image


def _background(theme_name: str, theme):
    for filename in (f"agent_wrapped_background_{theme_name.lower()}.png", "agent_wrapped_background.png"):
        path = ASSET_DIR / filename
        if path.exists():
            try:
                return ImageOps.fit(Image.open(path).convert("RGBA"), (W, H), method=Image.Resampling.LANCZOS)
            except OSError:
                continue
    return _fallback(theme)


def _pill(draw, box, label, fill, outline, font, text_fill):
    draw.rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=fill, outline=outline, width=1)
    _text(draw, ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), label, font, text_fill, "mm")


def _sparkline(draw, box, values, color):
    x1, y1, x2, y2 = box
    values = list(values) or [0] * 12
    peak = max(values) or 1
    points = []
    for i, value in enumerate(values[:12]):
        x = x1 + int((x2 - x1) * i / max(1, min(11, len(values) - 1)))
        y = y2 - int((y2 - y1) * value / peak)
        points.append((x, y))
    if len(points) > 1:
        draw.line(points, fill=(*color, 235), width=4, joint="curve")
        for x, y in points:
            draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(*color, 255))


def export_share_card(report: Mapping[str, Any], output_path: str | Path, theme: str = "Aurora") -> Path:
    theme_name = theme if theme in THEMES else "Aurora"
    bg, cyan, violet, pink = THEMES[theme_name]
    white = (246, 248, 252)
    soft = (183, 194, 219)
    faint = (133, 146, 176)

    image = _background(theme_name, THEMES[theme_name])
    veil = Image.new("RGBA", image.size, (0, 0, 0, 0))
    veil_draw = ImageDraw.Draw(veil, "RGBA")
    veil_draw.rectangle((0, 0, W, H), fill=(*bg, 164))
    for y in range(H):
        alpha = int(30 + 82 * (y / H))
        veil_draw.line((0, y, W, y), fill=(0, 3, 12, alpha), width=1)
    image.alpha_composite(veil)
    _glow(image, (-240, 180, 500, 940), violet, 120, 75)
    _glow(image, (690, 240, 1310, 850), pink, 140, 60)
    _glow(image, (40, 1380, 840, 2200), cyan, 160, 52)
    draw = ImageDraw.Draw(image, "RGBA")

    year = int(_num(_get(report, "year", default=2026)))
    agents = sorted(_pairs(_get(report, "agent_counts", "agents", "agent_usage", default={})), key=lambda item: item[1], reverse=True)
    topics = sorted(_pairs(_get(report, "topic_counts", "topics", "theme_counts", default={})), key=lambda item: item[1], reverse=True)
    achievements = list(_get(report, "achievements", "badges", default=[]))[:4]
    conversations = int(_num(_get(report, "conversation_count", "total_conversations", "conversations", default=0)))
    tokens = int(_num(_get(report, "total_tokens", "tokens", default=0)))
    active_days = int(_num(_get(report, "active_days", "active_day_count", default=0)))
    top_agent = str(_get(report, "top_agent", "most_used_agent", default=agents[0][0] if agents else "未识别"))
    top_topic = str(_get(report, "top_topic", "most_common_topic", default=topics[0][0] if topics else "其他"))
    persona = _get(report, "personality", "persona", default="AI 使用者")
    if isinstance(persona, Mapping):
        persona = persona.get("label", persona.get("name", "AI 使用者"))
    persona = str(persona)

    margin = 88
    _text(draw, (margin, 82), "AGENT WRAPPED", _font(18, True), white)
    _text(draw, (W - margin, 82), str(year), _font(18, True), soft, "ra")
    draw.line((margin, 122, W - margin, 122), fill=(*white, 48), width=1)
    _pill(draw, (margin, 148, 258, 190), "LOCAL-FIRST", (5, 10, 25, 150), (*cyan, 150), _font(15, True), cyan)
    _pill(draw, (270, 148, 428, 190), theme_name.upper(), (5, 10, 25, 150), (*violet, 145), _font(15, True), soft)

    hero_font = _font(82, True)
    _text(draw, (margin, 270), "YOUR AI", hero_font, white)
    _text(draw, (margin, 372), "YEAR IN FLOW", hero_font, cyan)
    _text(draw, (margin, 500), "A local snapshot of how you learned, built, and solved with AI.", _font(22), soft)

    core = (850, 330)
    for radius, color, alpha in ((122, pink, 70), (98, violet, 105), (72, cyan, 140)):
        draw.ellipse((core[0] - radius, core[1] - radius, core[0] + radius, core[1] + radius), outline=(*color, alpha), width=2)
    draw.arc((core[0] - 142, core[1] - 44, core[0] + 142, core[1] + 44), 8, 178, fill=(*cyan, 190), width=2)
    draw.arc((core[0] - 136, core[1] - 38, core[0] + 136, core[1] + 38), 188, 358, fill=(*pink, 190), width=2)
    orb_path = ASSET_DIR / "energy_orb.png"
    if orb_path.exists():
        try:
            orb = Image.open(orb_path).convert("RGBA")
            orb.thumbnail((112, 112), Image.Resampling.LANCZOS)
            image.alpha_composite(orb, (core[0] - orb.width // 2, core[1] - orb.height // 2))
            draw = ImageDraw.Draw(image, "RGBA")
        except OSError:
            pass
    draw.ellipse((core[0] - 44, core[1] - 44, core[0] + 44, core[1] + 44), outline=(*white, 175), width=1)
    _text(draw, core, "AI", _font(28, True), white, "mm")

    draw.rounded_rectangle((margin, 620, W - margin, 800), radius=34, fill=(5, 10, 25, 190), outline=(*white, 40), width=1)
    _text(draw, (124, 660), "YOUR TOOLKIT", _font(16, True), faint)
    _text(draw, (124, 704), f"{len(agents):02d}", _font(86, True), white)
    _text(draw, (270, 729), "AGENTS IN ROTATION", _font(18, True), soft)
    _text(draw, (W - 124, 668), "TOP AGENT", _font(16, True), faint, "ra")
    _text(draw, (W - 124, 706), _fit_text(top_agent, _font(34, True), 330), _font(34, True), cyan, "ra")
    draw.line((124, 772, W - 124, 772), fill=(*white, 28), width=1)
    _text(draw, (124, 790), "Most used model and session details stay local to this report.", _font(16), faint)

    stat_y = 868
    stats = [("CONVERSATIONS", conversations, cyan), ("TOKENS", tokens, violet), ("ACTIVE DAYS", active_days, pink)]
    for i, (label, value, color) in enumerate(stats):
        x = margin + i * 306
        _text(draw, (x, stat_y), label, _font(15, True), faint)
        display = f"{value:,}" if value < 1000000 else f"{value / 1000000:.1f}M"
        _text(draw, (x, stat_y + 34), display, _font(56, True), color)
        if i < 2:
            draw.line((x + 250, stat_y + 8, x + 250, stat_y + 100), fill=(*white, 40), width=1)

    panel_top, panel_bottom = 1032, 1264
    draw.rounded_rectangle((margin, panel_top, W - margin, panel_bottom), radius=32, fill=(5, 10, 25, 170), outline=(*white, 35), width=1)
    _text(draw, (124, panel_top + 32), "MOMENTUM", _font(15, True), faint)
    monthly = _pairs(_get(report, "monthly", "monthly_counts", "month_counts", default={}))
    values = [v for _, v in monthly[:12]] or [0] * 12
    _sparkline(draw, (124, panel_top + 80, W - 124, panel_top + 152), values, cyan)
    for i in range(12):
        x = 124 + int((W - 248) * i / 11)
        _text(draw, (x, panel_bottom - 32), str(i + 1).zfill(2), _font(14), faint, "ma")
    _text(draw, (W - 124, panel_top + 32), "MONTHS", _font(15, True), soft, "ra")

    _text(draw, (margin, 1338), "YOUR AI CONSTELLATION", _font(15, True), faint)
    if agents:
        max_value = max(value for _, value in agents) or 1
        for i, (name, value) in enumerate(agents[:4]):
            y = 1400 + i * 52
            color = (cyan, violet, pink, (255, 206, 106))[i % 4]
            _text(draw, (margin, y), _fit_text(name, _font(24, True), 280), _font(24, True), white)
            draw.rounded_rectangle((390, y + 8, 910, y + 22), radius=7, fill=(255, 255, 255, 32))
            draw.rounded_rectangle((390, y + 8, 390 + max(18, int(520 * value / max_value)), y + 22), radius=7, fill=(*color, 225))
            _text(draw, (W - margin, y), f"{int(value):,}", _font(18, True), color, "ra")

    chip_y = 1630
    _text(draw, (margin, chip_y), "MOST DISCUSSED", _font(15, True), faint)
    for i, (name, _value) in enumerate(topics[:3]):
        x = margin + i * 294
        color = (cyan, violet, pink)[i % 3]
        _pill(draw, (x, chip_y + 42, x + 258, chip_y + 86), _fit_text(name, _font(17, True), 220), (5, 10, 25, 180), (*color, 145), _font(17, True), color)

    close_y = 1748
    draw.line((margin, close_y, W - margin, close_y), fill=(*white, 45), width=1)
    badge = str(achievements[0]) if achievements else "开始记录 AI 使用"
    _text(draw, (margin, close_y + 34), "YEARLY SIGNAL", _font(15, True), faint)
    _text(draw, (margin, close_y + 70), _fit_text(badge, _font(25, True), 560), _font(25, True), white)
    _pill(draw, (W - margin - 258, close_y + 40, W - margin, close_y + 88), _fit_text(persona, _font(16, True), 210), (5, 10, 25, 180), (*pink, 145), _font(16, True), pink)
    _text(draw, (margin, 1894), f"{top_topic}  ·  LOCAL-FIRST  ·  NO UPLOADS", _font(15, True), soft)
    _text(draw, (W - margin, 1894), "AGENT WRAPPED", _font(15, True), faint, "ra")

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output
