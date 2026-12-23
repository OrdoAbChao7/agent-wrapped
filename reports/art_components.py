"""Reusable high-craft procedural & data-art visual component library for Agent Wrapped.

Provides 18 distinct style-locked artistic & data-art components across the 3 flagship
themes (Editorial, Receipt, BentoLight), all rendered at 2x supersampling with safe
alpha compositing and graceful empty/extreme data handling:

  Editorial (瑞士印艺典藏):
    1. draw_ed_bauhaus_ribbon      — 瑞士包豪斯几何分割丝带
    2. draw_ed_polar_clock_rose    — 24 小时极坐标南丁格尔玫瑰钟盘
    3. draw_ed_orbital_constellation — 多智能体包豪斯引力星轨图
    4. draw_ed_wax_seal_crest      — 瑞士孔版锯齿朱红战力纹章
    5. draw_ed_token_mosaic        — 蒙德里安比例构成色块阵
    6. draw_ed_streak_caliper      — 瑞士精密游标卡尺连击仪

  Receipt (复古热敏木刻):
    7. draw_rc_guilloche_band      — 钞票级数学扭索防伪波纹带
    8. draw_rc_astrolabe_dial      — 复古铜版 24H 星盘节律表
    9. draw_rc_punch_card          — IBM 复古穿孔卡片活跃条
   10. draw_rc_postmark_stamp      — 国际航空波浪邮戳钢印
   11. draw_rc_archival_qr_stub    — 可撕式防伪数据矩阵副券
   12. draw_rc_letterpress_treemap — 活字铅排平台比例方阵

  BentoLight (极简瓷光极光):
   13. draw_bt_aurora_panel        — 多色域 Apple Keynote 极光毛玻璃主卡
   14. draw_bt_activity_rings      — Apple Watch 风格三环闭合进度环
   15. draw_bt_radial_halo_clock   — 24 小时极光径向光环钟
   16. draw_bt_token_flow_ribbon   — 三次贝塞尔柔光 Token 流向丝带
   17. draw_bt_bubble_cluster      — 瓷光立体引力气泡阵营图
   18. draw_bt_holo_rank_badge     — 全息虹彩玻璃评级铭牌
"""
from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageDraw, ImageFilter

from . import share_card_new as base

SCALE = base.SCALE


def _s(v: float) -> int:
    return base._s(v)


def _text(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    value: Any,
    size: int,
    fill: tuple[int, ...],
    *,
    style: str = "sans",
    bold: bool = False,
    anchor: str = "la",
) -> None:
    base._text(draw, x, y, value, size, fill, style=style, bold=bold, anchor=anchor)


def _fit(text: Any, size: int, max_w: float, *, style: str = "sans", bold: bool = False) -> str:
    return base._fit(str(text or ""), size, max_w, style=style, bold=bold)


def _fmt(val: int | float, locale: str = "zh") -> str:
    return base._fmt_compact(val, locale=locale)


def _overlay(canvas: Image.Image, fn, box: tuple[float, float, float, float] | None = None) -> None:
    """Alpha-composite translucent vector art. Pass logical `box=(x1,y1,x2,y2)` for 10x faster local compositing."""
    if box is None:
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        fn(ImageDraw.Draw(layer, "RGBA"))
        canvas.alpha_composite(layer)
        return
    x1, y1, x2, y2 = box
    sx1 = max(0, _s(x1) - 4)
    sy1 = max(0, _s(y1) - 4)
    sx2 = min(canvas.width, _s(x2) + 4)
    sy2 = min(canvas.height, _s(y2) + 4)
    if sx2 <= sx1 or sy2 <= sy1:
        return
    layer = Image.new("RGBA", (sx2 - sx1, sy2 - sy1), (0, 0, 0, 0))

    class _OffsetDraw:
        def __init__(self, d: ImageDraw.ImageDraw, ox: int, oy: int) -> None:
            self._d = d
            self._ox = ox
            self._oy = oy

        def _shift_box(self, b):
            return (b[0] - self._ox, b[1] - self._oy, b[2] - self._ox, b[3] - self._oy)

        def _shift_pts(self, pts):
            return [(p[0] - self._ox, p[1] - self._oy) for p in pts]

        def pieslice(self, b, *a, **kw):
            return self._d.pieslice(self._shift_box(b), *a, **kw)

        def ellipse(self, b, *a, **kw):
            return self._d.ellipse(self._shift_box(b), *a, **kw)

        def rounded_rectangle(self, b, *a, **kw):
            return self._d.rounded_rectangle(self._shift_box(b), *a, **kw)

        def rectangle(self, b, *a, **kw):
            return self._d.rectangle(self._shift_box(b), *a, **kw)

        def polygon(self, pts, *a, **kw):
            return self._d.polygon(self._shift_pts(pts), *a, **kw)

        def line(self, pts, *a, **kw):
            if len(pts) == 4 and isinstance(pts[0], (int, float)):
                return self._d.line((pts[0] - self._ox, pts[1] - self._oy, pts[2] - self._ox, pts[3] - self._oy), *a, **kw)
            return self._d.line(self._shift_pts(pts), *a, **kw)

    fn(_OffsetDraw(ImageDraw.Draw(layer, "RGBA"), sx1, sy1))
    canvas.alpha_composite(layer, (sx1, sy1))


def _cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 24,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


# ======================================================================
# GROUP 1: Editorial — 瑞士印艺典藏画报（6 种新形态组件）
# ======================================================================
ED_PAPER = (244, 240, 232)
ED_OBSIDIAN = (24, 24, 22)
ED_CREAM = (246, 241, 232)
ED_INK = (22, 22, 20)
ED_MUTED = (96, 91, 82)
ED_FAINT = (146, 140, 130)
ED_RULE = (204, 198, 186)
ED_VERMILION = (217, 74, 39)
ED_COBALT = (34, 78, 156)
ED_FOREST = (34, 110, 76)
ED_OCHRE = (182, 132, 52)


def draw_ed_bauhaus_ribbon(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float = 22.0,
) -> None:
    """1. Swiss Bauhaus geometric ornamental divider ribbon."""
    draw.rectangle((_s(x), _s(y), _s(x + w), _s(y + h)), fill=(238, 233, 223, 255))
    draw.line((_s(x), _s(y), _s(x + w), _s(y)), fill=(*ED_INK, 230), width=_s(1.2))
    draw.line((_s(x), _s(y + h), _s(x + w), _s(y + h)), fill=(*ED_INK, 230), width=_s(1.2))

    unit = max(18.0, h)
    n = max(1, int(w // unit))
    actual_u = w / n
    palette = [ED_VERMILION, ED_COBALT, ED_OCHRE, ED_FOREST, ED_INK]
    for i in range(n):
        ux = x + i * actual_u
        ux2 = ux + actual_u
        cy = y + h / 2
        col = palette[i % len(palette)]
        kind = i % 6
        if kind == 0:
            draw.pieslice((_s(ux + 2), _s(y + 2), _s(ux2 - 2), _s(y + h - 2)), 0, 180, fill=(*col, 240))
        elif kind == 1:
            draw.polygon([(_s(ux + 3), _s(y + h - 3)), (_s(ux + actual_u / 2), _s(y + 3)), (_s(ux2 - 3), _s(y + h - 3))], fill=(*col, 240))
        elif kind == 2:
            draw.ellipse((_s(ux + 4), _s(y + 4), _s(ux2 - 4), _s(y + h - 4)), outline=(*ED_INK, 230), width=_s(1.4))
            draw.ellipse((_s(ux + actual_u / 2 - 2.5), _s(cy - 2.5), _s(ux + actual_u / 2 + 2.5), _s(cy + 2.5)), fill=(*ED_VERMILION, 255))
        elif kind == 3:
            for k in range(3):
                hx = ux + 4 + k * (actual_u - 8) / 3
                draw.line((_s(hx), _s(y + h - 3), _s(hx + 5), _s(y + 3)), fill=(*col, 220), width=_s(1.4))
        elif kind == 4:
            draw.rectangle((_s(ux + 4), _s(y + 4), _s(ux2 - 4), _s(y + h - 4)), fill=(*col, 235))
        else:
            cx = ux + actual_u / 2
            draw.line((_s(cx), _s(y + 3), _s(cx), _s(y + h - 3)), fill=(*ED_INK, 220), width=_s(1.2))
            draw.line((_s(ux + 3), _s(cy), _s(ux2 - 3), _s(cy)), fill=(*ED_INK, 220), width=_s(1.2))


def draw_ed_polar_clock_rose(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    hourly: list[int],
    peak_hour: int,
) -> None:
    """2. 24-Hour Swiss Nightingale Polar Rose Clock."""
    vals = (hourly + [0] * 24)[:24]
    peak = max(vals) if any(vals) else 1
    inner_r = radius * 0.38
    max_r = radius * 0.90

    draw = ImageDraw.Draw(canvas, "RGBA")
    for frac in (0.38, 0.58, 0.76, 0.94):
        rr = radius * frac
        draw.ellipse((_s(cx - rr), _s(cy - rr), _s(cx + rr), _s(cy + rr)), outline=(*ED_RULE, 200), width=_s(1))

    def _petals(od) -> None:
        for h, v in enumerate(vals):
            a0 = -90.0 + h * 15.0 - 6.2
            a1 = -90.0 + h * 15.0 + 6.2
            r_out = inner_r + (max_r - inner_r) * (0.16 + 0.84 * (v / peak)) if v > 0 else inner_r + 4
            if h == peak_hour and v > 0:
                col = (*ED_VERMILION, 240)
            elif 18 <= h <= 23:
                col = (*ED_COBALT, 195)
            elif 6 <= h <= 17:
                col = (*ED_OCHRE, 200)
            else:
                col = (*ED_INK, 175)
            od.pieslice((_s(cx - r_out), _s(cy - r_out), _s(cx + r_out), _s(cy + r_out)), a0, a1, fill=col)

    _overlay(canvas, _petals, box=(cx - radius, cy - radius, cx + radius, cy + radius))
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.ellipse((_s(cx - inner_r), _s(cy - inner_r), _s(cx + inner_r), _s(cy + inner_r)), fill=(*ED_PAPER, 255), outline=(*ED_INK, 240), width=_s(1.8))
    _text(draw, cx, cy - radius * 0.09, f"{peak_hour:02d}:00", int(max(13, radius * 0.21)), ED_INK, style="mono", bold=True, anchor="mm")
    _text(draw, cx, cy + radius * 0.16, "高峰", int(max(11, radius * 0.14)), ED_VERMILION, style="sans", bold=True, anchor="mm")

    tick_sz = int(max(12, radius * 0.15))
    for hr, lbl in ((0, "00时"), (6, "06时"), (12, "12时"), (18, "18时")):
        ang = math.radians(-90 + hr * 15)
        lx = cx + math.cos(ang) * (radius + tick_sz * 0.85)
        ly = cy + math.sin(ang) * (radius + tick_sz * 0.85)
        _text(draw, lx, ly, lbl, tick_sz, ED_MUTED, style="sans", bold=True, anchor="mm")


def draw_ed_orbital_constellation(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    agents: list[dict[str, Any]],
) -> None:
    """3. Multi-Agent Bauhaus Orbital Constellation."""
    draw = ImageDraw.Draw(canvas, "RGBA")
    # Crosshairs & concentric orbits
    draw.line((_s(cx - radius), _s(cy), _s(cx + radius), _s(cy)), fill=(*ED_RULE, 150), width=_s(1))
    draw.line((_s(cx), _s(cy - radius), _s(cx), _s(cy + radius)), fill=(*ED_RULE, 150), width=_s(1))
    for frac in (0.45, 0.72, 0.96):
        rr = radius * frac
        draw.ellipse((_s(cx - rr), _s(cy - rr), _s(cx + rr), _s(cy + rr)), outline=(*ED_FAINT, 150), width=_s(1))

    if not agents:
        draw.ellipse((_s(cx - 22), _s(cy - 22), _s(cx + 22), _s(cy + 22)), fill=(*ED_RULE, 255))
        _text(draw, cx, cy, "暂无", 12, ED_MUTED, style="sans", anchor="mm")
        return

    cols = [ED_VERMILION, ED_COBALT, ED_FOREST, ED_OCHRE, ED_INK, (124, 96, 68)]
    # Central star = Top Agent
    top = agents[0]
    core_r = radius * 0.25
    # Satellites
    sats = agents[1:6]
    max_s = max((a["sessions"] for a in sats), default=1) or 1
    orbit_radii = [0.56, 0.74, 0.84, 0.68, 0.92]
    sat_angles = [-32, 42, 138, 210, -118]

    lbl_sz = int(max(12, radius * 0.15))
    for i, item in enumerate(sats):
        ang = math.radians(sat_angles[i % len(sat_angles)])
        orr = radius * orbit_radii[i % len(orbit_radii)]
        sx = cx + math.cos(ang) * orr
        sy = cy + math.sin(ang) * orr
        sr = max(11.0, radius * (0.10 + 0.08 * (item["sessions"] / max_s)))
        col = cols[(i + 1) % len(cols)]
        draw.line((_s(cx), _s(cy), _s(sx), _s(sy)), fill=(*col, 150), width=_s(1.6))
        draw.ellipse((_s(sx - sr), _s(sy - sr), _s(sx + sr), _s(sy + sr)), fill=(*col, 245), outline=(*ED_PAPER, 255), width=_s(2))
        _text(draw, sx, sy, f"{i + 2}", int(max(11, sr * 0.9)), ED_CREAM, style="mono", bold=True, anchor="mm")
        lbl_y = sy + sr + lbl_sz * 0.72 if sy >= cy else sy - sr - lbl_sz * 0.72
        _text(draw, sx, lbl_y, _fit(item["agent"], lbl_sz, radius * 1.15, bold=True), lbl_sz, ED_INK, style="sans", bold=True, anchor="mm")

    # Core drawn on top
    core_r = radius * 0.34
    draw.ellipse((_s(cx - core_r), _s(cy - core_r), _s(cx + core_r), _s(cy + core_r)), fill=(*ED_VERMILION, 255), outline=(*ED_OBSIDIAN, 255), width=_s(2.4))
    short_top = top["agent"].split()[0] if len(top["agent"]) > 8 else top["agent"]
    _text(draw, cx, cy - core_r * 0.22, _fit(short_top, int(max(12, core_r * 0.44)), core_r * 1.85, bold=True), int(max(12, core_r * 0.44)), ED_CREAM, style="sans", bold=True, anchor="mm")
    _text(draw, cx, cy + core_r * 0.32, _fmt(top["tokens"]), int(max(11, core_r * 0.38)), (252, 224, 212), style="mono", bold=True, anchor="mm")


def draw_ed_wax_seal_crest(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    rank_code: str,
    year: int,
) -> None:
    """4. Swiss Risograph Serrated Vermilion Wax/Ink Rank Crest."""
    pts: list[tuple[int, int]] = []
    teeth = 28
    for i in range(teeth * 2):
        ang = i * math.pi / teeth
        r = radius if i % 2 == 0 else radius * 0.90
        pts.append((_s(cx + math.cos(ang) * r), _s(cy + math.sin(ang) * r)))

    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.polygon(pts, fill=(*ED_VERMILION, 245), outline=(156, 42, 18, 255))
    r_in = radius * 0.78
    draw.ellipse((_s(cx - r_in), _s(cy - r_in), _s(cx + r_in), _s(cy + r_in)), outline=(*ED_CREAM, 230), width=_s(1.8))
    r_in2 = radius * 0.68
    draw.ellipse((_s(cx - r_in2), _s(cy - r_in2), _s(cx + r_in2), _s(cy + r_in2)), outline=(*ED_CREAM, 130), width=_s(1))
    # Subtle sunburst ticks
    for deg in range(0, 360, 20):
        rad = math.radians(deg)
        draw.line(
            (_s(cx + math.cos(rad) * r_in2), _s(cy + math.sin(rad) * r_in2), _s(cx + math.cos(rad) * r_in), _s(cy + math.sin(rad) * r_in)),
            fill=(*ED_CREAM, 145),
            width=_s(1),
        )
    _text(draw, cx, cy - radius * 0.36, "年度战力", int(max(11, radius * 0.17)), ED_CREAM, style="sans", bold=True, anchor="mm")
    _text(draw, cx, cy + 2, rank_code, int(max(26, radius * 0.56)), ED_CREAM, style="display", bold=True, anchor="mm")
    _text(draw, cx, cy + radius * 0.43, f"{year} · 典藏", int(max(11, radius * 0.16)), (250, 226, 214), style="mono", bold=True, anchor="mm")


def draw_ed_token_mosaic(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float,
    parts: list[tuple[str, int, tuple[int, int, int]]],
) -> None:
    """5. Mondrian / Swiss Constructivist Proportional Mosaic."""
    active = [(lbl, max(0, int(v)), col) for lbl, v, col in parts if v > 0]
    draw.rectangle((_s(x), _s(y), _s(x + w), _s(y + h)), fill=(232, 226, 216, 255), outline=(*ED_INK, 240), width=_s(2))
    if not active:
        _text(draw, x + w / 2, y + h / 2, "暂无 Token 数据", 13, ED_MUTED, style="sans", anchor="mm")
        return
    tot = sum(v for _, v, _ in active) or 1
    # Sort largest first for dramatic Mondrian layout
    active.sort(key=lambda t: t[1], reverse=True)
    # Main block takes left 62%..74% clamped so smaller blocks stay crisp & legible
    main_lbl, main_val, main_col = active[0]
    main_pct = int(round(100 * main_val / tot))
    main_w = max(w * 0.48, min(w * 0.68, w * (main_val / tot)))
    draw.rectangle((_s(x), _s(y), _s(x + main_w), _s(y + h)), fill=(*main_col, 245), outline=(*ED_INK, 255), width=_s(2))
    _text(draw, x + 14, y + 14, main_lbl, 13, ED_CREAM, style="sans", bold=True)
    _text(draw, x + 14, y + h - 18, f"{main_pct}% · {_fmt(main_val)}", 16, ED_CREAM, style="mono", bold=True, anchor="lb")

    rest = active[1:]
    if rest:
        rx = x + main_w
        rw = w - main_w
        rest_tot = sum(v for _, v, _ in rest) or 1
        cur_y = y
        for idx, (lbl, val, col) in enumerate(rest):
            rh = (y + h - cur_y) if idx == len(rest) - 1 else max(28.0, (h - 28.0 * (len(rest) - 1 - idx)) * (val / rest_tot))
            draw.rectangle((_s(rx), _s(cur_y), _s(rx + rw), _s(cur_y + rh)), fill=(*col, 240), outline=(*ED_INK, 255), width=_s(2))
            if rh >= 26:
                _text(draw, rx + 10, cur_y + rh / 2, _fit(f"{lbl} {_fmt(val)}", 11, rw - 16, bold=True), 11, ED_CREAM, style="sans", bold=True, anchor="lm")
            cur_y += rh


def draw_ed_streak_caliper(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float,
    active_days: int,
    longest_streak: int,
    max_daily: int,
) -> None:
    """6. Swiss Precision Caliper & Streak Gauge."""
    draw.rectangle((_s(x), _s(y), _s(x + w), _s(y + h)), fill=(248, 245, 238, 255), outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, x + 14, y + 12, "年度连击游标尺", 13, ED_INK, style="sans", bold=True)
    _text(draw, x + w - 14, y + 13, f"连击 {longest_streak} 天 / 活跃 {active_days} 天", 12, ED_VERMILION, style="mono", bold=True, anchor="ra")

    bar_x, bar_y, bar_w = x + 14, y + 48, w - 28
    # Precision tick ruler
    draw.line((_s(bar_x), _s(bar_y + 22), _s(bar_x + bar_w), _s(bar_y + 22)), fill=(*ED_INK, 220), width=_s(1.5))
    for i in range(25):
        tx = bar_x + i * (bar_w / 24)
        th = 10 if i % 6 == 0 else (6 if i % 2 == 0 else 3)
        draw.line((_s(tx), _s(bar_y + 22), _s(tx), _s(bar_y + 22 + th)), fill=(*ED_MUTED, 200), width=_s(1))
    ratio = min(1.0, max(0.06, longest_streak / max(1, active_days))) if active_days > 0 else 0.05
    draw.rectangle((_s(bar_x), _s(bar_y), _s(bar_x + bar_w), _s(bar_y + 14)), fill=(226, 220, 210, 255))
    draw.rectangle((_s(bar_x), _s(bar_y), _s(bar_x + bar_w * ratio), _s(bar_y + 14)), fill=(*ED_FOREST, 245))
    px = bar_x + bar_w * ratio
    draw.polygon([(_s(px), _s(bar_y - 2)), (_s(px - 6), _s(bar_y - 11)), (_s(px + 6), _s(bar_y - 11))], fill=(*ED_VERMILION, 255))
    _text(draw, bar_x, y + h - 16, f"单日最高爆发：{max_daily:,} 次对话", 12, ED_MUTED, style="sans", anchor="lb")
    _text(draw, bar_x + bar_w, y + h - 16, f"连续占比 {int(round(ratio * 100))}%", 12, ED_FOREST, style="mono", bold=True, anchor="rb")


# ======================================================================
# GROUP 2: Receipt — 复古热敏分段票据（6 种新形态组件）
# ======================================================================
RC_PAPER = (252, 250, 245)
RC_INK = (25, 25, 23)
RC_MUTED = (100, 96, 88)
RC_FAINT = (150, 144, 134)
RC_RED = (186, 50, 42)
RC_BLUE = (34, 76, 134)
RC_GREEN = (32, 108, 74)


def draw_rc_guilloche_band(
    canvas: Image.Image,
    x: float,
    y: float,
    w: float,
    h: float = 34.0,
    *,
    ink_rgb: tuple[int, int, int] = RC_INK,
    accent_rgb: tuple[int, int, int] = RC_RED,
) -> None:
    """7. Mathematical Banknote Guilloche Security Wave Ribbon."""
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.line((_s(x), _s(y), _s(x + w), _s(y)), fill=(*ink_rgb, 180), width=_s(1))
    draw.line((_s(x), _s(y + h), _s(x + w), _s(y + h)), fill=(*ink_rgb, 180), width=_s(1))

    cy = y + h / 2
    amp = h * 0.36
    steps = max(120, int(w * 0.9))
    waves = [
        (0.045, 0.0, 0.95, ink_rgb, 125),
        (0.045, math.pi, 0.95, ink_rgb, 125),
        (0.090, math.pi / 3, 0.62, accent_rgb, 115),
        (0.090, math.pi * 4 / 3, 0.62, ink_rgb, 95),
        (0.0225, math.pi / 2, 0.85, ink_rgb, 80),
    ]
    for freq, phase, scale, col, alpha in waves:
        pts: list[tuple[int, int]] = []
        for i in range(steps + 1):
            px = x + (i / steps) * w
            py = cy + math.sin((px - x) * freq + phase) * amp * scale
            pts.append((_s(px), _s(py)))
        draw.line(pts, fill=(*col, alpha), width=_s(1))

    # Central engraved rosettes along the security band
    n_ros = max(3, int(w // 120))
    for k in range(n_ros):
        rx = x + (k + 0.5) * (w / n_ros)
        rr = h * 0.28
        draw.ellipse((_s(rx - rr), _s(cy - rr), _s(rx + rr), _s(cy + rr)), fill=(*RC_PAPER, 255), outline=(*ink_rgb, 200), width=_s(1))
        draw.polygon(
            [(_s(rx), _s(cy - rr * 0.65)), (_s(rx + rr * 0.65), _s(cy)), (_s(rx), _s(cy + rr * 0.65)), (_s(rx - rr * 0.65), _s(cy))],
            fill=(*accent_rgb, 210),
        )


def draw_rc_astrolabe_dial(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    hourly: list[int],
    peak_hour: int,
) -> None:
    """8. Copperplate Engraved 24H Astrolabe Clock Dial."""
    vals = (hourly + [0] * 24)[:24]
    peak = max(vals) if any(vals) else 1
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.ellipse((_s(cx - radius), _s(cy - radius), _s(cx + radius), _s(cy + radius)), outline=(*RC_INK, 220), width=_s(1.6))
    r_mid = radius * 0.86
    draw.ellipse((_s(cx - r_mid), _s(cy - r_mid), _s(cx + r_mid), _s(cy + r_mid)), outline=(*RC_FAINT, 180), width=_s(1))
    r_in = radius * 0.36
    draw.ellipse((_s(cx - r_in), _s(cy - r_in), _s(cx + r_in), _s(cy + r_in)), outline=(*RC_INK, 200), width=_s(1.4))

    # Fine 48 compass ticks on outer bezel
    for i in range(48):
        ang = math.radians(-90 + i * 7.5)
        t_in = r_mid if i % 2 == 0 else radius * 0.92
        draw.line(
            (_s(cx + math.cos(ang) * t_in), _s(cy + math.sin(ang) * t_in), _s(cx + math.cos(ang) * radius), _s(cy + math.sin(ang) * radius)),
            fill=(*RC_MUTED, 190),
            width=_s(1.1),
        )

    # 24 engraved radial spokes
    for h, v in enumerate(vals):
        ang = math.radians(-90 + h * 15)
        len_r = r_in + (r_mid - r_in) * (0.16 + 0.82 * (v / peak)) if v > 0 else r_in + 4
        is_pk = h == peak_hour and v > 0
        col = RC_RED if is_pk else (RC_BLUE if 18 <= h <= 23 else RC_INK)
        draw.line(
            (_s(cx + math.cos(ang) * r_in), _s(cy + math.sin(ang) * r_in), _s(cx + math.cos(ang) * len_r), _s(cy + math.sin(ang) * len_r)),
            fill=(*col, 240),
            width=_s(3.8 if is_pk else 2.2),
        )
        ex, ey = cx + math.cos(ang) * len_r, cy + math.sin(ang) * len_r
        if is_pk:
            draw.ellipse((_s(ex - 4.5), _s(ey - 4.5), _s(ex + 4.5), _s(ey + 4.5)), fill=(*RC_RED, 255))
        elif v > 0:
            draw.ellipse((_s(ex - 2.4), _s(ey - 2.4), _s(ex + 2.4), _s(ey + 2.4)), fill=(*col, 225))

    _text(draw, cx, cy - radius * 0.08, f"{peak_hour:02d}:00", int(max(13, radius * 0.21)), RC_RED, style="mono", bold=True, anchor="mm")
    _text(draw, cx, cy + radius * 0.16, "星盘", int(max(11, radius * 0.14)), RC_MUTED, style="sans", bold=True, anchor="mm")
    tick_sz = int(max(12, radius * 0.15))
    for hr, lbl in ((0, "00"), (6, "06"), (12, "12"), (18, "18")):
        ang = math.radians(-90 + hr * 15)
        _text(draw, cx + math.cos(ang) * (radius + tick_sz * 0.85), cy + math.sin(ang) * (radius + tick_sz * 0.85), lbl, tick_sz, RC_MUTED, style="mono", bold=True, anchor="mm")


def draw_rc_punch_card(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float,
    monthly: list[int],
) -> None:
    """9. Vintage IBM Punch-Card Monthly Activity Matrix."""
    cut = 14.0
    poly = [
        (_s(x + cut), _s(y)),
        (_s(x + w), _s(y)),
        (_s(x + w), _s(y + h)),
        (_s(x), _s(y + h)),
        (_s(x), _s(y + cut)),
    ]
    draw.polygon(poly, fill=(246, 241, 229, 255), outline=(*RC_INK, 200))
    _text(draw, x + 18, y + 8, "复古穿孔月历卡", 11, RC_MUTED, style="sans", bold=True)
    _text(draw, x + w - 12, y + 8, "12 个月 · 5 级强度", 10, RC_FAINT, style="sans", anchor="ra")

    vals = (monthly + [0] * 12)[:12]
    peak = max(vals) if any(vals) else 1
    gx1, gx2 = x + 18, x + w - 18
    gy1, gy2 = y + 32, y + h - 22
    col_step = (gx2 - gx1) / 12
    row_step = (gy2 - gy1) / 5
    for m_idx, mv in enumerate(vals):
        cx = gx1 + (m_idx + 0.5) * col_step
        lit = int(round(5 * (mv / peak))) if mv > 0 else 0
        is_pk = mv == peak and mv > 0
        for r in range(5):
            # Bottom row = level 1, top row = level 5
            level = 5 - r
            ry = gy1 + (r + 0.5) * row_step
            pw, ph = max(5.0, col_step * 0.44), max(4.0, row_step * 0.52)
            if level <= lit:
                col = RC_RED if is_pk else RC_INK
                draw.rectangle((_s(cx - pw / 2), _s(ry - ph / 2), _s(cx + pw / 2), _s(ry + ph / 2)), fill=(*col, 235))
            else:
                draw.rectangle((_s(cx - pw / 2), _s(ry - ph / 2), _s(cx + pw / 2), _s(ry + ph / 2)), outline=(206, 200, 188, 220), width=_s(1))
        _text(draw, cx, gy2 + 8, f"{m_idx + 1}", 10, RC_RED if is_pk else RC_MUTED, style="mono", bold=is_pk, anchor="ma")


def draw_rc_postmark_stamp(
    canvas: Image.Image,
    x: float,
    y: float,
    year: int,
    agent_count: int,
    color: tuple[int, int, int] = RC_BLUE,
) -> None:
    """10. Vintage Air-Mail Postmark + 5 Undulating Cancellation Lines."""
    st_w, st_h = 260, 108
    st = Image.new("RGBA", (_s(st_w), _s(st_h)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st, "RGBA")
    cx, cy, r = 52.0, 54.0, 44.0
    sd.ellipse((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), outline=(*color, 195), width=_s(2.4))
    sd.ellipse((_s(cx - r + 7), _s(cy - r + 7), _s(cx + r - 7), _s(cy + r - 7)), outline=(*color, 130), width=_s(1))
    _text(sd, cx, cy - 16, "本地核验", 11, (*color, 210), style="sans", bold=True, anchor="mm")
    _text(sd, cx, cy + 2, str(year), 16, (*color, 215), style="mono", bold=True, anchor="mm")
    _text(sd, cx, cy + 20, f"{agent_count:02d} 平台", 10, (*color, 190), style="sans", bold=True, anchor="mm")

    # 5 wavy postmark cancellation lines extending to the right
    for row in range(5):
        wy = 22.0 + row * 16.0
        pts: list[tuple[int, int]] = []
        for i in range(46):
            px = 104.0 + i * 3.3
            py = wy + math.sin(i * 0.55) * 4.2
            pts.append((_s(px), _s(py)))
        sd.line(pts, fill=(*color, 170), width=_s(1.6))

    rot = st.rotate(-6, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, (_s(x), _s(y)))


def draw_rc_archival_qr_stub(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float,
    seed_val: int,
    code_label: str,
    rank_code: str,
) -> None:
    """11. Detachable Commemorative Ticket Stub with Deterministic Data-Matrix Seal."""
    draw.rectangle((_s(x), _s(y), _s(x + w), _s(y + h)), fill=(247, 243, 234, 255), outline=(*RC_INK, 200), width=_s(1.2))
    # Left & right semicircular ticket punch cutouts
    nr = 8.0
    cy = y + h / 2
    draw.ellipse((_s(x - nr), _s(cy - nr), _s(x + nr), _s(cy + nr)), fill=(*RC_PAPER, 255), outline=(*RC_INK, 180), width=_s(1))
    draw.ellipse((_s(x + w - nr), _s(cy - nr), _s(x + w + nr), _s(cy + nr)), fill=(*RC_PAPER, 255), outline=(*RC_INK, 180), width=_s(1))

    # Deterministic 11x11 archival data-matrix on left
    mat_sz = min(h - 20, 68.0)
    mx, my = x + 18, y + (h - mat_sz) / 2
    cell = mat_sz / 11
    rnd = random.Random(seed_val + 997)
    for r in range(11):
        for c in range(11):
            is_border = r == 10 or c == 0 or (r == 0 and c % 2 == 0) or (c == 10 and r % 2 == 0)
            on = is_border or (rnd.random() < 0.48)
            if on:
                draw.rectangle((_s(mx + c * cell), _s(my + r * cell), _s(mx + (c + 1) * cell - 0.5), _s(my + (r + 1) * cell - 0.5)), fill=(*RC_INK, 235))

    tx = mx + mat_sz + 18
    t_sz = 18 if h >= 100 else 13
    s_sz = 16 if h >= 100 else 12
    _text(draw, tx, y + h * 0.14, "年度归档存根 · 离线防伪码", t_sz, RC_RED, style="sans", bold=True)
    _text(draw, tx, y + h * 0.44, _fit(code_label, s_sz, w - (tx - x) - 96, style="mono", bold=True), s_sz, RC_INK, style="mono", bold=True)
    _text(draw, tx, y + h * 0.72, "零云端传输 · 仅本机只读留档", max(11, s_sz - 1), RC_MUTED, style="sans")

    # Right mini rank badge
    bw_r = 78 if h >= 100 else 54
    bx = x + w - bw_r - 16
    draw.rectangle((_s(bx), _s(y + 14), _s(x + w - 16), _s(y + h - 14)), fill=(*RC_INK, 255))
    _text(draw, (bx + x + w - 16) / 2, y + h / 2, rank_code, 24 if h >= 100 else 18, RC_PAPER, style="mono", bold=True, anchor="mm")


def draw_rc_letterpress_treemap(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float,
    agents: list[dict[str, Any]],
) -> None:
    """12. Letterpress Type-Case Proportional Agent Matrix."""
    draw.rectangle((_s(x), _s(y), _s(x + w), _s(y + h)), fill=(246, 242, 234, 255), outline=(*RC_INK, 220), width=_s(1.4))
    if not agents:
        _text(draw, x + w / 2, y + h / 2, "暂无平台数据", 13, RC_MUTED, style="sans", anchor="mm")
        return
    top5 = agents[:5]
    tot = sum(max(1, a["tokens"]) for a in top5) or 1
    first = top5[0]
    w1 = max(w * 0.42, min(w * 0.58, w * (max(1, first["tokens"]) / tot)))
    draw.rectangle((_s(x), _s(y), _s(x + w1), _s(y + h)), fill=(*RC_INK, 240), outline=(*RC_PAPER, 255), width=_s(1.5))
    _text(draw, x + 12, y + 12, "01 主力 Token", 11, (226, 152, 138), style="sans", bold=True)
    _text(draw, x + 12, y + 32, _fit(first["agent"], 16, w1 - 24, bold=True), 16, RC_PAPER, style="sans", bold=True)
    _text(draw, x + 12, y + h - 16, f"{_fmt(first['tokens'])} ({int(round(100 * first['tokens'] / tot))}%)", 13, RC_PAPER, style="mono", bold=True, anchor="lb")

    rest = top5[1:]
    if rest:
        rx, rw = x + w1, w - w1
        rh = h / 2
        cols = [(236, 230, 219), (242, 237, 228), (232, 226, 215), (245, 240, 232)]
        for i, item in enumerate(rest[:4]):
            r, c = divmod(i, 2)
            cw = rw / 2
            cx1, cy1 = rx + c * cw, y + r * rh
            draw.rectangle((_s(cx1), _s(cy1), _s(cx1 + cw), _s(cy1 + rh)), fill=(*cols[i], 255), outline=(*RC_INK, 180), width=_s(1))
            _text(draw, cx1 + 8, cy1 + 8, _fit(item["agent"], 12, cw - 16, bold=True), 12, RC_INK, style="sans", bold=True)
            _text(draw, cx1 + 8, cy1 + rh - 10, _fmt(item["tokens"]), 12, RC_RED if i == 0 else RC_BLUE, style="mono", bold=True, anchor="lb")


# ======================================================================
# GROUP 3: BentoLight — 极简瓷光工作台（6 种新形态组件）
# ======================================================================
BT_WHITE = (255, 255, 255)
BT_INK = (17, 24, 39)
BT_MUTED = (92, 108, 130)
BT_FAINT = (142, 156, 176)
BT_BLUE = (37, 99, 235)
BT_INDIGO = (79, 70, 229)
BT_CYAN = (14, 165, 233)
BT_EMERALD = (5, 150, 105)
BT_CORAL = (234, 88, 12)
BT_AMBER = (217, 119, 6)
BT_SLATE = (100, 116, 139)


def draw_bt_aurora_panel(
    canvas: Image.Image,
    box: tuple[float, float, float, float],
    *,
    variant: str = "constellation",
    radius: float = 28.0,
    shadow: bool = True,
) -> None:
    """13. Procedural Apple Keynote Multi-Variant Luminous Aurora Hero Panel."""
    x1, y1, x2, y2 = box
    pw, ph = max(4, _s(x2 - x1)), max(4, _s(y2 - y1))
    sx1, sy1 = _s(x1), _s(y1)

    if shadow:
        sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh, "RGBA").rounded_rectangle((sx1, sy1 + _s(10), sx1 + pw, sy1 + ph + _s(10)), radius=_s(radius), fill=(15, 23, 42, 46))
        sh = sh.filter(ImageFilter.GaussianBlur(_s(18)))
        canvas.alpha_composite(sh)

    presets = {
        "constellation": (
            (11, 16, 36),
            [(0.78, 0.25, 0.42, (79, 70, 229, 175)), (0.92, 0.78, 0.46, (14, 165, 233, 155)), (0.62, 0.85, 0.34, (37, 99, 235, 130))],
            (129, 140, 248),
            (56, 189, 248),
        ),
        "chronometer": (
            (10, 20, 34),
            [(0.82, 0.30, 0.44, (16, 185, 129, 165)), (0.66, 0.78, 0.40, (37, 99, 235, 160)), (0.95, 0.85, 0.36, (14, 165, 233, 150))],
            (52, 211, 153),
            (96, 165, 250),
        ),
        "nebula": (
            (18, 14, 38),
            [(0.80, 0.22, 0.44, (139, 92, 246, 175)), (0.90, 0.75, 0.44, (245, 158, 11, 135)), (0.60, 0.65, 0.38, (59, 130, 246, 140))],
            (196, 181, 253),
            (251, 191, 36),
        ),
    }
    base_rgb, glows, rib1, rib2 = presets.get(variant, presets["constellation"])
    panel = Image.new("RGBA", (pw, ph), (*base_rgb, 255))

    # Volumetric radial aurora glow blobs
    glow_layer = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer, "RGBA")
    for gx_f, gy_f, rad_f, rgba in glows:
        gx, gy = int(pw * gx_f), int(ph * gy_f)
        gr = int(min(pw, ph) * rad_f)
        gd.ellipse((gx - gr, gy - gr, gx + gr, gy + gr), fill=rgba)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(max(12, int(min(pw, ph) * 0.22))))
    panel.alpha_composite(glow_layer)

    # Flowing luminous glass silk wave arcs on right half
    rib_layer = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rib_layer, "RGBA")
    for k in range(5):
        off = k * 14
        p0 = (pw * 0.46 + off * 2, ph * (0.95 - k * 0.08))
        p1 = (pw * 0.66, ph * (0.15 + k * 0.10))
        p2 = (pw * 0.80, ph * (0.88 - k * 0.07))
        p3 = (pw * 1.04, ph * (0.18 + k * 0.09))
        pts = [(int(px), int(py)) for px, py in _cubic_bezier(p0, p1, p2, p3, steps=36)]
        col = rib1 if k % 2 == 0 else rib2
        rd.line(pts, fill=(*col, 72 - k * 9), width=max(2, int(pw * 0.008)))
    # Subtle orbital halo rings in upper right
    rcx, rcy = int(pw * 0.84), int(ph * 0.46)
    for mult, alpha in ((0.22, 65), (0.34, 42), (0.46, 26)):
        rr = int(ph * mult)
        rd.ellipse((rcx - rr, rcy - rr, rcx + rr, rcy + rr), outline=(255, 255, 255, alpha), width=max(2, _s(1.2)))
    panel.alpha_composite(rib_layer)

    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=_s(radius), fill=255)
    panel.putalpha(mask)
    canvas.alpha_composite(panel, (sx1, sy1))
    ImageDraw.Draw(canvas, "RGBA").rounded_rectangle((sx1, sy1, sx1 + pw, sy1 + ph), radius=_s(radius), outline=(148, 163, 184, 72), width=_s(1.3))


def draw_bt_activity_rings(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    cache_pct: int,
    streak_ratio: float,
    breadth_ratio: float,
) -> None:
    """14. Apple Watch Style Triple Concentric Glow Activity Rings (auto-scaled inner hole)."""
    thick = max(6.5, radius * 0.145)
    step = thick + max(3.5, radius * 0.055)
    rings = [
        (radius, thick, max(0.06, min(1.0, cache_pct / 100.0)), BT_EMERALD, (209, 250, 229)),
        (radius - step, thick, max(0.06, min(1.0, streak_ratio)), BT_BLUE, (219, 234, 254)),
        (radius - 2 * step, thick, max(0.06, min(1.0, breadth_ratio)), BT_INDIGO, (224, 231, 255)),
    ]
    draw = ImageDraw.Draw(canvas, "RGBA")
    for r, t, frac, col, track in rings:
        if r <= t:
            continue
        draw.arc((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), 0, 360, fill=(*track, 255), width=_s(t))
        sweep = max(10.0, 354.0 * frac)
        draw.arc((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), -90, -90 + sweep, fill=(*col, 255), width=_s(t))
        for deg in (-90.0, -90.0 + sweep):
            rad = math.radians(deg)
            ex = cx + math.cos(rad) * (r - t / 2)
            ey = cy + math.sin(rad) * (r - t / 2)
            cr = t / 2 - 0.4
            draw.ellipse((_s(ex - cr), _s(ey - cr), _s(ex + cr), _s(ey + cr)), fill=(*col, 255))

    _text(draw, cx, cy - radius * 0.08, f"{cache_pct}%", int(max(14, radius * 0.27)), BT_INK, style="display", bold=True, anchor="mm")
    _text(draw, cx, cy + radius * 0.18, "三环", int(max(11, radius * 0.16)), BT_EMERALD, style="sans", bold=True, anchor="mm")


def draw_bt_radial_halo_clock(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    hourly: list[int],
    peak_hour: int,
) -> None:
    """15. Frosted-Glass 24H Radial Halo Clock."""
    vals = (hourly + [0] * 24)[:24]
    peak = max(vals) if any(vals) else 1
    r_in = radius * 0.44
    r_max = radius * 0.94
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.ellipse((_s(cx - r_in + 4), _s(cy - r_in + 4), _s(cx + r_in - 4), _s(cy + r_in - 4)), fill=(248, 250, 252, 255), outline=(226, 232, 240, 255), width=_s(1.5))
    for h, v in enumerate(vals):
        ang = math.radians(-90 + h * 15)
        r_out = r_in + (r_max - r_in) * (0.16 + 0.84 * (v / peak)) if v > 0 else r_in + 5
        is_pk = h == peak_hour and v > 0
        if is_pk:
            col = BT_BLUE
        elif 18 <= h <= 23:
            col = BT_INDIGO
        elif 6 <= h <= 17:
            col = BT_CYAN
        else:
            col = BT_EMERALD
        x0, y0 = cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in
        x1, y1 = cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out
        w_px = 6.5 if is_pk else 4.2
        draw.line((_s(x0), _s(y0), _s(x1), _s(y1)), fill=(*col, 255 if is_pk else 195), width=_s(w_px))
        cr = w_px / 2
        draw.ellipse((_s(x1 - cr), _s(y1 - cr), _s(x1 + cr), _s(y1 + cr)), fill=(*col, 255 if is_pk else 210))

    _text(draw, cx, cy - radius * 0.09, f"{peak_hour:02d}:00", int(max(15, radius * 0.25)), BT_INK, style="display", bold=True, anchor="mm")
    _text(draw, cx, cy + radius * 0.18, "专注高峰", int(max(11, radius * 0.14)), BT_BLUE, style="sans", bold=True, anchor="mm")
    tick_sz = int(max(11, radius * 0.14))
    for hr, lbl in ((0, "00"), (6, "06"), (12, "12"), (18, "18")):
        ang = math.radians(-90 + hr * 15)
        _text(draw, cx + math.cos(ang) * (radius + tick_sz * 0.8), cy + math.sin(ang) * (radius + tick_sz * 0.8), lbl, tick_sz, BT_MUTED, style="mono", bold=True, anchor="mm")


def draw_bt_token_flow_ribbon(
    canvas: Image.Image,
    x: float,
    y: float,
    w: float,
    h: float,
    input_tok: int,
    cached_tok: int,
    output_tok: int,
    reason_tok: int,
) -> None:
    """16. Smooth Cubic-Bezier Fan-Out Translucent Token Flow Sankey Ribbon."""
    tot = max(1, input_tok + cached_tok + output_tok + reason_tok)
    parts = [
        ("缓存", cached_tok, BT_EMERALD),
        ("输入", input_tok, BT_BLUE),
        ("输出", output_tok, BT_INDIGO),
        ("推理", reason_tok, BT_CORAL),
    ]
    lbl_sz = 18 if h >= 180 else 11
    right_pad = 212 if h >= 180 else 134
    left_x = x + 10
    right_x = x + w - right_pad
    top_y, bot_y = y + 14, y + h - 14
    span_h = max(20.0, bot_y - top_y)
    mid_y = (top_y + bot_y) / 2
    trunk_h = min(span_h * 0.50, 68.0)

    def _ribbons(od) -> None:
        od.rounded_rectangle((_s(left_x), _s(mid_y - trunk_h / 2), _s(left_x + 14), _s(mid_y + trunk_h / 2)), radius=_s(7), fill=(*BT_INK, 230))
        row_h = span_h / 4
        for idx, (_, val, col) in enumerate(parts):
            frac = val / tot
            sy_mid = (mid_y - trunk_h * 0.34) + idx * (trunk_h * 0.68 / 3)
            ty_mid = top_y + (idx + 0.5) * row_h
            thick = max(6.0, min(24.0, 6.0 + 20.0 * frac))
            p0 = (left_x + 14, sy_mid)
            p1 = (left_x + (right_x - left_x) * 0.46, sy_mid)
            p2 = (left_x + (right_x - left_x) * 0.54, ty_mid)
            p3 = (right_x - 8, ty_mid)
            pts = _cubic_bezier(p0, p1, p2, p3, steps=26)
            top_edge = [(_s(px), _s(py - thick / 2)) for px, py in pts]
            bot_edge = [(_s(px), _s(py + thick / 2)) for px, py in reversed(pts)]
            od.polygon(top_edge + bot_edge, fill=(*col, 115))
            od.line([(_s(px), _s(py)) for px, py in pts], fill=(*col, 240), width=_s(2.4))
            od.rounded_rectangle((_s(right_x - 8), _s(ty_mid - thick / 2), _s(right_x), _s(ty_mid + thick / 2)), radius=_s(4), fill=(*col, 255))

    _overlay(canvas, _ribbons, box=(x, y, x + w, y + h))
    draw = ImageDraw.Draw(canvas, "RGBA")
    row_h = span_h / 4
    for idx, (lbl, val, col) in enumerate(parts):
        ty_mid = top_y + (idx + 0.5) * row_h
        pct = int(round(100 * val / tot))
        _text(draw, right_x + 10, ty_mid, f"{lbl} {pct}%", lbl_sz, BT_INK, style="sans", bold=True, anchor="lm")
        _text(draw, x + w - 2, ty_mid, _fmt(val), lbl_sz, col, style="mono", bold=True, anchor="rm")


def draw_bt_bubble_cluster(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    agents: list[dict[str, Any]],
) -> None:
    """17. Apple Health / Music Style Glossy Proportional Bubble Cluster."""
    if not agents:
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.ellipse((_s(cx - 28), _s(cy - 28), _s(cx + 28), _s(cy + 28)), fill=(226, 232, 240, 255))
        _text(draw, cx, cy, "暂无", 12, BT_MUTED, style="sans", anchor="mm")
        return

    cols = [BT_BLUE, BT_INDIGO, BT_EMERALD, BT_CORAL, BT_CYAN]
    top5 = agents[:5]
    tot_s = sum(a["sessions"] for a in top5) or 1
    # Curated packed bubble positions relative to center
    layouts = [
        (-0.22, -0.04, 0.42),
        (0.38, -0.26, 0.28),
        (0.42, 0.28, 0.24),
        (-0.04, 0.52, 0.20),
        (-0.56, 0.40, 0.17),
    ]
    for i, item in enumerate(top5):
        ox, oy, rf = layouts[i]
        bx, by = cx + ox * radius, cy + oy * radius
        br = max(14.0, rf * radius)
        col = cols[i % len(cols)]
        pct = int(round(100 * item["sessions"] / tot_s))

        def _bubble(od, x0=bx, y0=by, r0=br, c0=col) -> None:
            od.ellipse((_s(x0 - r0), _s(y0 - r0), _s(x0 + r0), _s(y0 + r0)), fill=(*c0, 238))
            hr = r0 * 0.42
            od.ellipse((_s(x0 - r0 * 0.62), _s(y0 - r0 * 0.74), _s(x0 - r0 * 0.62 + hr * 1.4), _s(y0 - r0 * 0.74 + hr * 0.85)), fill=(255, 255, 255, 42))

        _overlay(canvas, _bubble, box=(bx - br - 2, by - br - 2, bx + br + 2, by + br + 2))
        draw = ImageDraw.Draw(canvas, "RGBA")
        if br >= 26:
            short_n = item["agent"].split()[0] if len(item["agent"]) > 8 else item["agent"]
            n_sz = int(max(11, min(20, br * 0.34)))
            p_sz = int(max(11, min(19, br * 0.32)))
            _text(draw, bx, by - n_sz * 0.48, _fit(short_n, n_sz, br * 1.75, bold=True), n_sz, BT_WHITE, style="sans", bold=True, anchor="mm")
            _text(draw, bx, by + p_sz * 0.58, f"{pct}%", p_sz, (224, 242, 254), style="mono", bold=True, anchor="mm")
        else:
            _text(draw, bx, by, f"{pct}%", int(max(10, min(16, br * 0.52))), BT_WHITE, style="mono", bold=True, anchor="mm")


def draw_bt_holo_rank_badge(
    canvas: Image.Image,
    x: float,
    y: float,
    w: float,
    h: float,
    rank_code: str,
    rank_title: str,
    avg_score: int,
) -> None:
    """18. Holographic Iridescent Glass Rank Medallion (cleanly clipped inside rounded mask)."""
    pw, ph = max(4, _s(w)), max(4, _s(h))
    sx, sy = _s(x), _s(y)
    tile = Image.new("RGBA", (pw, ph), (15, 23, 42, 245))
    glow = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow, "RGBA")
    gd.polygon([(int(pw * 0.12), 0), (int(pw * 0.56), 0), (int(pw * 0.22), ph), (0, ph)], fill=(255, 255, 255, 26))
    gd.ellipse((int(pw * 0.42), -int(ph * 0.25), int(pw * 1.12), int(ph * 0.65)), fill=(56, 189, 248, 82))
    gd.ellipse((-int(pw * 0.20), int(ph * 0.42), int(pw * 0.55), int(ph * 1.15)), fill=(167, 139, 250, 74))
    glow = glow.filter(ImageFilter.GaussianBlur(max(6, int(min(pw, ph) * 0.12))))
    tile.alpha_composite(glow)

    mask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=_s(22), fill=255)
    tile.putalpha(mask)
    canvas.alpha_composite(tile, (sx, sy))

    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rounded_rectangle((sx, sy, sx + pw, sy + ph), radius=_s(22), outline=(125, 211, 252, 175), width=_s(2))
    cx = x + w / 2
    top_sz = 16 if h >= 180 else 11
    sub_sz = 19 if h >= 180 else 13
    _text(draw, cx, y + 18, "全息战力评级", top_sz, (165, 180, 252), style="sans", bold=True, anchor="ma")
    _text(draw, cx, y + h * 0.47, rank_code, int(min(82, h * 0.38)), (167, 243, 208), style="display", bold=True, anchor="mm")
    _text(draw, cx, y + h - (48 if h >= 180 else 42), rank_title, sub_sz, BT_WHITE, style="sans", bold=True, anchor="ma")
    bx1, bx2 = x + 22, x + w - 22
    by = y + h - 18
    draw.rounded_rectangle((_s(bx1), _s(by), _s(bx2), _s(by + 6)), radius=_s(3), fill=(51, 65, 85, 220))
    draw.rounded_rectangle((_s(bx1), _s(by), _s(bx1 + (bx2 - bx1) * max(0.08, min(1.0, avg_score / 100.0))), _s(by + 6)), radius=_s(3), fill=(52, 211, 153, 255))


# ======================================================================
# Component Catalog Showcase Generator (3 Themes x 6 Diverse Components = 18)
# ======================================================================
def export_component_catalog(data: Mapping[str, Any], output_path: str | Path) -> Path:
    """Render a high-res gallery poster showcasing all 18 new visual components live on real data."""
    cw, ch = 1680, 1440
    canvas = Image.new("RGBA", (_s(cw), _s(ch)), (18, 20, 26, 255))
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, 44, 34, "智能体年鉴 · 18 款多形态艺术与数据视觉组件库", 28, (244, 246, 250), style="sans", bold=True)
    _text(draw, cw - 44, 42, "3 大美学体系 × 6 种异构组件 · 2× 超采样实时真数据渲染", 15, (148, 163, 184), style="sans", anchor="ra")

    row_specs = [
        ("瑞士印艺典藏画报（Editorial）", ED_PAPER, ED_INK, ED_MUTED),
        ("复古热敏分段票据（Receipt）", RC_PAPER, RC_INK, RC_MUTED),
        ("极简瓷光工作台（BentoLight）", (244, 247, 252), BT_INK, BT_MUTED),
    ]
    row_h = 408
    gap_y = 22
    col_w = (cw - 88 - 2 * 18) / 3
    tile_h = 172

    for r_idx, (title, bg_rgb, ink_rgb, muted_rgb) in enumerate(row_specs):
        ry = 98 + r_idx * (row_h + gap_y)
        draw.rounded_rectangle((_s(44), _s(ry), _s(cw - 44), _s(ry + row_h)), radius=_s(18), fill=(*bg_rgb, 255))
        _text(draw, 64, ry + 14, title, 16, ink_rgb, style="sans", bold=True)

        # 6 tiles in a 3 cols x 2 rows subgrid inside each style band
        for t_idx in range(6):
            tr, tc = divmod(t_idx, 3)
            tx = 64 + tc * ((cw - 128 - 2 * 16) / 3 + 16)
            tw = (cw - 128 - 2 * 16) / 3
            ty = ry + 46 + tr * (tile_h + 12)
            draw = ImageDraw.Draw(canvas, "RGBA")
            draw.rounded_rectangle((_s(tx), _s(ty), _s(tx + tw), _s(ty + tile_h)), radius=_s(12), fill=(255, 255, 255, 195 if r_idx != 2 else 255), outline=(204, 208, 214, 220), width=_s(1))

            if r_idx == 0:
                names = ["01 包豪斯几何分割丝带", "02 24H 极坐标玫瑰钟盘", "03 多智能体引力星轨图", "04 孔版锯齿朱红战力纹章", "05 蒙德里安 Token 比例色块", "06 瑞士精密游标连击尺"]
                _text(draw, tx + 14, ty + 10, names[t_idx], 12, ED_VERMILION if t_idx in (0, 3) else ED_INK, style="sans", bold=True)
                if t_idx == 0:
                    draw_ed_bauhaus_ribbon(draw, tx + 16, ty + 48, tw - 32, 34)
                    draw_ed_bauhaus_ribbon(draw, tx + 16, ty + 104, tw - 32, 24)
                elif t_idx == 1:
                    draw_ed_polar_clock_rose(canvas, tx + tw / 2, ty + 98, 56, data["hourly"], data["peak_hour"])
                elif t_idx == 2:
                    draw_ed_orbital_constellation(canvas, tx + tw / 2, ty + 96, 62, data["agents"])
                elif t_idx == 3:
                    draw_ed_wax_seal_crest(canvas, tx + tw / 2, ty + 98, 56, data["rank_code"], data["year"])
                elif t_idx == 4:
                    parts = [
                        ("缓存", data["cached_tokens"], ED_VERMILION),
                        ("输入", data["input_tokens"], ED_INK),
                        ("输出", data["output_tokens"], ED_COBALT),
                        ("推理", data["reasoning_tokens"], ED_FOREST),
                    ]
                    draw_ed_token_mosaic(draw, tx + 16, ty + 36, tw - 32, 120, parts)
                else:
                    draw_ed_streak_caliper(draw, tx + 16, ty + 36, tw - 32, 120, data["active_days"], data["longest_streak"] or data["active_days"], data["max_daily"])

            elif r_idx == 1:
                names = ["07 钞票级扭索防伪波纹带", "08 铜版 24H 星盘节律表", "09 IBM 复古穿孔月历卡", "10 国际航空波浪邮戳钢印", "11 可撕防伪数据矩阵副券", "12 活字铅排平台比例阵"]
                _text(draw, tx + 14, ty + 10, names[t_idx], 12, RC_RED if t_idx in (0, 4) else RC_INK, style="sans", bold=True)
                if t_idx == 0:
                    draw_rc_guilloche_band(canvas, tx + 16, ty + 48, tw - 32, 38)
                    draw_rc_guilloche_band(canvas, tx + 16, ty + 106, tw - 32, 32, ink_rgb=RC_BLUE, accent_rgb=RC_RED)
                elif t_idx == 1:
                    draw_rc_astrolabe_dial(canvas, tx + tw / 2, ty + 98, 56, data["hourly"], data["peak_hour"])
                elif t_idx == 2:
                    draw_rc_punch_card(draw, tx + 16, ty + 36, tw - 32, 120, data["monthly"])
                elif t_idx == 3:
                    draw_rc_postmark_stamp(canvas, tx + (tw - 260) / 2, ty + 42, data["year"], data["agent_count"], RC_BLUE)
                elif t_idx == 4:
                    draw_rc_archival_qr_stub(draw, tx + 16, ty + 44, tw - 32, 98, data["tokens"] + data["sessions"], f"ARC-{data['year']}-{data['sessions']:05d}", data["rank_code"])
                else:
                    draw_rc_letterpress_treemap(draw, tx + 16, ty + 36, tw - 32, 120, data["agents"])

            else:
                names = ["13 多色域极光毛玻璃主卡", "14 三环闭合极光进度环", "15 24H 极光径向光环钟", "16 贝塞尔柔光 Token 流向带", "17 瓷光立体引力气泡簇", "18 全息虹彩玻璃评级铭牌"]
                _text(draw, tx + 14, ty + 10, names[t_idx], 12, BT_BLUE if t_idx % 2 == 0 else BT_INDIGO, style="sans", bold=True)
                if t_idx == 0:
                    sub_w = (tw - 44) / 3
                    for vi, var in enumerate(("constellation", "chronometer", "nebula")):
                        draw_bt_aurora_panel(canvas, (tx + 14 + vi * (sub_w + 8), ty + 40, tx + 14 + vi * (sub_w + 8) + sub_w, ty + 154), variant=var, radius=14, shadow=False)
                elif t_idx == 1:
                    s_rat = (data["longest_streak"] or data["active_days"]) / max(1, data["active_days"])
                    b_rat = min(1.0, data["agent_count"] / 7.0)
                    draw_bt_activity_rings(canvas, tx + tw / 2, ty + 98, 56, data["cache_pct"], s_rat, b_rat)
                elif t_idx == 2:
                    draw_bt_radial_halo_clock(canvas, tx + tw / 2, ty + 98, 56, data["hourly"], data["peak_hour"])
                elif t_idx == 3:
                    draw_bt_token_flow_ribbon(canvas, tx + 14, ty + 34, tw - 28, 126, data["input_tokens"], data["cached_tokens"], data["output_tokens"], data["reasoning_tokens"])
                elif t_idx == 4:
                    draw_bt_bubble_cluster(canvas, tx + tw / 2, ty + 98, 60, data["agents"])
                else:
                    draw_bt_holo_rank_badge(canvas, tx + (tw - 190) / 2, ty + 34, 190, 126, data["rank_code"], data["rank_title"], data["radar_avg"])

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS).save(out, "PNG", optimize=True)
    return out
