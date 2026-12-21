"""Aurora share-card renderer for Agent Wrapped.

The renderer keeps the report local and data-driven while treating the PNG as an
editorial annual poster. It uses a small number of strong visual beats instead
of turning every metric into a dashboard panel.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H = 1080, 1920
ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "assets"
THEMES = {
    "Aurora": ((7, 10, 23), (101, 246, 226), (155, 121, 255), (255, 95, 198)),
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
    bg, cyan, violet, pink = theme
    image = Image.new("RGBA", (W, H), (*bg, 255))
    _glow(image, (-240, -100, 520, 720), violet, 110, 115)
    _glow(image, (650, 120, 1320, 860), pink, 125, 95)
    _glow(image, (-160, 1340, 760, 2260), cyan, 140, 95)
    draw = ImageDraw.Draw(image, "RGBA")
    rnd = random.Random(2026)
    for _ in range(560):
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


def _format_tokens(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 100_000:
        return f"{value / 1_000:.0f}K"
    return f"{value:,}"


def _orb(image: Image.Image, center: tuple[int, int], cyan, violet, pink):
    draw = ImageDraw.Draw(image, "RGBA")
    cx, cy = center
    _glow(image, (cx - 130, cy - 130, cx + 130, cy + 130), violet, 55, 85)
    for radius, color, width in ((136, pink, 2), (108, violet, 2), (78, cyan, 2)):
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(*color, 180), width=width)
    draw.arc((cx - 158, cy - 48, cx + 158, cy + 48), 7, 178, fill=(*cyan, 215), width=2)
    draw.arc((cx - 150, cy - 42, cx + 150, cy + 42), 188, 358, fill=(*pink, 215), width=2)
    orb_path = ASSET_DIR / "energy_orb.png"
    if orb_path.exists():
        try:
            orb = Image.open(orb_path).convert("RGBA")
            orb.thumbnail((124, 124), Image.Resampling.LANCZOS)
            image.alpha_composite(orb, (cx - orb.width // 2, cy - orb.height // 2))
        except OSError:
            pass
    draw = ImageDraw.Draw(image, "RGBA")
    draw.ellipse((cx - 45, cy - 45, cx + 45, cy + 45), outline=(246, 248, 252, 190), width=1)
    _text(draw, (cx, cy), "AI", _font(28, True), (246, 248, 252), "mm")


def _momentum_chart(image: Image.Image, box, values, cyan, violet, faint):
    draw = ImageDraw.Draw(image, "RGBA")
    x1, y1, x2, y2 = box
    values = list(values)[:12] or [0] * 12
    values += [0] * (12 - len(values))
    peak = max(values) or 1
    points = []
    for i, value in enumerate(values):
        x = x1 + int((x2 - x1) * i / max(1, len(values) - 1))
        y = y2 - int((y2 - y1) * value / peak)
        points.append((x, y))
    for row in range(4):
        y = y1 + int((y2 - y1) * row / 3)
        draw.line((x1, y, x2, y), fill=(32, 48, 78, 255), width=1)
    for i, (x, _y) in enumerate(points):
        if i == 0 or i == len(points) - 1 or i % 3 == 0:
            draw.line((x, y1, x, y2), fill=(28, 43, 71, 255), width=1)
        _text(draw, (x, y2 + 25), str(i + 1).zfill(2), _font(13), faint, "ma")
    if len(points) > 1:
        fill_points = [(x1, y2), *points, (x2, y2)]
        draw.line(points, fill=(22, 72, 82, 255), width=14, joint="curve")
        draw.line(points, fill=(*cyan, 245), width=4, joint="curve")
        for i, (x, y) in enumerate(points):
            radius = 9 if i == max(range(len(points)), key=lambda j: values[j]) else 5
            color = violet if i % 3 == 0 else cyan
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(*color, 255))
            draw.ellipse((x - radius - 4, y - radius - 4, x + radius + 4, y + radius + 4), outline=(*cyan, 60), width=1)


def export_share_card(report: Mapping[str, Any], output_path: str | Path, theme: str = "Aurora") -> Path:
    theme_name = theme if theme in THEMES else "Aurora"
    bg, cyan, violet, pink = THEMES[theme_name]
    white = (246, 248, 252)
    soft = (185, 196, 220)
    faint = (132, 146, 178)
    image = _background(theme_name, THEMES[theme_name])
    veil = Image.new("RGBA", image.size, (0, 0, 0, 0))
    veil_draw = ImageDraw.Draw(veil, "RGBA")
    veil_draw.rectangle((0, 0, W, H), fill=(*bg, 150))
    for y in range(H):
        veil_draw.line((0, y, W, y), fill=(0, 3, 12, int(24 + 72 * y / H)), width=1)
    image.alpha_composite(veil)
    _glow(image, (-260, 90, 500, 900), violet, 125, 68)
    _glow(image, (650, 170, 1320, 910), pink, 135, 58)
    _glow(image, (-50, 1400, 900, 2200), cyan, 165, 58)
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
    monthly = _pairs(_get(report, "monthly", "monthly_counts", "month_counts", default={}))
    values = [v for _, v in monthly[:12]] or [0] * 12

    margin = 82
    _text(draw, (margin, 64), "AGENT WRAPPED", _font(18, True), white)
    _text(draw, (W - margin, 64), str(year), _font(18, True), soft, "ra")
    draw.line((margin, 106, W - margin, 106), fill=(*white, 48), width=1)
    _pill(draw, (margin, 132, 246, 174), "LOCAL-FIRST", (5, 10, 25, 155), (*cyan, 160), _font(14, True), cyan)
    _pill(draw, (258, 132, 418, 174), theme_name.upper(), (5, 10, 25, 155), (*violet, 150), _font(14, True), soft)

    _text(draw, (margin, 244), "YOUR AI", _font(86, True), white)
    _text(draw, (margin, 350), "YEAR IN", _font(86, True), cyan)
    _text(draw, (margin, 456), "FLOW", _font(86, True), white)
    _text(draw, (margin, 590), "A private record of what you learned, built, and solved.", _font(21), soft)
    _orb(image, (846, 352), cyan, violet, pink)
    draw = ImageDraw.Draw(image, "RGBA")
    draw.arc((630, 165, 1070, 590), 202, 346, fill=(*cyan, 150), width=2)
    draw.arc((552, 245, 1048, 675), 12, 128, fill=(*pink, 120), width=2)
    draw.ellipse((681, 264, 694, 277), fill=(*white, 210))
    draw.ellipse((1000, 507, 1014, 521), fill=(*cyan, 200))

    draw.line((margin, 720, W - margin, 720), fill=(*white, 58), width=1)
    _text(draw, (margin, 760), "TOTAL TOKENS", _font(15, True), faint)
    _text(draw, (margin, 808), _format_tokens(tokens), _font(112, True), white)
    _text(draw, (margin + 312, 875), "IN LOCAL CONVERSATIONS", _font(18, True), cyan)
    draw.line((margin + 310, 798, margin + 310, 928), fill=(*white, 44), width=1)
    mini = [("AGENTS", len(agents), violet), ("CHATS", conversations, cyan), ("ACTIVE DAYS", active_days, pink)]
    for i, (label, value, color) in enumerate(mini):
        x = 470 + i * 180
        _text(draw, (x, 782), label, _font(13, True), faint)
        _text(draw, (x, 820), f"{value:,}", _font(38, True), color)

    _text(draw, (margin, 1010), "MOMENTUM", _font(15, True), faint)
    _text(draw, (W - margin, 1010), "12 MONTHS", _font(15, True), soft, "ra")
    _momentum_chart(image, (margin, 1074, W - margin, 1246), values, cyan, violet, faint)
    draw = ImageDraw.Draw(image, "RGBA")
    _text(draw, (margin, 1275), "Your usage found its own rhythm.", _font(20), soft)
    _text(draw, (W - margin, 1275), f"PEAK · {top_agent}", _font(16, True), cyan, "ra")

    _text(draw, (margin, 1370), "THE CONSTELLATION", _font(15, True), faint)
    _text(draw, (W - margin, 1370), "AGENT MIX", _font(15, True), soft, "ra")
    palette = (cyan, violet, pink, (255, 207, 108))
    max_value = max((value for _, value in agents), default=1) or 1
    if agents:
        for i, (name, value) in enumerate(agents[:4]):
            y = 1430 + i * 62
            color = palette[i % len(palette)]
            draw.ellipse((margin, y + 6, margin + 30, y + 36), fill=(*color, 220))
            _text(draw, (margin + 15, y + 21), str(i + 1).zfill(2), _font(11, True), bg, "mm")
            _text(draw, (margin + 54, y), _fit_text(name, _font(24, True), 250), _font(24, True), white)
            bar_x = 390
            bar_w = 500
            draw.rounded_rectangle((bar_x, y + 11, bar_x + bar_w, y + 27), radius=8, fill=(246, 248, 252, 25))
            draw.rounded_rectangle((bar_x, y + 11, bar_x + max(20, int(bar_w * value / max_value)), y + 27), radius=8, fill=(*color, 230))
            _text(draw, (W - margin, y + 3), f"{int(value):,}", _font(18, True), color, "ra")
    else:
        _text(draw, (margin, 1440), "等待本地扫描数据", _font(24, True), soft)

    _text(draw, (margin, 1710), "MOST DISCUSSED", _font(15, True), faint)
    for i, (name, _value) in enumerate(topics[:3]):
        x = margin + i * 300
        color = palette[i % 3]
        _pill(draw, (x, 1750, x + 270, 1794), _fit_text(name, _font(17, True), 230), (5, 10, 25, 175), (*color, 150), _font(17, True), color)
    draw.line((margin, 1834, W - margin, 1834), fill=(*white, 48), width=1)
    badge = str(achievements[0]) if achievements else "开始记录 AI 使用"
    _text(draw, (margin, 1860), _fit_text(badge, _font(21, True), 600), _font(21, True), white)
    _pill(draw, (W - margin - 260, 1850, W - margin, 1896), _fit_text(persona, _font(15, True), 220), (5, 10, 25, 170), (*pink, 150), _font(15, True), pink)
    _text(draw, (margin, 1910), f"{top_topic}  ·  LOCAL-FIRST  ·  NO UPLOADS", _font(14, True), soft)
    _text(draw, (W - margin, 1910), "AGENT WRAPPED", _font(14, True), faint, "ra")

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(output, "PNG", optimize=True)
    return output




