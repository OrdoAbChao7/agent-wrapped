"""Local offline HTML + CSS + SVG high-craft share-card engine for Agent Wrapped.

Renders 3 distinct flagship aesthetics x 4 mobile-first 4:5 (1080x1350) cards with
Figma/Keynote/Print-grade micro-details that raw bitmap drawing cannot easily replicate:
  - True SVG `feTurbulence` film grain & cotton paper noise overlays
  - True `backdrop-filter: blur()` ceramic glassmorphism + 1px specular rim highlights
  - Iridescent holographic `conic-gradient` foil borders & floating die-cut stickers
  - Breaking-the-grid overlaps (washi masking tape, tilted rubber ink stamps,
    oversized bleeding numerals, boarding-pass tear notches, halftone dot screens)
  - Crisp inline SVG charts (24-week heatmap, smooth area+bar trend, 5-axis radar,
    polar nightingale rose / copperplate astrolabe / neon radial halo clocks,
    3D-shaded bubble cluster, cubic-bezier token flow sankey, triple glow rings,
    banknote guilloche waves, serrated wax seals, DataMatrix & barcodes)
  - Real social-currency highlights (estimated API savings from cache, deepest single
    session, latest night-owl timestamp, RPG level & EXP gauge)

100% local & offline (zero network requests). Exports crisp 2x-supersampled PNGs via
local Chromium/Edge (Playwright -> system Edge/Chrome CLI -> Pillow fallback), plus
a standalone interactive HTML viewer.
"""
from __future__ import annotations

from datetime import date, timedelta
import html
import math
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
from typing import Any, Mapping

from PIL import Image

from . import share_card_new as base
from . import share_card_series as pil_series

W, H = 1080, 1350
THEMES = pil_series.THEMES
PAGE_NAMES = pil_series.PAGE_NAMES
ASSET_DIR = base.ASSET_DIR
WEEKDAY_SHORT_ZH = ("一", "二", "三", "四", "五", "六", "日")


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _fmt(val: int | float, locale: str = "zh") -> str:
    return base._fmt_compact(val, locale=locale)


def _fmt_money(rmb: float, locale: str = "zh") -> str:
    if str(locale).lower().startswith("en"):
        usd = rmb / 7.2
        return f"${_fmt(usd, 'en')}"
    if rmb >= 10_000:
        return f"¥{_fmt(rmb, 'zh')}"
    return f"¥{int(round(rmb)):,}"


def _asset_uri(filename: str) -> str:
    path = ASSET_DIR / filename
    return path.resolve().as_uri() if path.exists() else ""


def _enrich_data(report: Mapping[str, Any]) -> dict[str, Any]:
    data = dict(pil_series._extract_deck_data(report))
    loc = data["locale"]

    # Blended frontier API cost estimate (transparently labeled as estimate on card):
    # fresh input $3/M, cached input $0.30/M, output & reasoning $15/M, USD->RMB x7.2
    in_t = int(data["input_tokens"] or 0)
    cache_t = int(data["cached_tokens"] or 0)
    out_t = int(data["output_tokens"] or 0)
    reason_t = int(data["reasoning_tokens"] or 0)
    usd_fresh = (in_t / 1e6) * 3.0
    usd_cached_actual = (cache_t / 1e6) * 0.30
    usd_cached_full = (cache_t / 1e6) * 3.0
    usd_out = ((out_t + reason_t) / 1e6) * 15.0

    rmb_saved = max(0.0, (usd_cached_full - usd_cached_actual) * 7.2)
    rmb_net = max(0.0, (usd_fresh + usd_cached_actual + usd_out) * 7.2)
    rmb_gross = rmb_net + rmb_saved

    data["est_saved_str"] = _fmt_money(rmb_saved, loc)
    data["est_net_str"] = _fmt_money(rmb_net, loc)
    data["est_gross_str"] = _fmt_money(rmb_gross, loc)

    data["max_tokens_session"] = int(report.get("max_tokens") or 0)
    data["max_tokens_agent"] = str(report.get("max_tokens_agent") or data["top_agent"])
    data["max_messages_session"] = int(report.get("max_messages_session") or 0)
    data["latest_night_time"] = str(report.get("latest_night_time") or "")
    data["rpg_level"] = min(99, max(1, int(round(data["radar_avg"] * 0.99)))) if data["sessions"] > 0 else 1

    # Upgrade badge #5/#6 with ultra-memorable real stats when present
    streak_n = data["longest_streak"] or data["active_days"]
    bdate_short = data["busiest_date"][5:] if len(data["busiest_date"]) >= 10 else (data["busiest_date"] or "—")
    badges = [
        ("crown", "王牌主力搭档", f"{data['top_agent']} · 占比 {data['top_agent_pct']}%"),
        ("bolt", "缓存节流大师", f"省 {_fmt(cache_t, loc)} · 约 {data['est_saved_str']}"),
        ("flame", "毅力连击记录", f"连续 {streak_n} 天不间断"),
        ("gear", "工具自动狂飙", f"场均 {data['tools_per_session']:.1f} 次执行"),
        (
            "trophy",
            "最深单次对话" if data["max_messages_session"] >= 30 else "单日峰值爆发",
            f"{data['max_messages_session']:,} 轮 · {_fmt(data['max_tokens_session'], loc)}"
            if data["max_messages_session"] >= 30
            else f"{bdate_short} · {data['max_daily']} 次",
        ),
        (
            "moon" if data["latest_night_time"] else "shield",
            "最晚守夜时刻" if data["latest_night_time"] else "本地零上传",
            f"凌晨 {data['latest_night_time']} 仍在协作" if data["latest_night_time"] else f"{data['agent_count']} 平台只读归档",
        ),
    ]
    data["rich_badges"] = badges
    return data


# ======================================================================
# Inline SVG Icon & Data-Art Builders
# ======================================================================
def _svg_icon(kind: str, size: int = 24, color: str = "currentColor") -> str:
    paths = {
        "crown": '<path d="M2 18h20l-2-10-5 4-3-6-3 6-5-4-2 10z"/><path d="M4 21h16"/>',
        "bolt": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
        "flame": '<path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.07-2.14-.22-4.05 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.15.43-2.29 1-3a2.5 2.5 0 0 0 2.5 2.5z"/>',
        "gear": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09c-.66 0-1.25.4-1.51 1z"/>',
        "clock": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
        "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/>',
        "moon": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
        "trophy": '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2z"/>',
        "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
        "sparkles": '<path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3z"/><path d="M5 3v4"/><path d="M3 5h4"/><path d="M19 17v4"/><path d="M17 19h4"/>',
        "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
        "wallet": '<rect x="2" y="5" width="20" height="14" rx="2"/><line x1="2" y1="10" x2="22" y2="10"/>',
        "code": '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
        "book": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    }
    body = paths.get(kind, paths["sparkles"])
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


def _svg_heatmap(daily_counts: Mapping[str, int], year: int, levels: list[str], label_color: str, *, radius: int = 4, glow_col: str = "") -> str:
    parsed: list[date] = []
    for ds in daily_counts:
        try:
            parsed.append(date.fromisoformat(ds))
        except ValueError:
            continue
    if parsed:
        max_d = max(parsed)
        recent_22 = [d for d in parsed if d >= max_d - timedelta(days=22 * 7)]
        n_weeks = 24 if len(recent_22) >= max(5, int(len(parsed) * 0.80)) else 32
        end_d = max_d + timedelta(days=(6 - max_d.weekday()))
        start_d = end_d - timedelta(days=n_weeks * 7 - 1)
    else:
        n_weeks = 24
        end_d = date(year, 12, 31)
        end_d = end_d + timedelta(days=(6 - end_d.weekday()))
        start_d = end_d - timedelta(days=n_weeks * 7 - 1)

    nz = sorted(v for v in daily_counts.values() if v > 0)
    q1 = nz[max(0, int(len(nz) * 0.25) - 1)] if nz else 1
    q2 = nz[max(0, int(len(nz) * 0.55) - 1)] if nz else 3
    q3 = nz[max(0, int(len(nz) * 0.82) - 1)] if nz else 6

    vw, vh = 940, 212
    left_m, top_m = 36, 28
    gap = 5 if n_weeks <= 24 else 4
    cell = min((vw - left_m - 6 - gap * (n_weeks - 1)) / n_weeks, (vh - top_m - 30 - gap * 6) / 7)
    gw = n_weeks * cell + (n_weeks - 1) * gap
    gh = 7 * cell + 6 * gap
    gx0 = left_m + (vw - left_m - gw) / 2
    gy0 = top_m

    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">']
    for r_idx, lbl in ((0, "一"), (2, "三"), (4, "五"), (6, "日")):
        ly = gy0 + r_idx * (cell + gap) + cell * 0.72
        parts.append(f'<text x="{gx0 - 10:.1f}" y="{ly:.1f}" text-anchor="end" font-size="14" font-weight="700" fill="{label_color}">{lbl}</text>')

    last_m, last_x = -1, -999.0
    for wk in range(n_weeks):
        wk_d = start_d + timedelta(days=wk * 7)
        cx = gx0 + wk * (cell + gap)
        if wk_d.month != last_m and (cx - last_x) >= 62:
            parts.append(f'<text x="{cx:.1f}" y="{gy0 - 10:.1f}" font-size="15" font-weight="700" fill="{label_color}">{wk_d.month}月</text>')
            last_m, last_x = wk_d.month, cx
        for dow in range(7):
            cd = wk_d + timedelta(days=dow)
            cnt = int(daily_counts.get(cd.isoformat(), 0) or 0)
            lv = 0 if cnt <= 0 else (1 if cnt <= q1 else (2 if cnt <= q2 else (3 if cnt <= q3 else 4)))
            cy = gy0 + dow * (cell + gap)
            extra = f' style="filter:drop-shadow(0 0 4px {glow_col})"' if (lv == 4 and glow_col) else ""
            parts.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="{radius}" fill="{levels[lv]}"{extra}/>')

    ly_bot = gy0 + gh + 22
    span_txt = f"活跃 {len(parsed)} 天 · 近 {n_weeks} 周日历热力" if parsed else "等待本地活跃记录"
    parts.append(f'<text x="{gx0:.1f}" y="{ly_bot:.1f}" font-size="14" font-weight="700" fill="{label_color}">{span_txt}</text>')
    lx_start = gx0 + gw - 134
    parts.append(f'<text x="{lx_start - 8:.1f}" y="{ly_bot:.1f}" text-anchor="end" font-size="14" font-weight="700" fill="{label_color}">低</text>')
    for i, col in enumerate(levels):
        parts.append(f'<rect x="{lx_start + i * 20:.1f}" y="{ly_bot - 13:.1f}" width="15" height="15" rx="3" fill="{col}"/>')
    parts.append(f'<text x="{lx_start + 106:.1f}" y="{ly_bot:.1f}" font-size="14" font-weight="700" fill="{label_color}">高</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_monthly_trend(monthly: list[int], peak_col: str, bar_col: str, line_col: str, text_col: str, *, radius: int = 5) -> str:
    vals = (monthly + [0] * 12)[:12]
    peak = max(vals) if any(vals) else 1
    vw, vh = 560, 210
    top_y, bot_y = 36, 174
    step = (vw - 20) / 12
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">',
        f'<defs><linearGradient id="area_{peak_col.strip("#")}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{line_col}" stop-opacity="0.26"/>'
        f'<stop offset="100%" stop-color="{line_col}" stop-opacity="0.01"/></linearGradient></defs>',
    ]
    for frac in (0.33, 0.66, 1.0):
        gy = bot_y - (bot_y - top_y) * frac
        parts.append(f'<line x1="10" y1="{gy:.1f}" x2="{vw - 10}" y2="{gy:.1f}" stroke="{text_col}" stroke-opacity="0.16" stroke-dasharray="4 4"/>')

    pts: list[tuple[float, float]] = []
    for i, v in enumerate(vals):
        x1 = 10 + i * step + 5
        bw = step - 10
        bh = max(7, (bot_y - top_y) * (v / peak)) if v > 0 else 4
        is_pk = v == peak and v > 0
        col = peak_col if is_pk else (bar_col if v > 0 else "rgba(148,163,184,0.22)")
        parts.append(f'<rect x="{x1:.1f}" y="{bot_y - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{radius}" fill="{col}"/>')
        cx = x1 + bw / 2
        pts.append((cx, bot_y - bh - 6))
        if is_pk:
            parts.append(f'<text x="{cx:.1f}" y="{bot_y - bh - 16:.1f}" text-anchor="middle" font-size="16" font-weight="800" fill="{peak_col}">{v}</text>')
        if (i + 1) in (1, 3, 5, 7, 9, 11, 12) or is_pk:
            parts.append(f'<text x="{cx:.1f}" y="{bot_y + 24:.1f}" text-anchor="middle" font-size="15" font-weight="700" fill="{peak_col if is_pk else text_col}">{i + 1}月</text>')

    poly_d = " ".join(f"{'M' if idx == 0 else 'L'}{px:.1f},{py:.1f}" for idx, (px, py) in enumerate(pts))
    area_d = f"{poly_d} L{pts[-1][0]:.1f},{bot_y} L{pts[0][0]:.1f},{bot_y} Z"
    parts.append(f'<path d="{area_d}" fill="url(#area_{peak_col.strip("#")})"/>')
    parts.append(f'<path d="{poly_d}" fill="none" stroke="{line_col}" stroke-width="2.8" stroke-linejoin="round"/>')
    for px, py in pts:
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.2" fill="#fff" stroke="{line_col}" stroke-width="2.4"/>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_weekday_bars(weekdays: list[int], peak_col: str, bar_col: str, text_col: str, *, radius: int = 5) -> str:
    vals = (weekdays + [0] * 7)[:7]
    peak = max(vals) if any(vals) else 1
    vw, vh = 320, 210
    top_y, bot_y = 38, 174
    step = (vw - 16) / 7
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">']
    for i, v in enumerate(vals):
        x1 = 8 + i * step + 5
        bw = step - 10
        bh = max(8, (bot_y - top_y) * (v / peak)) if v > 0 else 5
        is_pk = v == peak and v > 0
        col = peak_col if is_pk else (bar_col if v > 0 else "rgba(148,163,184,0.22)")
        parts.append(f'<rect x="{x1:.1f}" y="{bot_y - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{radius}" fill="{col}"/>')
        cx = x1 + bw / 2
        if is_pk:
            parts.append(f'<text x="{cx:.1f}" y="{bot_y - bh - 10:.1f}" text-anchor="middle" font-size="16" font-weight="800" fill="{peak_col}">{v}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{bot_y + 24:.1f}" text-anchor="middle" font-size="17" font-weight="800" fill="{peak_col if is_pk else text_col}">{WEEKDAY_SHORT_ZH[i]}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_radar(axes: list[tuple[str, int]], stroke: str, fill_a: str, fill_b: str, grid_col: str, label_col: str, score_col: str) -> str:
    vw, vh = 436, 396
    cx, cy, r = 218.0, 200.0, 98.0
    n = len(axes) or 5
    angles = [-math.pi / 2 + i * (2 * math.pi / n) for i in range(n)]
    gid = f"rad_{stroke.strip('#')}"
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">',
        f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{fill_a}" stop-opacity="0.44"/>'
        f'<stop offset="100%" stop-color="{fill_b}" stop-opacity="0.22"/></linearGradient></defs>',
    ]
    for ring in (0.25, 0.5, 0.75, 1.0):
        pts = " ".join(f"{cx + math.cos(a) * r * ring:.1f},{cy + math.sin(a) * r * ring:.1f}" for a in angles)
        dash = "" if ring == 1.0 else ' stroke-dasharray="4 4"'
        parts.append(f'<polygon points="{pts}" fill="none" stroke="{grid_col}" stroke-width="{1.6 if ring == 1.0 else 1.1}" stroke-opacity="{0.75 if ring == 1.0 else 0.45}"{dash}/>')
    for a in angles:
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + math.cos(a) * r:.1f}" y2="{cy + math.sin(a) * r:.1f}" stroke="{grid_col}" stroke-opacity="0.45" stroke-width="1.1"/>')

    vpts = [(cx + math.cos(a) * r * max(0.08, min(1.0, sc / 100.0)), cy + math.sin(a) * r * max(0.08, min(1.0, sc / 100.0))) for a, (_, sc) in zip(angles, axes)]
    poly_s = " ".join(f"{px:.1f},{py:.1f}" for px, py in vpts)
    parts.append(f'<polygon points="{poly_s}" fill="url(#{gid})" stroke="{stroke}" stroke-width="3.2" stroke-linejoin="round"/>')
    for px, py in vpts:
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5.5" fill="#fff" stroke="{stroke}" stroke-width="2.8"/>')

    # Clean non-clipping label positions inside 436x396 viewBox
    offsets = [(0, -34, "middle"), (12, -4, "start"), (8, 22, "middle"), (-8, 22, "middle"), (-12, -4, "end")]
    for i, (a, (lbl, sc)) in enumerate(zip(angles, axes)):
        ox, oy, anc = offsets[i % 5]
        lx = cx + math.cos(a) * (r + 14) + ox
        ly = cy + math.sin(a) * (r + 14) + oy
        parts.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anc}" font-size="17" font-weight="800" fill="{label_col}">{_esc(lbl)}</text>')
        parts.append(f'<text x="{lx:.1f}" y="{ly + 21:.1f}" text-anchor="{anc}" font-size="16" font-weight="800" fill="{score_col}">{sc}分</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_polar_clock(hourly: list[int], peak_hour: int, mode: str = "editorial") -> str:
    vals = (hourly + [0] * 24)[:24]
    peak = max(vals) if any(vals) else 1
    vw, vh = 280, 280
    cx, cy, r = 140.0, 140.0, 108.0
    r_in = 42.0
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">']

    if mode == "editorial":
        for frac in (0.4, 0.65, 0.88, 1.0):
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * frac:.1f}" fill="none" stroke="#C8C2B6" stroke-width="1.1"/>')
        for h, v in enumerate(vals):
            a0 = math.radians(-90 + h * 15 - 6.3)
            a1 = math.radians(-90 + h * 15 + 6.3)
            ro = r_in + (r * 0.96 - r_in) * (0.16 + 0.84 * (v / peak)) if v > 0 else r_in + 5
            col = "#D94A27" if (h == peak_hour and v > 0) else ("#224E9C" if 18 <= h <= 23 else ("#B68434" if 6 <= h <= 17 else "#222220"))
            x1, y1 = cx + math.cos(a0) * ro, cy + math.sin(a0) * ro
            x2, y2 = cx + math.cos(a1) * ro, cy + math.sin(a1) * ro
            parts.append(f'<path d="M{cx},{cy} L{x1:.1f},{y1:.1f} A{ro:.1f},{ro:.1f} 0 0,1 {x2:.1f},{y2:.1f} Z" fill="{col}" fill-opacity="{0.95 if h == peak_hour else 0.78}"/>')
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r_in}" fill="#F4F0E8" stroke="#161614" stroke-width="2"/>')
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="22" font-weight="900" fill="#161614">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 19}" text-anchor="middle" font-size="14" font-weight="800" fill="#D94A27">专注高峰</text>')
        tcol = "#58534A"
    elif mode == "receipt":
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#191917" stroke-width="2"/>')
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * 0.88:.1f}" fill="none" stroke="#9A948A" stroke-width="1" stroke-dasharray="2 3"/>')
        for i in range(48):
            a = math.radians(-90 + i * 7.5)
            ti = r * 0.88 if i % 2 == 0 else r * 0.93
            parts.append(f'<line x1="{cx + math.cos(a) * ti:.1f}" y1="{cy + math.sin(a) * ti:.1f}" x2="{cx + math.cos(a) * r:.1f}" y2="{cy + math.sin(a) * r:.1f}" stroke="#5C5850" stroke-width="1.2"/>')
        for h, v in enumerate(vals):
            a = math.radians(-90 + h * 15)
            ro = r_in + (r * 0.86 - r_in) * (0.16 + 0.84 * (v / peak)) if v > 0 else r_in + 5
            is_pk = h == peak_hour and v > 0
            col = "#BA322A" if is_pk else ("#224C86" if 18 <= h <= 23 else "#191917")
            parts.append(f'<line x1="{cx + math.cos(a) * r_in:.1f}" y1="{cy + math.sin(a) * r_in:.1f}" x2="{cx + math.cos(a) * ro:.1f}" y2="{cy + math.sin(a) * ro:.1f}" stroke="{col}" stroke-width="{4.4 if is_pk else 2.5}" stroke-linecap="round"/>')
            if is_pk:
                parts.append(f'<circle cx="{cx + math.cos(a) * ro:.1f}" cy="{cy + math.sin(a) * ro:.1f}" r="5.5" fill="#BA322A"/>')
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r_in}" fill="#FCFAF5" stroke="#191917" stroke-width="1.8"/>')
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="22" font-weight="900" fill="#BA322A">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 19}" text-anchor="middle" font-size="13" font-weight="800" fill="#5C5850">铜版星盘</text>')
        tcol = "#5C5850"
    elif mode == "terminal":
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#1E3A2F" stroke-width="1.6"/>')
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * 0.72:.1f}" fill="none" stroke="#1E3A2F" stroke-width="1" stroke-dasharray="3 4"/>')
        parts.append(f'<line x1="{cx - r}" y1="{cy}" x2="{cx + r}" y2="{cy}" stroke="#1B2B38" stroke-width="1"/>')
        parts.append(f'<line x1="{cx}" y1="{cy - r}" x2="{cx}" y2="{cy + r}" stroke="#1B2B38" stroke-width="1"/>')
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r_in - 2}" fill="#091018" stroke="#3FB950" stroke-width="1.8"/>')
        for h, v in enumerate(vals):
            a = math.radians(-90 + h * 15)
            ro = r_in + 4 + (r - r_in - 4) * (0.18 + 0.82 * (v / peak)) if v > 0 else r_in + 7
            is_pk = h == peak_hour and v > 0
            col = "#39FF14" if is_pk else ("#38BDF8" if 18 <= h <= 23 else ("#3FB950" if 6 <= h <= 17 else "#C084FC"))
            glow = ' style="filter:drop-shadow(0 0 6px #39FF14)"' if is_pk else ""
            parts.append(f'<line x1="{cx + math.cos(a) * (r_in + 4):.1f}" y1="{cy + math.sin(a) * (r_in + 4):.1f}" x2="{cx + math.cos(a) * ro:.1f}" y2="{cy + math.sin(a) * ro:.1f}" stroke="{col}" stroke-width="{6.5 if is_pk else 4.2}" stroke-linecap="round" stroke-opacity="{1.0 if is_pk else 0.80}"{glow}/>')
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="22" font-weight="900" fill="#39FF14">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 19}" text-anchor="middle" font-size="13" font-weight="800" fill="#38BDF8">峰值波峰</text>')
        tcol = "#8B949E"
    else:
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r_in - 2}" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="2"/>')
        for h, v in enumerate(vals):
            a = math.radians(-90 + h * 15)
            ro = r_in + 4 + (r - r_in - 4) * (0.18 + 0.82 * (v / peak)) if v > 0 else r_in + 8
            is_pk = h == peak_hour and v > 0
            col = "#2563EB" if is_pk else ("#4F46E5" if 18 <= h <= 23 else ("#0EA5E9" if 6 <= h <= 17 else "#10B981"))
            glow = ' style="filter:drop-shadow(0 0 5px #2563EB)"' if is_pk else ""
            parts.append(f'<line x1="{cx + math.cos(a) * (r_in + 4):.1f}" y1="{cy + math.sin(a) * (r_in + 4):.1f}" x2="{cx + math.cos(a) * ro:.1f}" y2="{cy + math.sin(a) * ro:.1f}" stroke="{col}" stroke-width="{7.2 if is_pk else 4.8}" stroke-linecap="round" stroke-opacity="{1.0 if is_pk else 0.82}"{glow}/>')
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="23" font-weight="900" fill="#0F172A">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 19}" text-anchor="middle" font-size="13" font-weight="800" fill="#2563EB">极光高峰</text>')
        tcol = "#64748B"

    for hr, lbl in ((0, "00"), (6, "06"), (12, "12"), (18, "18")):
        a = math.radians(-90 + hr * 15)
        parts.append(f'<text x="{cx + math.cos(a) * (r + 18):.1f}" y="{cy + math.sin(a) * (r + 18) + 5:.1f}" text-anchor="middle" font-size="15" font-weight="800" fill="{tcol}">{lbl}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_orbital_constellation(agents: list[dict[str, Any]], loc: str) -> str:
    vw, vh = 240, 224
    cx, cy, r = 120.0, 112.0, 92.0
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">',
        f'<line x1="12" y1="{cy}" x2="{vw - 12}" y2="{cy}" stroke="#C8C2B6" stroke-width="1"/>',
        f'<line x1="{cx}" y1="10" x2="{cx}" y2="{vh - 10}" stroke="#C8C2B6" stroke-width="1"/>',
    ]
    for frac in (0.48, 0.74, 0.96):
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * frac:.1f}" fill="none" stroke="#A69F93" stroke-width="1" stroke-dasharray="3 3"/>')
    if agents:
        cols = ["#D94A27", "#224E9C", "#226E4C", "#B68434", "#181816"]
        sats = agents[1:5]
        orbs = [(0.62, -32), (0.76, 40), (0.78, 142), (0.66, 214)]
        for i, item in enumerate(sats):
            of, deg = orbs[i]
            ang = math.radians(deg)
            sx, sy = cx + math.cos(ang) * r * of, cy + math.sin(ang) * r * of
            col = cols[i + 1]
            parts.append(f'<line x1="{cx}" y1="{cy}" x2="{sx:.1f}" y2="{sy:.1f}" stroke="{col}" stroke-width="1.6" stroke-opacity="0.65"/>')
            parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="14" fill="{col}" stroke="#F4F0E8" stroke-width="2.4"/>')
            parts.append(f'<text x="{sx:.1f}" y="{sy + 5:.1f}" text-anchor="middle" font-size="13" font-weight="800" fill="#F4F0E8">{i + 2}</text>')
            ly = sy + 27 if sy >= cy else sy - 19
            parts.append(f'<text x="{sx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="13" font-weight="800" fill="#161614">{_esc(item["agent"][:10])}</text>')
        top = agents[0]
        short = top["agent"].split()[0] if len(top["agent"]) > 8 else top["agent"]
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="33" fill="#D94A27" stroke="#161614" stroke-width="2.6"/>')
        parts.append(f'<text x="{cx}" y="{cy - 3}" text-anchor="middle" font-size="14" font-weight="900" fill="#F6F1E8">{_esc(short)}</text>')
        parts.append(f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="13" font-weight="800" fill="#FCE0D4">{_esc(_fmt(top["tokens"], loc))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_bubble_cluster(agents: list[dict[str, Any]], loc: str) -> str:
    vw, vh = 360, 350
    cx, cy = 178.0, 174.0
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg"><defs>']
    grads = [
        ("b0", "#60A5FA", "#2563EB", "#1D4ED8"),
        ("b1", "#818CF8", "#4F46E5", "#3730A3"),
        ("b2", "#34D399", "#059669", "#047857"),
        ("b3", "#FB923C", "#EA580C", "#C2410C"),
        ("b4", "#38BDF8", "#0284C7", "#0369A1"),
    ]
    for gid, c1, c2, c3 in grads:
        parts.append(f'<radialGradient id="{gid}" cx="32%" cy="28%" r="72%"><stop offset="0%" stop-color="{c1}"/><stop offset="58%" stop-color="{c2}"/><stop offset="100%" stop-color="{c3}"/></radialGradient>')
    parts.append("</defs>")
    top5 = agents[:5]
    tot_s = sum(a["sessions"] for a in top5) or 1
    layouts = [(-38, -10, 74), (66, -54, 48), (74, 44, 42), (-6, 86, 35), (-96, 66, 30)]
    for i, item in enumerate(top5):
        ox, oy, br = layouts[i]
        bx, by = cx + ox, cy + oy
        pct = int(round(100 * item["sessions"] / tot_s))
        short = item["agent"].split()[0] if len(item["agent"]) > 9 else item["agent"]
        parts.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{br}" fill="url(#b{i})" style="filter:drop-shadow(0 10px 16px rgba(15,23,42,0.18))"/>')
        parts.append(f'<ellipse cx="{bx - br * 0.25:.1f}" cy="{by - br * 0.45:.1f}" rx="{br * 0.42:.1f}" ry="{br * 0.20:.1f}" fill="#fff" fill-opacity="0.22" transform="rotate(-22 {bx - br * 0.25:.1f} {by - br * 0.45:.1f})"/>')
        if br >= 40:
            parts.append(f'<text x="{bx:.1f}" y="{by - 4:.1f}" text-anchor="middle" font-size="{20 if br > 60 else 15}" font-weight="800" fill="#fff">{_esc(short)}</text>')
            parts.append(f'<text x="{bx:.1f}" y="{by + (20 if br > 60 else 16):.1f}" text-anchor="middle" font-size="{19 if br > 60 else 15}" font-weight="800" fill="#E0F2FE">{pct}%</text>')
        else:
            parts.append(f'<text x="{bx:.1f}" y="{by + 6:.1f}" text-anchor="middle" font-size="15" font-weight="800" fill="#fff">{pct}%</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_token_sankey(in_t: int, cache_t: int, out_t: int, reason_t: int, loc: str) -> str:
    tot = max(1, in_t + cache_t + out_t + reason_t)
    rows = [
        ("缓存", cache_t, "#059669", "#34D399"),
        ("输入", in_t, "#2563EB", "#60A5FA"),
        ("输出", out_t, "#4F46E5", "#818CF8"),
        ("推理", reason_t, "#EA580C", "#FB923C"),
    ]
    vw, vh = 490, 240
    lx, rx = 18.0, 266.0
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg"><defs>']
    for i, (_, _, c1, c2) in enumerate(rows):
        parts.append(f'<linearGradient id="sk{i}" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="{c1}" stop-opacity="0.32"/><stop offset="100%" stop-color="{c2}" stop-opacity="0.72"/></linearGradient>')
    parts.append("</defs>")
    parts.append(f'<rect x="{lx - 10}" y="82" width="14" height="76" rx="7" fill="#0F172A"/>')
    for i, (lbl, val, c1, _) in enumerate(rows):
        frac = val / tot
        pct = int(round(100 * frac))
        sy = 92.0 + i * 18.0
        ty = 30.0 + i * 60.0
        thick = max(8.0, min(26.0, 8.0 + 20.0 * frac))
        mx1, mx2 = lx + (rx - lx) * 0.46, lx + (rx - lx) * 0.54
        d = (
            f"M{lx + 4},{sy - thick / 2:.1f} C{mx1:.1f},{sy - thick / 2:.1f} {mx2:.1f},{ty - thick / 2:.1f} {rx - 8},{ty - thick / 2:.1f} "
            f"L{rx - 8},{ty + thick / 2:.1f} C{mx2:.1f},{ty + thick / 2:.1f} {mx1:.1f},{sy + thick / 2:.1f} {lx + 4},{sy + thick / 2:.1f} Z"
        )
        parts.append(f'<path d="{d}" fill="url(#sk{i})"/>')
        parts.append(f'<path d="M{lx + 4},{sy:.1f} C{mx1:.1f},{sy:.1f} {mx2:.1f},{ty:.1f} {rx - 8},{ty:.1f}" fill="none" stroke="{c1}" stroke-width="2.4"/>')
        parts.append(f'<rect x="{rx - 8}" y="{ty - thick / 2:.1f}" width="8" height="{thick:.1f}" rx="4" fill="{c1}"/>')
        parts.append(f'<text x="{rx + 12}" y="{ty + 6:.1f}" font-size="18" font-weight="800" fill="#0F172A">{lbl} {pct}%</text>')
        parts.append(f'<text x="{vw - 4}" y="{ty + 6:.1f}" text-anchor="end" font-size="19" font-weight="800" fill="{c1}">{_esc(_fmt(val, loc))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_activity_rings(cache_pct: int, streak_ratio: float, breadth_ratio: float) -> str:
    vw, vh = 176, 176
    cx, cy = 88.0, 88.0
    rings = [
        (74, 13, max(0.08, min(0.99, cache_pct / 100.0)), "#059669", "#D1FAE5"),
        (56, 13, max(0.08, min(0.99, streak_ratio)), "#2563EB", "#DBEAFE"),
        (38, 13, max(0.08, min(0.99, breadth_ratio)), "#4F46E5", "#E0E7FF"),
    ]
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">']
    for r, sw, frac, col, trk in rings:
        circ = 2 * math.pi * r
        dash = circ * frac
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{trk}" stroke-width="{sw}"/>')
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 {cx} {cy})" '
            f'style="filter:drop-shadow(0 0 4px {col}55)"/>'
        )
    parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="22" font-weight="900" fill="#0F172A">{cache_pct}%</text>')
    parts.append(f'<text x="{cx}" y="{cy + 16}" text-anchor="middle" font-size="13" font-weight="800" fill="#059669">三环</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_guilloche_band(ink: str = "#191917", accent: str = "#BA322A") -> str:
    vw, vh = 940, 32
    cy = vh / 2
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="{vh}" xmlns="http://www.w3.org/2000/svg">',
        f'<line x1="0" y1="1" x2="{vw}" y2="1" stroke="{ink}" stroke-opacity="0.7" stroke-width="1.2"/>',
        f'<line x1="0" y1="{vh - 1}" x2="{vw}" y2="{vh - 1}" stroke="{ink}" stroke-opacity="0.7" stroke-width="1.2"/>',
    ]
    waves = [(0.042, 0.0, 11.5, ink, 0.55), (0.042, math.pi, 11.5, ink, 0.55), (0.084, 1.0, 7.5, accent, 0.65), (0.021, 1.5, 9.5, ink, 0.35)]
    for freq, ph, amp, col, op in waves:
        d = " ".join(f"{'M' if i == 0 else 'L'}{i * 4},{cy + math.sin(i * 4 * freq + ph) * amp:.1f}" for i in range(vw // 4 + 1))
        parts.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-opacity="{op}" stroke-width="1.2"/>')
    for k in range(7):
        rx = (k + 0.5) * (vw / 7)
        parts.append(f'<circle cx="{rx:.1f}" cy="{cy}" r="9" fill="#FCFAF5" stroke="{ink}" stroke-width="1.2"/>')
        parts.append(f'<polygon points="{rx:.1f},{cy - 5.5} {rx + 5.5:.1f},{cy} {rx:.1f},{cy + 5.5} {rx - 5.5:.1f},{cy}" fill="{accent}"/>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_bauhaus_ribbon() -> str:
    vw, vh = 1008, 24
    cols = ["#D94A27", "#224E9C", "#B68434", "#226E4C", "#161614"]
    u = 28
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="{vh}" xmlns="http://www.w3.org/2000/svg">',
        f'<rect width="{vw}" height="{vh}" fill="#EAE4D8"/>',
        f'<line x1="0" y1="1" x2="{vw}" y2="1" stroke="#161614" stroke-width="1.4"/>',
        f'<line x1="0" y1="{vh - 1}" x2="{vw}" y2="{vh - 1}" stroke="#161614" stroke-width="1.4"/>',
    ]
    for i in range(vw // u):
        x = i * u
        col = cols[i % len(cols)]
        k = i % 6
        if k == 0:
            parts.append(f'<path d="M{x + 3},{vh - 3} A11,11 0 0,1 {x + u - 3},{vh - 3} Z" fill="{col}"/>')
        elif k == 1:
            parts.append(f'<polygon points="{x + 3},{vh - 3} {x + u / 2},{3} {x + u - 3},{vh - 3}" fill="{col}"/>')
        elif k == 2:
            parts.append(f'<circle cx="{x + u / 2}" cy="{vh / 2}" r="8" fill="none" stroke="#161614" stroke-width="1.6"/><circle cx="{x + u / 2}" cy="{vh / 2}" r="3" fill="#D94A27"/>')
        elif k == 3:
            parts.append(f'<path d="M{x + 4},{vh - 3} L{x + 11},3 M{x + 11},{vh - 3} L{x + 18},3 M{x + 18},{vh - 3} L{x + 25},3" stroke="{col}" stroke-width="1.6"/>')
        elif k == 4:
            parts.append(f'<rect x="{x + 5}" y="4" width="{u - 10}" height="{vh - 8}" fill="{col}"/>')
        else:
            parts.append(f'<line x1="{x + u / 2}" y1="3" x2="{x + u / 2}" y2="{vh - 3}" stroke="#161614" stroke-width="1.4"/><line x1="{x + 4}" y1="{vh / 2}" x2="{x + u - 4}" y2="{vh / 2}" stroke="#161614" stroke-width="1.4"/>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_wax_seal(rank_code: str, year: int) -> str:
    cx, cy, r = 82.0, 82.0, 74.0
    pts = []
    for i in range(56):
        a = i * math.pi / 28
        rr = r if i % 2 == 0 else r * 0.90
        pts.append(f"{cx + math.cos(a) * rr:.1f},{cy + math.sin(a) * rr:.1f}")
    ticks = []
    for deg in range(0, 360, 18):
        rad = math.radians(deg)
        ticks.append(f'<line x1="{cx + math.cos(rad) * 48:.1f}" y1="{cy + math.sin(rad) * 48:.1f}" x2="{cx + math.cos(rad) * 57:.1f}" y2="{cy + math.sin(rad) * 57:.1f}" stroke="#F6F1E8" stroke-opacity="0.6" stroke-width="1.2"/>')
    return (
        f'<svg viewBox="0 0 164 164" width="164" height="164" xmlns="http://www.w3.org/2000/svg" style="filter:drop-shadow(0 8px 14px rgba(156,42,18,0.34))">'
        f'<polygon points="{" ".join(pts)}" fill="#D94A27" stroke="#9C2A12" stroke-width="2"/>'
        f'<circle cx="{cx}" cy="{cy}" r="58" fill="none" stroke="#F6F1E8" stroke-width="2"/>'
        f'<circle cx="{cx}" cy="{cy}" r="48" fill="none" stroke="#F6F1E8" stroke-opacity="0.55" stroke-width="1"/>'
        + "".join(ticks)
        + f'<text x="{cx}" y="{cy - 24}" text-anchor="middle" font-size="13" font-weight="800" fill="#F6F1E8">年度战力</text>'
        f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="40" font-weight="900" fill="#F6F1E8">{_esc(rank_code)}</text>'
        f'<text x="{cx}" y="{cy + 36}" text-anchor="middle" font-size="12" font-weight="800" fill="#FCE0D4">{year} · 典藏</text></svg>'
    )


def _svg_postmark(year: int, agent_count: int) -> str:
    waves = []
    for row in range(5):
        wy = 20 + row * 15
        d = " ".join(f"{'M' if i == 0 else 'L'}{104 + i * 6},{wy + math.sin(i * 0.9) * 4.5:.1f}" for i in range(28))
        waves.append(f'<path d="{d}" fill="none" stroke="#224C86" stroke-opacity="0.72" stroke-width="1.8"/>')
    return (
        '<svg viewBox="0 0 274 104" width="274" height="104" xmlns="http://www.w3.org/2000/svg" style="transform:rotate(-6deg);opacity:0.86">'
        '<circle cx="52" cy="52" r="44" fill="none" stroke="#224C86" stroke-width="2.6"/>'
        '<circle cx="52" cy="52" r="36" fill="none" stroke="#224C86" stroke-opacity="0.6" stroke-width="1.2"/>'
        '<text x="52" y="37" text-anchor="middle" font-size="12" font-weight="800" fill="#224C86">本地核验</text>'
        f'<text x="52" y="59" text-anchor="middle" font-size="19" font-weight="900" fill="#224C86">{year}</text>'
        f'<text x="52" y="77" text-anchor="middle" font-size="11" font-weight="800" fill="#224C86">{agent_count:02d} 平台</text>'
        + "".join(waves)
        + "</svg>"
    )


def _svg_datamatrix(seed: int, size: int = 86, fill: str = "#191917") -> str:
    rnd = random.Random(seed + 997)
    cell = size / 11
    rects = []
    for r in range(11):
        for c in range(11):
            is_b = r == 10 or c == 0 or (r == 0 and c % 2 == 0) or (c == 10 and r % 2 == 0)
            if is_b or rnd.random() < 0.48:
                rects.append(f'<rect x="{c * cell:.1f}" y="{r * cell:.1f}" width="{cell - 0.4:.1f}" height="{cell - 0.4:.1f}" fill="{fill}"/>')
    return f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" xmlns="http://www.w3.org/2000/svg">{"".join(rects)}</svg>'


def _svg_barcode(seed: int, w: int = 840, h: int = 52) -> str:
    rnd = random.Random(seed + 2026)
    cx = 0
    bars = []
    while cx < w - 8:
        bw = rnd.choice([2, 3, 4, 6, 8])
        gap = rnd.choice([2, 3, 5, 6])
        if cx + bw <= w:
            bars.append(f'<rect x="{cx}" y="0" width="{bw}" height="{h}" fill="#191917"/>')
        cx += bw + gap
    return f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" xmlns="http://www.w3.org/2000/svg">{"".join(bars)}</svg>'


# ======================================================================
# Shared CSS & 3 Ultra-Detailed Theme Page Builders
# ======================================================================
BASE_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
:root {
  --font-sans: "Noto Sans SC", "Microsoft YaHei", "PingFang SC", "Segoe UI", system-ui, sans-serif;
  --font-serif: "Noto Serif SC", "Songti SC", "SimSun", Georgia, serif;
  --font-mono: "JetBrains Mono", "Cascadia Mono", "Consolas", "Microsoft YaHei", monospace;
}
body {
  background: #101218;
  font-family: var(--font-sans);
  -webkit-font-smoothing: antialiased;
  font-variant-numeric: tabular-nums;
}
.deck-stage { display: flex; flex-direction: column; gap: 36px; padding: 28px; align-items: flex-start; }
.theme-row { display: flex; flex-direction: column; gap: 28px; }
body.capture-mode .deck-stage { padding: 0; gap: 0; }
body.capture-mode .theme-row { gap: 0; }
.card {
  width: 1080px; height: 1350px; position: relative; overflow: hidden;
  flex: 0 0 1350px; user-select: none;
}
.card > :not(.grain-overlay):not(.ed-crop):not(.ed-sticker):not(.rc-tape):not(.bt-float-chip) { flex-shrink: 0; }
.grain-overlay {
  position: absolute; inset: 0; pointer-events: none; z-index: 40;
  opacity: 0.055; mix-blend-mode: overlay;
}
.tnum { font-variant-numeric: tabular-nums; }

/* ================= THEME 1: EDITORIAL ================= */
.card.ed {
  background-color: #F4F0E8;
  background-size: cover; background-position: center;
  color: #161614;
  padding: 28px 36px 26px;
  display: flex; flex-direction: column; gap: 14px;
}
.ed::before {
  content: ""; position: absolute; inset: 0; pointer-events: none;
  background: linear-gradient(rgba(244,240,232,0.28), rgba(244,240,232,0.34)),
              repeating-linear-gradient(90deg, rgba(22,22,20,0.03) 0 1px, transparent 1px 84px);
}
.ed > :not(.grain-overlay):not(.ed-crop):not(.ed-sticker) { position: relative; z-index: 2; }
.ed-crop { position: absolute; width: 18px; height: 18px; border-color: rgba(22,22,20,0.38); pointer-events: none; z-index: 15; }
.ed-crop.tl { top: 10px; left: 10px; border-top: 1.5px solid; border-left: 1.5px solid; }
.ed-crop.tr { top: 10px; right: 10px; border-top: 1.5px solid; border-right: 1.5px solid; }
.ed-crop.bl { bottom: 10px; left: 10px; border-bottom: 1.5px solid; border-left: 1.5px solid; }
.ed-crop.br { bottom: 10px; right: 10px; border-bottom: 1.5px solid; border-right: 1.5px solid; }
.ed-masthead {
  display: flex; align-items: center; justify-content: space-between;
  border-top: 3.5px solid #161614; border-bottom: 1.5px solid #C8C2B6;
  padding: 9px 0 8px;
}
.ed-brand { font-family: var(--font-serif); font-size: 23px; font-weight: 900; letter-spacing: 1px; display: flex; align-items: center; gap: 10px; }
.ed-cmyk { display: inline-flex; gap: 5px; }
.ed-cmyk i { display: inline-block; width: 11px; height: 11px; }
.ed-mid { font-size: 18px; font-weight: 700; color: #58534A; }
.ed-pg { font-size: 18px; font-weight: 800; color: #D94A27; }
.ed-hero {
  position: relative; background-color: #181816; background-size: cover; background-position: center;
  border: 2px solid #161614; color: #F6F1E8; overflow: hidden; flex-shrink: 0;
  box-shadow: 0 12px 28px rgba(22,22,20,0.18);
}
.ed-hero-scrim {
  position: absolute; inset: 0;
  background: linear-gradient(90deg, rgba(20,20,18,0.92) 0%, rgba(20,20,18,0.82) 52%, rgba(20,20,18,0.18) 88%, rgba(20,20,18,0.06) 100%);
}
.ed-hero-inner { position: relative; z-index: 2; padding: 22px 26px 0; }
.ed-watermark {
  position: absolute; right: 16px; bottom: -26px; font-size: 196px; font-weight: 900; line-height: 1;
  color: rgba(246,241,232,0.06); pointer-events: none; z-index: 1; font-family: var(--font-mono);
}
.ed-sticker {
  position: absolute; z-index: 20; padding: 8px 16px; font-size: 17px; font-weight: 900;
  border: 2px solid #161614; box-shadow: 4px 4px 0 #161614; letter-spacing: 0.4px;
}
.ed-panel {
  background: rgba(249,246,239,0.86); border: 1.5px solid #C8C2B6;
  position: relative;
}
.ed-panel.strong { border: 2px solid #161614; background: rgba(250,247,241,0.94); }
.ed-halftone {
  background-image: radial-gradient(rgba(22,22,20,0.14) 1.2px, transparent 1.2px);
  background-size: 7px 7px;
}
.ed-kpi-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 13px; }
.ed-kpi {
  background: rgba(249,246,239,0.90); border: 1.5px solid #C8C2B6;
  border-top: 6px solid var(--accent, #D94A27); padding: 15px 20px 14px;
  position: relative; overflow: hidden;
}
.ed-kpi-bgnum {
  position: absolute; right: 10px; bottom: -16px; font-size: 82px; font-weight: 900;
  color: rgba(22,22,20,0.045); font-family: var(--font-mono); pointer-events: none;
}
.ed-footer {
  margin-top: auto; border-top: 2.5px solid #161614; padding-top: 10px;
  display: flex; justify-content: space-between; align-items: center;
  font-size: 17px; font-weight: 700; color: #58534A;
}

/* ================= THEME 2: RECEIPT ================= */
.card.rc {
  background-color: #DED8CC; background-size: cover; background-position: center;
  padding: 24px 32px; display: flex; justify-content: center; align-items: stretch;
}
.rc-tape {
  position: absolute; width: 156px; height: 42px; z-index: 25;
  background: rgba(245, 238, 214, 0.72);
  border-left: 2px dashed rgba(180,168,136,0.55); border-right: 2px dashed rgba(180,168,136,0.55);
  box-shadow: 0 3px 10px rgba(24,18,12,0.14);
  backdrop-filter: blur(2px);
}
.rc-tape.tl { top: 10px; left: 46px; transform: rotate(-16deg); }
.rc-tape.tr { top: 12px; right: 44px; transform: rotate(14deg); }
.rc-slip {
  position: relative; width: 100%; height: 100%;
  background-color: #FCFAF5;
  background-image:
    radial-gradient(ellipse at 50% 0%, rgba(255,255,255,0.6), transparent 60%),
    linear-gradient(180deg, rgba(235,228,214,0.18) 0%, transparent 18%, transparent 48%, rgba(40,34,26,0.055) 50%, rgba(255,255,255,0.45) 51%, transparent 54%, transparent 100%);
  box-shadow: 0 22px 46px rgba(28,22,15,0.32), 0 4px 12px rgba(28,22,15,0.16);
  padding: 26px 34px 22px;
  display: flex; flex-direction: column; gap: 11px;
  color: #191917;
  clip-path: polygon(
    0% 8px, 1.5% 0%, 3% 8px, 4.5% 0%, 6% 8px, 7.5% 0%, 9% 8px, 10.5% 0%, 12% 8px, 13.5% 0%,
    15% 8px, 16.5% 0%, 18% 8px, 19.5% 0%, 21% 8px, 22.5% 0%, 24% 8px, 25.5% 0%, 27% 8px, 28.5% 0%,
    30% 8px, 31.5% 0%, 33% 8px, 34.5% 0%, 36% 8px, 37.5% 0%, 39% 8px, 40.5% 0%, 42% 8px, 43.5% 0%,
    45% 8px, 46.5% 0%, 48% 8px, 49.5% 0%, 51% 8px, 52.5% 0%, 54% 8px, 55.5% 0%, 57% 8px, 58.5% 0%,
    60% 8px, 61.5% 0%, 63% 8px, 64.5% 0%, 66% 8px, 67.5% 0%, 69% 8px, 70.5% 0%, 72% 8px, 73.5% 0%,
    75% 8px, 76.5% 0%, 78% 8px, 79.5% 0%, 81% 8px, 82.5% 0%, 84% 8px, 85.5% 0%, 87% 8px, 88.5% 0%,
    90% 8px, 91.5% 0%, 93% 8px, 94.5% 0%, 96% 8px, 97.5% 0%, 99% 8px, 100% 0%,
    100% calc(100% - 8px), 98.5% 100%, 97% calc(100% - 8px), 95.5% 100%, 94% calc(100% - 8px), 92.5% 100%,
    91% calc(100% - 8px), 89.5% 100%, 88% calc(100% - 8px), 86.5% 100%, 85% calc(100% - 8px), 83.5% 100%,
    82% calc(100% - 8px), 80.5% 100%, 79% calc(100% - 8px), 77.5% 100%, 76% calc(100% - 8px), 74.5% 100%,
    73% calc(100% - 8px), 71.5% 100%, 70% calc(100% - 8px), 68.5% 100%, 67% calc(100% - 8px), 65.5% 100%,
    64% calc(100% - 8px), 62.5% 100%, 61% calc(100% - 8px), 59.5% 100%, 58% calc(100% - 8px), 56.5% 100%,
    55% calc(100% - 8px), 53.5% 100%, 52% calc(100% - 8px), 50.5% 100%, 49% calc(100% - 8px), 47.5% 100%,
    46% calc(100% - 8px), 44.5% 100%, 43% calc(100% - 8px), 41.5% 100%, 40% calc(100% - 8px), 38.5% 100%,
    37% calc(100% - 8px), 35.5% 100%, 34% calc(100% - 8px), 32.5% 100%, 31% calc(100% - 8px), 29.5% 100%,
    28% calc(100% - 8px), 26.5% 100%, 25% calc(100% - 8px), 23.5% 100%, 22% calc(100% - 8px), 20.5% 100%,
    19% calc(100% - 8px), 17.5% 100%, 16% calc(100% - 8px), 14.5% 100%, 13% calc(100% - 8px), 11.5% 100%,
    10% calc(100% - 8px), 8.5% 100%, 7% calc(100% - 8px), 5.5% 100%, 4% calc(100% - 8px), 2.5% 100%,
    1% calc(100% - 8px), 0% 100%
  );
}
.rc-frieze {
  width: 100%; height: 34px; object-fit: cover; mix-blend-mode: multiply; opacity: 0.78;
}
.rc-dashed { border-top: 2px dashed #C8C1B4; width: 100%; margin: 2px 0; }
.rc-double { border-top: 2px solid #191917; border-bottom: 1px solid #191917; height: 5px; width: 100%; }
.rc-dot-row { display: flex; align-items: baseline; gap: 8px; font-size: 20px; font-weight: 700; }
.rc-dot-leader { flex: 1; border-bottom: 2px dotted #BEB6A8; margin-bottom: 4px; }
.rc-stamp {
  position: absolute; z-index: 18; padding: 8px 18px; border-radius: 8px;
  border: 3.5px solid #BA322A; color: #BA322A; text-align: center;
  box-shadow: inset 0 0 0 2px rgba(186,50,42,0.28);
  background: rgba(252,250,245,0.72);
}
.rc-stamp.blue { border-color: #224C86; color: #224C86; box-shadow: inset 0 0 0 2px rgba(34,76,134,0.25); }
.rc-footer {
  margin-top: auto; border-top: 2px dashed #C8C1B4; padding-top: 10px;
  display: flex; justify-content: space-between; font-size: 17px; font-weight: 800; color: #5C5850;
}

/* ================= THEME 3: BENTO LIGHT ================= */
.card.bt {
  background-color: #EEF2F8;
  background-size: cover; background-position: center;
  padding: 24px 32px 22px; display: flex; flex-direction: column; gap: 14px;
  color: #0F172A;
}
.bt::before {
  content: ""; position: absolute; inset: 0; pointer-events: none;
  background:
    radial-gradient(circle at 12% 8%, rgba(59,130,246,0.10), transparent 36%),
    radial-gradient(circle at 88% 92%, rgba(16,185,129,0.09), transparent 38%),
    linear-gradient(rgba(241,245,251,0.70), rgba(238,243,250,0.78)),
    radial-gradient(rgba(15,23,42,0.075) 1px, transparent 1px);
  background-size: 100% 100%, 100% 100%, 100% 100%, 20px 20px;
}
.bt > :not(.grain-overlay):not(.bt-float-chip) { position: relative; z-index: 2; }
.bt-header { display: flex; justify-content: space-between; align-items: center; }
.bt-pill-nav {
  display: flex; align-items: center; gap: 10px; padding: 7px 16px; border-radius: 99px;
  background: rgba(255,255,255,0.88); border: 1px solid rgba(203,213,225,0.9);
  box-shadow: 0 4px 12px rgba(15,23,42,0.06), inset 0 1px 0 #fff;
}
.bt-dot { width: 9px; height: 9px; border-radius: 50%; background: #CBD5E1; }
.bt-dot.on { background: #2563EB; box-shadow: 0 0 8px rgba(37,99,235,0.6); }
.bt-glass {
  background: rgba(255,255,255,0.84);
  backdrop-filter: blur(22px) saturate(160%);
  border: 1.5px solid rgba(255,255,255,0.92);
  border-radius: 26px;
  box-shadow: 0 12px 28px rgba(15,23,42,0.07), 0 1px 3px rgba(15,23,42,0.05), inset 0 1.5px 0 rgba(255,255,255,0.98);
  position: relative;
}
.bt-hero {
  border-radius: 30px; position: relative; overflow: hidden; color: #fff; flex-shrink: 0;
  box-shadow: 0 20px 44px rgba(15,23,42,0.28), inset 0 1px 0 rgba(255,255,255,0.28);
  border: 1.5px solid rgba(148,163,184,0.32);
}
.bt-hero.aurora-p1 {
  background-color: #0B1124; background-size: cover; background-position: center;
}
.bt-hero.aurora-p3 {
  background:
    radial-gradient(circle at 82% 26%, rgba(16,185,129,0.52), transparent 44%),
    radial-gradient(circle at 64% 88%, rgba(37,99,235,0.52), transparent 46%),
    radial-gradient(circle at 95% 82%, rgba(14,165,233,0.45), transparent 38%),
    linear-gradient(125deg, #091326 0%, #0D1B35 55%, #0A2438 100%);
}
.bt-hero.aurora-p4 {
  background:
    radial-gradient(circle at 80% 22%, rgba(139,92,246,0.55), transparent 44%),
    radial-gradient(circle at 92% 78%, rgba(245,158,11,0.38), transparent 42%),
    radial-gradient(circle at 58% 72%, rgba(59,130,246,0.42), transparent 42%),
    linear-gradient(125deg, #100E26 0%, #17153B 58%, #1C1A42 100%);
}
.bt-holo-wrap {
  padding: 2.5px; border-radius: 24px;
  background: conic-gradient(from 135deg, #38BDF8, #818CF8, #34D399, #FBBF24, #F472B6, #38BDF8);
  box-shadow: 0 12px 30px rgba(56,189,248,0.26);
}
.bt-holo-inner {
  background: linear-gradient(150deg, rgba(15,23,42,0.92), rgba(22,30,54,0.88));
  border-radius: 21.5px; padding: 16px 18px; text-align: center; height: 100%;
  display: flex; flex-direction: column; justify-content: space-between; position: relative; overflow: hidden;
}
.bt-holo-inner::before {
  content: ""; position: absolute; top: -40%; left: -30%; width: 70%; height: 180%;
  background: linear-gradient(105deg, transparent 30%, rgba(255,255,255,0.12) 50%, transparent 70%);
  transform: rotate(15deg); pointer-events: none;
}
.bt-float-chip {
  position: absolute; z-index: 20; padding: 8px 16px; border-radius: 99px;
  font-size: 16px; font-weight: 800; color: #fff;
  background: linear-gradient(135deg, #2563EB, #4F46E5);
  box-shadow: 0 10px 22px rgba(37,99,235,0.35), inset 0 1px 0 rgba(255,255,255,0.45);
  border: 1.5px solid rgba(255,255,255,0.55);
}
.bt-footer {
  margin-top: auto; display: flex; justify-content: space-between; align-items: center;
  font-size: 17px; font-weight: 700; color: #64748B; padding: 2px 4px 0;
}

/* ================= THEME 4: LINUX TERMINAL (GEEK CLI) ================= */
.card.tm {
  background:
    radial-gradient(circle at 15% 12%, rgba(57,255,20,0.09), transparent 42%),
    radial-gradient(circle at 86% 88%, rgba(56,189,248,0.10), transparent 45%),
    linear-gradient(160deg, #06090F 0%, #0A1018 55%, #070D14 100%);
  padding: 20px 24px; display: flex; flex-direction: column; color: #E6EDF3;
  font-family: var(--font-mono);
}
.card.tm::after {
  content: ""; position: absolute; inset: 0; pointer-events: none; z-index: 35;
  background: repeating-linear-gradient(0deg, rgba(255,255,255,0.024) 0 1px, transparent 1px 3px);
}
.tm-win {
  position: relative; z-index: 2; flex: 1; display: flex; flex-direction: column;
  background: rgba(13, 18, 26, 0.94);
  border: 1.5px solid #263549; border-radius: 14px; overflow: hidden;
  box-shadow: 0 24px 54px rgba(0,0,0,0.68), 0 0 0 1px rgba(57,255,20,0.08), inset 0 1px 0 rgba(255,255,255,0.07);
}
.tm-titlebar {
  height: 44px; background: #121A26; border-bottom: 1.5px solid #243245;
  padding: 0 18px; display: flex; align-items: center; justify-content: space-between; flex-shrink: 0;
}
.tm-dots { display: flex; gap: 8px; align-items: center; }
.tm-dots i { width: 13px; height: 13px; border-radius: 50%; display: inline-block; }
.tm-body {
  flex: 1; padding: 14px 20px 12px; display: flex; flex-direction: column; gap: 12px; overflow: hidden;
}
.tm-body > * { flex-shrink: 0; }
.tm-prompt {
  font-size: 18px; font-weight: 800; display: flex; align-items: center; gap: 8px;
  background: rgba(20, 29, 43, 0.85); border: 1px solid #223044; border-radius: 8px; padding: 8px 14px;
}
.tm-box {
  position: relative; background: rgba(16, 23, 34, 0.90);
  border: 1.5px solid #24354B; border-radius: 10px; padding: 14px 16px 12px;
}
.tm-box.glow-g { border-color: rgba(63,185,80,0.55); box-shadow: inset 0 0 24px rgba(57,255,20,0.05); }
.tm-box.glow-c { border-color: rgba(56,189,248,0.52); box-shadow: inset 0 0 24px rgba(56,189,248,0.05); }
.tm-box-tag {
  position: absolute; top: -11px; left: 14px; background: #0D121A; padding: 0 8px;
  font-size: 15px; font-weight: 800; color: #38BDF8; letter-spacing: 0.4px;
}
.tm-box-tag.g { color: #3FB950; }
.tm-box-tag.y { color: #FBBF24; }
.tm-box-tag.m { color: #C084FC; }
.tm-bar-track {
  height: 12px; background: #182332; border: 1px solid #25354A; border-radius: 3px; overflow: hidden;
}
.tm-statusbar {
  height: 38px; background: #0B111A; border-top: 1.5px solid #243245;
  display: flex; align-items: stretch; justify-content: space-between; font-size: 15px; font-weight: 800; flex-shrink: 0;
}
.tm-seg { display: flex; align-items: center; padding: 0 14px; gap: 8px; }
"""

GRAIN_SVG = (
    '<svg class="grain-overlay" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">'
    '<filter id="fg"><feTurbulence type="fractalNoise" baseFrequency="0.80" numOctaves="3" stitchTiles="stitch"/></filter>'
    '<rect width="100%" height="100%" filter="url(#fg)"/></svg>'
)


def _ed_masthead(data: Mapping[str, Any], page: int, tag: str) -> str:
    return (
        '<div class="ed-crop tl"></div><div class="ed-crop tr"></div><div class="ed-crop bl"></div><div class="ed-crop br"></div>'
        '<div class="ed-masthead">'
        '<div class="ed-brand">智能体年鉴 <span class="ed-cmyk"><i style="background:#161614"></i><i style="background:#D94A27"></i><i style="background:#224E9C"></i><i style="background:#226E4C"></i><i style="background:#B68434"></i></span></div>'
        f'<div class="ed-mid">{data["year"]} 年度档案 · {_esc(tag)}</div>'
        f'<div class="ed-pg tnum">FIG.0{page} · 第 0{page}/04 联</div>'
        '</div>'
    )


def _build_ed_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]
    bg_paper = _asset_uri("gflow_ed_paper_bg.jpg")
    hero1 = _asset_uri("scene_editorial_hero.jpg")
    hero3 = _asset_uri("scene_editorial_rhythm.jpg")
    hero4 = _asset_uri("scene_editorial_finale.jpg")
    motif1 = _asset_uri("motif_swiss_editorial.jpg")
    arsenal = _asset_uri("gflow_ed_arsenal_print.jpg")
    closing = _asset_uri("gflow_ed_closing_art.jpg")

    # ---- Editorial Page 01 ----
    kpis = [
        ("01", "总会话数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次深度协作", "#D94A27", "crown"),
        ("02", "消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条问答往返", "#161614", "layers"),
        ("03", "工具调用", f"{data['tool_calls']:,}", f"场均 {data['tools_per_session']:.1f} 次自动执行", "#224E9C", "terminal"),
        ("04", "活跃天数", f"{data['active_days']:,} 天", f"最长连续 {data['longest_streak'] or data['active_days']} 天不断档", "#226E4C", "flame"),
        ("05", "单日峰值", f"{data['max_daily']:,} 次", f"爆发日 {data['busiest_date'] or '—'}", "#B68434", "clock"),
        ("06", "主力搭档", _esc(data["top_agent"]), f"占比 {data['top_agent_pct']}% · 高峰 {data['peak_hour']:02d}:00", "#D94A27", "sparkles"),
    ]
    kpi_html = []
    for num, lbl, val, sub, col, ico in kpis:
        val_sz = "44px" if num == "06" else ("56px" if len(val) >= 7 else "62px")
        kpi_html.append(
            f'<div class="ed-kpi" style="--accent:{col}">'
            f'<div class="ed-kpi-bgnum">{num}</div>'
            f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">'
            f'<span style="font-size:19px;font-weight:800;color:#58534A">{num} · {lbl}</span>'
            f'<span style="display:inline-flex;padding:6px;background:rgba(22,22,20,0.06)">{_svg_icon(ico, 20, col)}</span></div>'
            f'<div class="tnum" style="font-size:{val_sz};font-weight:900;line-height:1.12;color:{col if num not in ("01","02") else "#161614"}">{val}</div>'
            f'<div style="margin-top:8px;font-size:17px;font-weight:700;color:#6E685E">{sub}</div>'
            '</div>'
        )
    tag_cols = [("#F6E2DB", "#D94A27"), ("#E0EAF8", "#224E9C"), ("#DEEFE7", "#226E4C"), ("#F4ECDA", "#9E6D1F"), ("#ECE8E0", "#161614"), ("#F6E2DB", "#D94A27")]
    tags_html = "".join(
        f'<span style="background:{bg};color:{fg};border:1.5px solid {fg};padding:7px 15px;font-size:18px;font-weight:800">{_esc(t)}</span>'
        for t, (bg, fg) in zip(data["tags"], tag_cols)
    )
    p1 = (
        f'<div class="card ed" id="ed-01" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 1, "封面总览")
        + f'<div class="ed-hero" style="height:408px;background-image:url(\'{hero1}\')">'
        '<div class="ed-hero-scrim"></div><div class="ed-watermark">01</div>'
        '<div class="ed-hero-inner">'
        '<div style="display:flex;gap:10px;align-items:center;margin-bottom:14px">'
        f'<span style="background:#D94A27;color:#F6F1E8;padding:6px 15px;font-size:17px;font-weight:900">{data["year"]} 年度使用档案</span>'
        f'<span style="border:1.5px solid #B68434;color:#E5B769;background:rgba(24,24,22,0.8);padding:5px 14px;font-size:17px;font-weight:800">LV.{data["rpg_level"]} · {data["rank_code"]}</span>'
        '</div>'
        '<div style="font-size:21px;font-weight:700;color:#D4CEC2">全年累计处理 Token 总量</div>'
        f'<div class="tnum" style="font-size:122px;font-weight:900;line-height:1.05;letter-spacing:-2px;margin:4px 0 8px">{_esc(_fmt(data["tokens"], loc))}</div>'
        f'<div class="tnum" style="font-size:19px;font-weight:800;color:#F0A084">精确 {data["tokens"]:,} Token · {data["agent_count"]} 个本地智能体 · 缓存命中 {data["cache_pct"]}%</div>'
        '</div>'
        '<div style="position:absolute;left:0;right:0;bottom:0;background:rgba(14,14,12,0.92);border-top:2.5px solid #D94A27;padding:15px 26px;display:flex;justify-content:space-between;align-items:center;z-index:3">'
        f'<span style="font-size:21px;font-weight:800;color:#F6F1E8">{_esc(data["analogy_line"])}</span>'
        f'<span style="font-size:18px;font-weight:900;color:#E5B769">缓存省算力 ≈ {_esc(data["est_saved_str"])}</span>'
        '</div></div>'
        # Breaking-the-grid tilted die-cut sticker!
        f'<div class="ed-sticker" style="top:372px;right:48px;background:#F6F1E8;color:#D94A27;transform:rotate(-4deg)">★ 缓存命中 {data["cache_pct"]}%</div>'
        + f'<div class="ed-kpi-grid">{"".join(kpi_html)}</div>'
        + f'<div style="margin:2px 0">{_svg_bauhaus_ribbon()}</div>'
        + '<div class="ed-panel strong" style="padding:16px 20px;display:flex;justify-content:space-between;align-items:center;gap:14px;flex:1">'
        '<div style="flex:1">'
        f'<div style="font-size:20px;font-weight:900;color:#D94A27;margin-bottom:10px">年度人格签 · {_esc(data["personality"])} <span style="color:#58534A;font-size:16px;font-weight:700">（{_esc(data["rank_title"])}）</span></div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:9px">{tags_html}</div>'
        '</div>'
        f'<img src="{motif1}" style="width:136px;height:136px;object-fit:contain;mix-blend-mode:multiply;flex-shrink:0"/>'
        '</div>'
        '<div class="ed-footer"><span>本地只读解析 · 0 字节云端上传 · 瑞士印艺典藏版</span><span style="color:#161614">下一页 → 02 阵营兵器</span></div>'
        '</div>'
    )

    # ---- Editorial Page 02 ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    bar_cols = ["#D94A27", "#161614", "#224E9C", "#226E4C", "#B68434"]
    agent_rows = []
    for i, item in enumerate(agents[:5]):
        pct = int(round(100 * item["sessions"] / tot_s))
        w_pct = max(4, round(100 * item["sessions"] / max_s, 1))
        col = bar_cols[i % len(bar_cols)]
        agent_rows.append(
            '<div style="display:grid;grid-template-columns:36px 215px 1fr 130px;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid #D8D1C4">'
            f'<div class="tnum" style="width:34px;height:34px;background:{col};color:#F6F1E8;display:flex;align-items:center;justify-content:center;font-size:18px;font-weight:900">{i + 1}</div>'
            f'<div><div style="font-size:23px;font-weight:900;line-height:1.1">{_esc(item["agent"])}</div><div class="tnum" style="font-size:16px;font-weight:700;color:#6E685E;margin-top:3px">{item["sessions"]:,}次 ({pct}%) · {_esc(_fmt(item["tools"], loc))}工具</div></div>'
            f'<div class="ed-halftone" style="height:18px;border:1px solid #C8C2B6;overflow:hidden"><div style="height:100%;width:{w_pct}%;background:{col}"></div></div>'
            f'<div class="tnum" style="text-align:right;font-size:23px;font-weight:900;color:{col}">{_esc(_fmt(item["tokens"], loc))}</div>'
            '</div>'
        )
    mod_cards = []
    for i, mod in enumerate(data["top_models"][:4]):
        c = "#D94A27" if i == 0 else "#161614"
        bg = "#F8E5DE" if i == 0 else "#FAF7F1"
        mod_cards.append(
            f'<div style="background:{bg};border:1.5px solid {c};padding:11px 13px">'
            f'<div class="tnum" style="font-size:13px;font-weight:900;color:{c}">TOP 0{i + 1}</div>'
            f'<div style="font-family:var(--font-mono);font-size:18px;font-weight:800;color:{c};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:3px">{_esc(mod)}</div></div>'
        )
    topics = data["topics"][:4]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    tp_cols = ["#224E9C", "#D94A27", "#226E4C", "#B68434"]
    topic_rows = "".join(
        f'<div style="display:grid;grid-template-columns:92px 1fr 62px;align-items:center;gap:10px">'
        f'<span style="font-size:19px;font-weight:800">{_esc(tl)}</span>'
        f'<div style="height:15px;background:#E2DCD0"><div style="height:100%;width:{max(5, round(100 * tc / max_tp, 1))}%;background:{tp_cols[i % 4]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:18px;font-weight:900;color:{tp_cols[i % 4]}">{int(round(100 * tc / tot_tp))}%</span></div>'
        for i, (tl, tc) in enumerate(topics)
    )
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    tool_rows = "".join(
        f'<div style="display:flex;flex-direction:column;gap:5px">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline">'
        f'<span style="font-family:var(--font-mono);font-size:20px;font-weight:800">{_esc(tn)}</span>'
        f'<span class="tnum" style="font-size:19px;font-weight:900;color:{bar_cols[i % 5]}">{tc:,} 次</span></div>'
        f'<div style="height:13px;background:#E2DCD0"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;background:{bar_cols[i % 5]}"></div></div></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    top_tok_s = _fmt(agents[0]["tokens"], loc) if agents else "0"
    p2 = (
        f'<div class="card ed" id="ed-02" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 2, "阵营兵器")
        + '<div class="ed-hero" style="height:236px;padding:18px 22px;display:flex;align-items:center;justify-content:space-between;gap:18px;border-left:10px solid #D94A27">'
        '<div class="ed-watermark" style="font-size:164px">02</div>'
        '<div style="flex:1;position:relative;z-index:2">'
        '<div style="font-size:18px;font-weight:800;color:#E5B769;margin-bottom:4px">年度王牌搭档 · 多平台星轨</div>'
        f'<div style="font-size:50px;font-weight:900;line-height:1.08">{_esc(data["top_agent"])}</div>'
        f'<div class="tnum" style="font-size:21px;font-weight:800;color:#F0A084;margin-top:8px">承担 {data["top_agent_pct"]}% 协作 · {agents[0]["sessions"] if agents else 0:,} 次会话 · {_esc(top_tok_s)} Token</div>'
        f'<div class="tnum" style="font-size:18px;color:#C8C2B6;margin-top:6px">共接入 {data["agent_count"]} 个本地智能体 · 最深单次 {data["max_messages_session"]:,} 轮对话</div>'
        '</div>'
        f'<div style="width:228px;height:204px;background:#F4F0E8;padding:4px;border:2px solid #E5B769;flex-shrink:0;position:relative;z-index:2">{_svg_orbital_constellation(agents, loc)}</div>'
        '</div>'
        '<div class="ed-panel" style="padding:14px 20px">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;border-bottom:2.5px solid #161614;padding-bottom:8px;margin-bottom:4px">'
        '<span style="font-size:24px;font-weight:900">全平台协作排行榜</span><span style="font-size:17px;font-weight:700;color:#58534A">会话占比 / Token 总量</span></div>'
        + "".join(agent_rows)
        + '</div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;flex:1">'
        '<div style="display:flex;flex-direction:column;gap:14px">'
        '<div class="ed-panel" style="padding:14px 18px">'
        '<div style="font-size:22px;font-weight:900;margin-bottom:10px">高频模型底座（前 4）</div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">{"".join(mod_cards)}</div></div>'
        '<div class="ed-panel" style="padding:14px 18px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="font-size:22px;font-weight:900;margin-bottom:6px">协作场景 DNA</div>'
        f'<div style="display:flex;flex-direction:column;gap:11px">{topic_rows}</div></div>'
        '</div>'
        '<div class="ed-panel strong" style="padding:15px 20px;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1.5px solid #C8C2B6;padding-bottom:8px">'
        f'<span style="font-size:22px;font-weight:900">高频工具兵器库</span><span style="font-size:17px;font-weight:800;color:#226E4C">场均 {data["tools_per_session"]:.1f} 次</span></div>'
        f'<div style="display:flex;flex-direction:column;gap:13px;margin-top:8px">{tool_rows}</div>'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px;padding-top:8px;border-top:1px dashed #C8C2B6">'
        f'<span style="font-size:16px;font-weight:800;color:#58534A">累计触发 {_esc(_fmt(data["tool_calls"], loc))} 次执行</span>'
        f'<img src="{arsenal}" style="height:48px;object-fit:contain;mix-blend-mode:multiply"/></div>'
        '</div></div>'
        '<div class="ed-footer"><span>本地只读解析 · 0 字节云端上传 · 瑞士印艺典藏版</span><span style="color:#161614">下一页 → 03 节奏效率</span></div>'
        '</div>'
    )

    # ---- Editorial Page 03 ----
    circ_cols = ["#E5B769", "#D94A27", "#5B8DEF"]
    circ_rows = "".join(
        f'<div style="margin-bottom:9px"><div style="display:flex;justify-content:space-between;font-size:18px;font-weight:800">'
        f'<span>{cl}</span><span class="tnum" style="color:{circ_cols[i]}">{cp}% ({cc:,})</span></div>'
        f'<div style="height:9px;background:rgba(255,255,255,0.12);margin-top:4px"><div style="height:100%;width:{max(4, cp)}%;background:{circ_cols[i]}"></div></div></div>'
        for i, (cl, cc, cp) in enumerate(data["circadian"])
    )
    tok_parts = [
        ("缓存命中", data["cached_tokens"], "#D94A27"),
        ("原始输入", data["input_tokens"], "#161614"),
        ("模型输出", data["output_tokens"], "#224E9C"),
        ("深度推理", data["reasoning_tokens"], "#226E4C"),
    ]
    tok_rows = "".join(
        f'<div style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;align-items:baseline;font-size:19px;font-weight:800">'
        f'<span><i style="display:inline-block;width:12px;height:12px;background:{c};margin-right:8px"></i>{l} ({int(round(100 * v / data["tok_sum"]))}%)</span>'
        f'<span class="tnum" style="font-size:21px;font-weight:900;color:{c}">{_esc(_fmt(v, loc))}</span></div>'
        f'<div style="height:11px;background:#E2DCD0;margin-top:5px"><div style="height:100%;width:{max(3, round(100 * v / data["tok_sum"], 1))}%;background:{c}"></div></div></div>'
        for l, v, c in tok_parts
    )
    ed_heat_cols = ["#E2DCD0", "#F2BCA6", "#E88866", "#D94A27", "#922412"]
    peak_m = data["peak_month"] or 1
    mpeak = max(data["monthly"]) if any(data["monthly"]) else 0
    p3 = (
        f'<div class="card ed" id="ed-03" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 3, "节奏效率")
        + f'<div class="ed-hero" style="height:224px;background-image:url(\'{hero3}\');border-left:10px solid #224E9C;padding:18px 24px;display:flex;align-items:center;gap:22px">'
        '<div class="ed-hero-scrim"></div><div class="ed-watermark" style="font-size:164px">03</div>'
        '<div style="width:360px;position:relative;z-index:2">'
        '<div style="font-size:18px;font-weight:800;color:#E5B769">个人专注高峰时区</div>'
        f'<div class="tnum" style="font-size:94px;font-weight:900;line-height:1.02">{data["peak_hour"]:02d}:00</div>'
        f'<div style="font-size:18px;font-weight:800;color:#F0A084;margin-top:6px">{data["peak_weekday_zh"]}最忙 · 最忙日 {data["busiest_date"][5:] if len(data["busiest_date"])>=10 else (data["busiest_date"] or "—")}（{data["max_daily"]}次）</div>'
        '</div>'
        f'<div style="width:360px;background:rgba(16,16,14,0.82);border:1.5px solid rgba(229,183,105,0.45);padding:14px 18px;position:relative;z-index:2"><div style="font-size:18px;font-weight:900;margin-bottom:8px">昼夜精力分布</div>{circ_rows}</div>'
        '</div>'
        '<div class="ed-panel" style="padding:14px 18px">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px">'
        f'<span style="font-size:23px;font-weight:900">年度每日协作热力图</span><span style="font-size:18px;font-weight:800;color:#D94A27">最长连击 {data["longest_streak"] or data["active_days"]} 天 · 日均 {data["sessions_per_day"]:.1f} 次</span></div>'
        f'<div style="height:212px">{_svg_heatmap(data["daily_counts"], data["year"], ed_heat_cols, "#58534A", radius=3)}</div>'
        '</div>'
        '<div style="display:grid;grid-template-columns:1.65fr 1fr;gap:14px;height:256px">'
        '<div class="ed-panel" style="padding:12px 16px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:2px"><span style="font-size:22px;font-weight:900">12 个月活跃走势</span><span style="font-size:18px;font-weight:900;color:#D94A27">{peak_m}月峰值 {mpeak}次</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_monthly_trend(data["monthly"], "#D94A27", "#222220", "#224E9C", "#58534A", radius=2)}</div></div>'
        '<div class="ed-panel" style="padding:12px 16px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:2px"><span style="font-size:22px;font-weight:900">星期偏好</span><span style="font-size:18px;font-weight:900;color:#224E9C">{data["peak_weekday_zh"]}</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_weekday_bars(data["weekdays"], "#224E9C", "#222220", "#58534A", radius=2)}</div></div>'
        '</div>'
        '<div style="display:grid;grid-template-columns:0.84fr 1.16fr;gap:14px;height:300px">'
        '<div class="ed-panel" style="padding:12px 16px;display:flex;flex-direction:column;align-items:center">'
        '<div style="width:100%;font-size:22px;font-weight:900">24 小时玫瑰钟盘</div>'
        f'<div style="width:242px;height:242px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "editorial")}</div></div>'
        '<div class="ed-panel strong" style="padding:13px 18px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:22px;font-weight:900">Token 构成与缓存</span><span style="font-size:18px;font-weight:900;color:#D94A27">省 ≈ {_esc(data["est_saved_str"])}</span></div>'
        f'<div>{tok_rows}</div>'
        '<div style="font-size:14px;color:#6E685E;font-weight:700">* 算力节省按主流模型官方公开均价估算，仅供娱乐参考</div>'
        '</div></div>'
        '<div class="ed-footer"><span>本地只读解析 · 0 字节云端上传 · 瑞士印艺典藏版</span><span style="color:#161614">下一页 → 04 年度收官</span></div>'
        '</div>'
    )

    # ---- Editorial Page 04 ----
    b_cols = ["#D94A27", "#224E9C", "#B68434", "#226E4C", "#D94A27", "#161614"]
    badge_cards = "".join(
        f'<div style="background:#FAF7F1;border:1.5px solid #C8C2B6;border-left:5px solid {b_cols[i]};padding:12px 14px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;align-items:center;gap:10px"><span style="display:inline-flex;padding:7px;background:#EFE9DC">{_svg_icon(k, 21, b_cols[i])}</span>'
        f'<span style="font-size:20px;font-weight:900">{_esc(bt)}</span></div>'
        f'<div style="border-top:1px dashed #D8D1C4;padding-top:8px;margin-top:8px;font-size:16px;font-weight:800;color:{b_cols[i]}">{_esc(bs)}</div></div>'
        for i, (k, bt, bs) in enumerate(data["rich_badges"])
    )
    p4 = (
        f'<div class="card ed" id="ed-04" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 4, "年度收官")
        + f'<div class="ed-hero" style="height:260px;background-image:url(\'{hero4}\');padding:20px 24px;display:flex;justify-content:space-between;align-items:center">'
        '<div class="ed-hero-scrim"></div><div class="ed-watermark" style="font-size:172px">04</div>'
        '<div style="position:relative;z-index:2;max-width:670px">'
        f'<span style="background:#D94A27;color:#F6F1E8;padding:5px 14px;font-size:16px;font-weight:900">{data["year"]} 年度人格封签 · LV.{data["rpg_level"]}</span>'
        f'<div style="font-family:var(--font-serif);font-size:54px;font-weight:900;line-height:1.12;margin:10px 0 8px">{_esc(data["personality"])}</div>'
        f'<div style="font-size:20px;font-weight:800;color:#E5B769">{_esc(data["analogy_line"])}</div>'
        f'<div style="font-size:18px;font-weight:700;color:#C8C2B6;margin-top:8px">{data["sessions"]:,} 次会话 · {data["active_days"]} 活跃日 · 缓存估算省 {_esc(data["est_saved_str"])}</div>'
        '</div>'
        '<div style="position:relative;z-index:2;width:214px;background:rgba(16,16,14,0.92);border:2.5px solid #E5B769;padding:14px;text-align:center">'
        '<div style="font-size:15px;font-weight:800;color:#E5B769">综合战力评级</div>'
        f'<div class="tnum" style="font-size:74px;font-weight:900;line-height:1.05;color:#D94A27;margin:6px 0">{_esc(data["rank_code"])}</div>'
        f'<div style="font-size:17px;font-weight:800;color:#F6F1E8">{_esc(data["rank_title"])}</div>'
        f'<div class="tnum" style="font-size:16px;font-weight:700;color:#C8C2B6;margin-top:4px">五维均分 {data["radar_avg"]}/100</div>'
        '</div></div>'
        '<div style="display:grid;grid-template-columns:0.88fr 1.12fr;gap:14px;height:520px">'
        '<div class="ed-panel" style="padding:14px 16px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:23px;font-weight:900">五维能力雷达</span><span class="tnum" style="font-size:18px;font-weight:900;color:#D94A27">均分 {data["radar_avg"]}</span></div>'
        f'<div style="flex:1;min-height:0;display:flex;align-items:center">{_svg_radar(data["radar_axes"], "#D94A27", "#D94A27", "#B68434", "#9E9689", "#161614", "#224E9C")}</div>'
        '<div style="font-size:14px;color:#6E685E;text-align:center;font-weight:700">基于本机真实会话、缓存、工具与连击计算</div></div>'
        '<div class="ed-panel" style="padding:14px 16px;display:flex;flex-direction:column">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><span style="font-size:23px;font-weight:900">年度六枚成就徽章</span><span style="font-size:17px;font-weight:800;color:#226E4C">6/6 已解锁</span></div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;flex:1">{badge_cards}</div></div>'
        '</div>'
        '<div class="ed-panel strong" style="padding:16px 22px;height:294px;display:flex;justify-content:space-between;align-items:center;position:relative">'
        '<div style="max-width:570px">'
        '<div style="font-size:18px;font-weight:900;color:#226E4C">● 本地离线归档 · 0 字节云端上传</div>'
        f'<div class="tnum" style="font-size:70px;font-weight:900;line-height:1.08;margin:4px 0 10px">{_esc(_fmt(data["tokens"], loc))}</div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px 18px;font-size:18px;font-weight:800">'
        '<span>■ 原始日志只读访问</span><span>■ 自动跳过密钥凭证</span>'
        '<span style="color:#58534A">■ 默认完全离线运行</span><span style="color:#58534A">■ 仅保留本机统计</span></div>'
        f'<div class="tnum" style="margin-top:12px;padding-top:8px;border-top:1px solid #C8C2B6;font-size:15px;font-weight:700;color:#58534A">ARCHIVE-{data["year"]}-{data["sessions"]:05d}-{data["agent_count"]:02d}P · 永久留存于本机</div>'
        '</div>'
        f'<div style="display:flex;align-items:center;gap:14px"><div style="transform:rotate(-8deg)">{_svg_wax_seal(data["rank_code"], data["year"])}</div>'
        f'<img src="{closing}" style="width:194px;height:194px;object-fit:contain;mix-blend-mode:multiply"/></div>'
        '</div>'
        '<div class="ed-footer"><span>本地只读解析 · 0 字节云端上传 · 瑞士印艺典藏版</span><span style="color:#161614">完 · 四联典藏全套</span></div>'
        '</div>'
    )
    return [p1, p2, p3, p4]


def _build_rc_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]
    desk = _asset_uri("gflow_rc_desk_bg.jpg")
    frieze = _asset_uri("scene_receipt_frieze.jpg")
    typewriter = _asset_uri("gflow_rc_typewriter_cut.jpg")
    emblem = _asset_uri("motif_receipt_emblem.jpg")
    toolkit = _asset_uri("gflow_rc_toolkit_stamp.jpg")
    clock_img = _asset_uri("motif_receipt_clock.jpg")
    laurel = _asset_uri("gflow_rc_laurel_badge.jpg")

    def _wrap(page: int, label: str, body: str) -> str:
        return (
            f'<div class="card rc" id="rc-0{page}" style="background-image:url(\'{desk}\')">'
            + GRAIN_SVG
            + '<div class="rc-tape tl"></div><div class="rc-tape tr"></div>'
            + '<div class="rc-slip">'
            + f'<img class="rc-frieze" src="{frieze}"/>'
            + body
            + f'<div class="rc-footer"><span>票据第 0{page}/04 联 · {_esc(label)}</span><span style="color:#191917">纯本地解析 · 0 字节上传</span></div>'
            + '</div></div>'
        )

    # ---- Receipt Page 01 ----
    ledger = [
        ("01 总会话数", f"{data['sessions']:,} 次", f"日均 {data['sessions_per_day']:.1f} 次 · {data['agent_count']} 平台", "#191917"),
        ("02 消息轮次", f"{data['messages']:,} 条", f"场均 {data['messages_per_session']:.1f} 条对话", "#191917"),
        ("03 工具调用", f"{data['tool_calls']:,} 次", f"场均 {data['tools_per_session']:.1f} 次执行", "#224C86"),
        ("04 活跃天数", f"{data['active_days']:,} 天", f"最长连击 {data['longest_streak'] or data['active_days']} 天", "#206C4A"),
        ("05 单日峰值", f"{data['max_daily']:,} 次", f"最忙日 {data['busiest_date'] or '—'}", "#BA322A"),
        ("06 估算省算力", data["est_saved_str"], f"缓存命中 {data['cache_pct']}% · 净值 {data['est_net_str']}", "#BA322A"),
    ]
    led_html = "".join(
        f'<div style="padding:11px 12px;border-bottom:1px dashed #D0C9BC;border-right:{("1px dashed #D0C9BC" if i % 2 == 0 else "none")}">'
        f'<div style="font-size:18px;font-weight:800;color:#646058">{lbl}</div>'
        f'<div class="tnum" style="font-size:42px;font-weight:900;font-family:var(--font-mono);color:{col};line-height:1.12;margin:3px 0">{_esc(val)}</div>'
        f'<div style="font-size:16px;font-weight:700;color:#847E74">{_esc(sub)}</div></div>'
        for i, (lbl, val, sub, col) in enumerate(ledger)
    )
    rc_tags = "".join(
        f'<span style="border:1.5px solid {c};color:{c};background:{bg};padding:6px 13px;font-size:18px;font-weight:800;border-radius:4px">{_esc(t)}</span>'
        for t, (c, bg) in zip(data["tags"], [("#BA322A","#F7E8E6"),("#224C86","#E8EFF8"),("#206C4A","#E6F3EC"),("#191917","#F0ECE4"),("#BA322A","#F7E8E6"),("#224C86","#E8EFF8")])
    )
    p1 = _wrap(
        1, "开票总览",
        '<div style="display:flex;justify-content:space-between;align-items:center;padding:2px 6px">'
        f'<img src="{typewriter}" style="width:86px;height:86px;object-fit:contain;mix-blend-mode:multiply"/>'
        '<div style="text-align:center">'
        f'<img src="{emblem}" style="width:68px;height:68px;object-fit:contain;mix-blend-mode:multiply;margin-bottom:2px"/>'
        '<div style="font-family:var(--font-serif);font-size:32px;font-weight:900">··· 智能体年度总单 ···</div>'
        f'<div style="font-size:17px;font-weight:700;color:#646058;margin-top:2px">{data["year"]} 年度本地协作凭证 · 主力 {_esc(data["top_agent"])} ({data["top_agent_pct"]}%)</div>'
        '</div>'
        f'<div style="width:94px;height:94px;border:3px solid #BA322A;border-radius:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#BA322A;transform:rotate(-12deg);box-shadow:inset 0 0 0 3px #FCFAF5, inset 0 0 0 4.5px rgba(186,50,42,0.5)">'
        f'<span style="font-size:12px;font-weight:800">战力评级</span><span style="font-size:26px;font-weight:900;font-family:var(--font-mono);line-height:1">{_esc(data["rank_code"])}</span><span style="font-size:11px;font-weight:800">本地核验</span></div>'
        '</div>'
        '<div style="background:#191917;color:#FCFAF5;padding:16px 24px 14px;text-align:center;position:relative">'
        '<div style="font-size:17px;font-weight:800;color:#C8C1B4;letter-spacing:1px">全年累计处理 Token 总量</div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:102px;font-weight:900;line-height:1.06;margin:2px 0">{_esc(_fmt(data["tokens"], loc))}</div>'
        f'<div class="tnum" style="font-size:18px;font-weight:800;color:#F69E90">精确账面：{data["tokens"]:,} Token  |  缓存节流 {data["cache_pct"]}%</div>'
        '</div>'
        f'<div style="background:#F2EDE4;border:1.5px solid #D0C9BC;padding:10px 16px;text-align:center;font-size:20px;font-weight:800">{_esc(data["analogy_line"])}</div>'
        + _svg_guilloche_band()
        + f'<div style="display:grid;grid-template-columns:1fr 1fr">{led_html}</div>'
        + '<div class="rc-double"></div>'
        + f'<div><div style="font-size:19px;font-weight:900;margin-bottom:8px">年度标签核发 · {_esc(data["personality"])}（LV.{data["rpg_level"]}）</div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:8px">{rc_tags}</div></div>'
        + f'<img class="rc-frieze" src="{frieze}" style="height:28px;margin-top:4px"/>'
    )

    # ---- Receipt Page 02 ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    rc_ag_rows = []
    for i, item in enumerate(agents[:5]):
        pct = int(round(100 * item["sessions"] / tot_s))
        c = "#BA322A" if i == 0 else "#191917"
        rc_ag_rows.append(
            '<div style="padding:8px 0;border-bottom:1px dashed #D8D1C4">'
            '<div class="rc-dot-row">'
            f'<span style="font-size:23px;font-weight:900">0{i + 1} {_esc(item["agent"])}</span>'
            '<span class="rc-dot-leader"></span>'
            f'<span class="tnum" style="font-size:19px;color:#646058">{item["sessions"]:,}次({pct}%)</span>'
            f'<span class="tnum" style="font-family:var(--font-mono);font-size:23px;font-weight:900;color:{c};min-width:96px;text-align:right">{_esc(_fmt(item["tokens"], loc))}</span>'
            '</div>'
            '<div style="display:flex;align-items:center;gap:12px;margin-top:6px">'
            f'<div style="flex:1;height:10px;background:#EAE4D8"><div style="height:100%;width:{max(5, round(100 * item["sessions"] / max_s, 1))}%;background:{c}"></div></div>'
            f'<span class="tnum" style="font-size:16px;font-weight:800;color:#224C86">{_esc(_fmt(item["tools"], loc))} 工具 · {_esc(_fmt(item["messages"], loc))} 消息</span>'
            '</div></div>'
        )
    mod_rows = "".join(
        f'<div class="rc-dot-row" style="font-size:18px;margin-bottom:9px"><span style="color:{"#BA322A" if i==0 else "#8C867C"};font-family:var(--font-mono)">[0{i+1}]</span>'
        f'<span style="font-family:var(--font-mono);font-weight:800">{_esc(m)}</span><span class="rc-dot-leader"></span></div>'
        for i, m in enumerate(data["top_models"][:4])
    )
    topics = data["topics"][:4]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    tp_rows = "".join(
        f'<div style="display:grid;grid-template-columns:86px 1fr 54px;align-items:center;gap:8px;margin-bottom:10px">'
        f'<span style="font-size:19px;font-weight:800">{_esc(tl)}</span>'
        f'<div style="height:13px;background:#EAE4D8"><div style="height:100%;width:{max(6, round(100 * tc / max_tp, 1))}%;background:{"#224C86" if i==0 else "#191917"}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:18px;font-weight:800;color:{"#224C86" if i==0 else "#5C5850"}">{int(round(100 * tc / tot_tp))}%</span></div>'
        for i, (tl, tc) in enumerate(topics)
    )
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    t_rows = "".join(
        f'<div style="margin-bottom:12px"><div class="rc-dot-row" style="font-size:19px">'
        f'<span style="font-family:var(--font-mono);font-weight:900">{_esc(tn)}</span><span class="rc-dot-leader"></span>'
        f'<span class="tnum" style="font-family:var(--font-mono);color:{"#BA322A" if i==0 else "#224C86"}">{tc:,}次</span></div>'
        f'<div style="height:11px;background:#EAE4D8;margin-top:4px"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;background:{"#BA322A" if i==0 else "#224C86"}"></div></div></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    p2 = _wrap(
        2, "平台明细账",
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        '<div><div style="font-size:17px;font-weight:800;color:#BA322A">分平台账单 · 第 02/04 联</div>'
        '<div style="font-size:34px;font-weight:900;margin:2px 0">平台与兵器明细清单</div>'
        f'<div style="font-size:18px;font-weight:700;color:#646058">共 {data["agent_count"]} 平台 · 单次最深 {data["max_messages_session"]:,} 轮对话</div></div>'
        f'<img src="{toolkit}" style="width:94px;height:94px;object-fit:contain;mix-blend-mode:multiply"/></div>'
        '<div class="rc-double"></div>'
        f'<div>{"".join(rc_ag_rows)}</div>'
        + _svg_guilloche_band("#224C86", "#BA322A")
        + '<div style="display:grid;grid-template-columns:0.95fr 1.05fr;gap:22px;flex:1">'
        f'<div style="border-right:1.5px dashed #C8C1B4;padding-right:18px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div><div style="font-size:22px;font-weight:900;margin-bottom:10px">常用模型底座</div>{mod_rows}</div>'
        f'<div><div style="font-size:22px;font-weight:900;margin-bottom:10px">任务场景 DNA</div>{tp_rows}</div></div>'
        f'<div><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:12px"><span style="font-size:22px;font-weight:900">高频工具前六</span><span style="font-size:18px;font-weight:800;color:#224C86">{_esc(_fmt(data["tool_calls"], loc))}次</span></div>{t_rows}</div>'
        '</div>'
    )

    # ---- Receipt Page 03 ----
    rc_heat = ["#EAE4D8", "#C2BBB0", "#7A7670", "#302E2C", "#BA322A"]
    circ_s = " | ".join(f"{l}{p}%" for l, _, p in data["circadian"])
    peak_m = data["peak_month"] or 1
    mpeak = max(data["monthly"]) if any(data["monthly"]) else 0
    p3 = _wrap(
        3, "时段与缓存账单",
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        '<div><div style="font-size:17px;font-weight:800;color:#224C86">时段与缓存账单 · 第 03/04 联</div>'
        f'<div style="font-size:34px;font-weight:900">高峰 {data["peak_hour"]:02d}:00 · {data["peak_weekday_zh"]}最忙</div>'
        f'<div style="font-size:17px;font-weight:700;color:#646058;margin-top:2px">最忙日 {data["busiest_date"][5:] if len(data["busiest_date"])>=10 else (data["busiest_date"] or "—")}({data["max_daily"]}次) · {circ_s}</div></div>'
        f'<img src="{clock_img}" style="width:92px;height:92px;object-fit:contain;mix-blend-mode:multiply"/></div>'
        '<div class="rc-double"></div>'
        '<div><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:2px">'
        f'<span style="font-size:22px;font-weight:900">每日热敏打卡矩阵</span><span style="font-size:18px;font-weight:900;color:#BA322A">活跃 {data["active_days"]} 天 · 连击 {data["longest_streak"] or data["active_days"]} 天</span></div>'
        f'<div style="height:208px">{_svg_heatmap(data["daily_counts"], data["year"], rc_heat, "#5C5850", radius=2)}</div></div>'
        '<div class="rc-dashed"></div>'
        '<div style="display:grid;grid-template-columns:1.65fr 1fr;gap:18px;height:256px">'
        '<div style="display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:22px;font-weight:900">月度走势</span><span style="font-size:18px;font-weight:900;color:#BA322A">{peak_m}月 {mpeak}次</span></div>'
        f'<div style="flex:1">{_svg_monthly_trend(data["monthly"], "#BA322A", "#191917", "#224C86", "#5C5850", radius=1)}</div></div>'
        '<div style="border-left:1.5px dashed #C8C1B4;padding-left:16px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:22px;font-weight:900">星期偏好</span><span style="font-size:18px;font-weight:900;color:#224C86">{data["peak_weekday_zh"]}</span></div>'
        f'<div style="flex:1">{_svg_weekday_bars(data["weekdays"], "#224C86", "#191917", "#5C5850", radius=1)}</div></div>'
        '</div>'
        '<div class="rc-double"></div>'
        '<div style="display:grid;grid-template-columns:0.78fr 1.22fr;gap:20px;flex:1;position:relative">'
        '<div style="display:flex;flex-direction:column;align-items:center">'
        '<div style="width:100%;font-size:21px;font-weight:900">24H 铜版星盘</div>'
        f'<div style="width:252px;height:252px;margin-top:4px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "receipt")}</div></div>'
        '<div style="border-left:1.5px dashed #C8C1B4;padding-left:18px;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="font-size:22px;font-weight:900">Token 与算力估算账单</div>'
        '<div style="display:flex;flex-direction:column;gap:10px">'
        f'<div class="rc-dot-row"><span>原始输入</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">{_esc(_fmt(data["input_tokens"], loc))}</span></div>'
        f'<div class="rc-dot-row"><span>模型输出</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">{_esc(_fmt(data["output_tokens"], loc))}</span></div>'
        f'<div class="rc-dot-row" style="color:#BA322A"><span>缓存减免({data["cache_pct"]}%)</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">-{_esc(_fmt(data["cached_tokens"], loc))}</span></div>'
        f'<div class="rc-dot-row" style="color:#224C86"><span>估算省算力费</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">-{_esc(data["est_saved_str"])}</span></div>'
        '</div>'
        '<div style="border-top:2px solid #191917;padding-top:10px;display:flex;justify-content:space-between;align-items:baseline">'
        f'<span style="font-size:23px;font-weight:900">净计总 Token</span><span class="tnum" style="font-family:var(--font-mono);font-size:40px;font-weight:900">{_esc(_fmt(data["tokens"], loc))}</span></div>'
        '<div style="font-size:14px;color:#7A746A;font-weight:700">* 费用按主流模型公开单价估算，实际取决于本地订阅/套餐</div>'
        '</div>'
        f'<div class="rc-stamp blue" style="right:168px;bottom:86px;transform:rotate(-8deg);padding:6px 14px"><div style="font-size:18px;font-weight:900">缓存节流 {data["cache_pct"]}%</div><div style="font-size:13px;font-weight:800">省约 {_esc(data["est_saved_str"])}</div></div>'
        '</div>'
    )

    # ---- Receipt Page 04 ----
    rc_badges = "".join(
        f'<div style="display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px dashed #D8D1C4">'
        f'<span style="display:inline-flex;padding:8px;background:#F0ECE4">{_svg_icon(k, 21, "#BA322A" if i in (0,2) else ("#224C86" if i in (1,4) else "#206C4A"))}</span>'
        f'<div><div style="font-size:21px;font-weight:900">{_esc(bt)}</div><div style="font-size:17px;font-weight:800;color:{"#BA322A" if i in (0,2) else ("#224C86" if i in (1,4) else "#206C4A")}">{_esc(bs)}</div></div></div>'
        for i, (k, bt, bs) in enumerate(data["rich_badges"])
    )
    p4 = _wrap(
        4, "核验封单",
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        '<div style="display:flex;align-items:center;gap:14px">'
        f'<img src="{laurel}" style="width:96px;height:96px;object-fit:contain;mix-blend-mode:multiply"/>'
        f'<div><div style="font-size:17px;font-weight:800;color:#646058">{data["year"]} 年度核验封单 · LV.{data["rpg_level"]}</div>'
        f'<div style="font-family:var(--font-serif);font-size:40px;font-weight:900;line-height:1.1">{_esc(data["personality"])}</div>'
        f'<div style="font-size:17px;font-weight:700;color:#646058;margin-top:4px">{data["sessions"]:,} 会话 · {data["active_days"]} 活跃日 · 省约 {_esc(data["est_saved_str"])}</div></div></div>'
        '<div style="background:#191917;color:#FCFAF5;padding:10px 22px;text-align:center">'
        '<div style="font-size:13px;color:#C8C1B4;font-weight:700">战力评级</div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:46px;font-weight:900;color:#F69E90;line-height:1.02">{_esc(data["rank_code"])}</div>'
        f'<div class="tnum" style="font-size:14px;font-weight:800">均分 {data["radar_avg"]}</div></div>'
        '</div>'
        '<div class="rc-double"></div>'
        '<div style="display:grid;grid-template-columns:0.92fr 1.08fr;gap:18px;height:498px">'
        '<div style="display:flex;flex-direction:column">'
        '<div style="font-size:22px;font-weight:900">五维战力评估</div>'
        f'<div style="flex:1;display:flex;align-items:center">{_svg_radar(data["radar_axes"], "#BA322A", "#BA322A", "#224C86", "#A6A096", "#191917", "#224C86")}</div></div>'
        f'<div style="border-left:1.5px dashed #C8C1B4;padding-left:18px"><div style="font-size:22px;font-weight:900;margin-bottom:4px">六枚成就核验</div>{rc_badges}</div>'
        '</div>'
        '<div style="position:relative;padding:10px 0 4px;border-top:2px dashed #C8C1B4">'
        '<div class="rc-dot-row" style="font-size:24px"><span>年度总计 Token</span><span class="rc-dot-leader"></span>'
        f'<span class="tnum" style="font-family:var(--font-mono);font-size:44px;font-weight:900">{_esc(_fmt(data["tokens"], loc))}</span></div>'
        '<div class="rc-dot-row" style="font-size:19px;margin-top:4px"><span>云端上传字节数</span><span class="rc-dot-leader"></span><span style="color:#BA322A;font-weight:900">0 字节（严格只读离线）</span></div>'
        '<div style="display:flex;justify-content:space-between;align-items:center;margin-top:10px;padding:0 18px">'
        '<div class="rc-stamp" style="position:static;transform:rotate(5deg)"><div style="font-size:20px;font-weight:900">纯本地解析</div><div style="font-size:13px;font-weight:800">0 字节云端上传</div></div>'
        f'<div>{_svg_postmark(data["year"], data["agent_count"])}</div></div>'
        '</div>'
        # Boarding-Pass Perforated Commemorative Ticket Stub!
        '<div style="margin-top:4px;border:1.8px solid #191917;background:#F6F1E6;padding:11px 18px;position:relative;display:flex;align-items:center;gap:16px">'
        '<div style="position:absolute;left:-10px;top:50%;transform:translateY(-50%);width:18px;height:18px;border-radius:50%;background:#FCFAF5;border-right:1.8px solid #191917"></div>'
        '<div style="position:absolute;right:-10px;top:50%;transform:translateY(-50%);width:18px;height:18px;border-radius:50%;background:#FCFAF5;border-left:1.8px solid #191917"></div>'
        f'<div>{_svg_datamatrix(data["tokens"] + data["sessions"], 84)}</div>'
        '<div style="flex:1">'
        '<div style="font-size:18px;font-weight:900;color:#BA322A">年度纪念副券 · 登机牌级防伪存根</div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:17px;font-weight:800;margin:4px 0">ARC-{data["year"]}-{data["sessions"]:05d}-{data["agent_count"]:02d}P · GATE {data["peak_hour"]:02d}:00</div>'
        '<div style="font-size:15px;font-weight:700;color:#646058">仅本机只读统计 · 永久留档</div></div>'
        f'<div style="background:#191917;color:#FCFAF5;padding:12px 18px;font-family:var(--font-mono);font-size:26px;font-weight:900">{_esc(data["rank_code"])}</div>'
        '</div>'
        f'<div style="margin-top:4px">{_svg_barcode(data["tokens"] + data["sessions"], 880, 44)}</div>'
    )
    return [p1, p2, p3, p4]


def _build_bt_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]
    bg_studio = _asset_uri("gflow_bt_studio_bg.jpg")
    aurora1 = _asset_uri("scene_bento_aurora_mesh.jpg")
    vault_img = _asset_uri("motif_bento_vault.jpg")
    prism_img = _asset_uri("gflow_bt_prism_cache.jpg")
    net_img = _asset_uri("gflow_bt_network_sculpture.jpg")

    def _hdr(page: int, lbl: str) -> str:
        dots = "".join(f'<span class="bt-dot {"on" if i + 1 == page else ""}"></span>' for i in range(4))
        return (
            '<div class="bt-header">'
            f'<div style="display:flex;align-items:baseline;gap:14px"><span style="font-size:27px;font-weight:900">智能体年鉴</span>'
            f'<span style="font-size:19px;font-weight:700;color:#526278">{data["year"]} · {_esc(lbl)}</span></div>'
            f'<div class="bt-pill-nav">{dots}<span class="tnum" style="font-family:var(--font-mono);font-size:17px;font-weight:800;margin-left:4px">0{page}/04</span></div>'
            '</div>'
        )

    # ---- Bento Page 01 ----
    tiles = [
        ("会话总数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次", "#2563EB", "#EFF6FF", "crown", min(1.0, data["sessions"] / max(1, data["monthly_total"]))),
        ("消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条", "#059669", "#ECFDF5", "layers", min(1.0, data["messages_per_session"] / 45.0)),
        ("工具调用", f"{data['tool_calls']:,}", f"场均 {data['tools_per_session']:.1f} 次", "#EA580C", "#FFF7ED", "terminal", min(1.0, data["tools_per_session"] / 70.0)),
        ("最长连击", f"{data['longest_streak'] or data['active_days']} 天", f"活跃 {data['active_days']} 天", "#4F46E5", "#EEF2FF", "flame", min(1.0, (data["longest_streak"] or 1) / max(1, data["active_days"]))),
        ("单日峰值", f"{data['max_daily']:,} 次", f"{data['busiest_date'] or '—'}", "#D97706", "#FEF3C7", "clock", min(1.0, data["max_daily"] / 120.0)),
        ("缓存省算力", data["est_saved_str"], f"命中 {data['cache_pct']}%", "#0284C7", "#E0F2FE", "wallet", max(0.12, data["cache_pct"] / 100.0)),
    ]
    bt_kpis = "".join(
        f'<div class="bt-glass" style="padding:16px 20px;display:flex;flex-direction:column;justify-content:space-between;height:178px">'
        f'<div style="display:flex;justify-content:space-between;align-items:center">'
        f'<span style="background:{pbg};color:{c};padding:5px 14px;border-radius:99px;font-size:18px;font-weight:800">{cn}</span>'
        f'<span style="display:inline-flex;padding:8px;border-radius:14px;background:{pbg};box-shadow:0 4px 10px {c}22">{_svg_icon(ico, 21, c)}</span></div>'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline">'
        f'<span class="tnum" style="font-size:{52 if len(val) >= 7 else 60}px;font-weight:900;line-height:1.05">{_esc(val)}</span>'
        f'<span style="font-size:17px;font-weight:700;color:#526278">{_esc(desc)}</span></div>'
        f'<div style="height:9px;border-radius:99px;background:#E8EEF6;overflow:hidden"><div style="height:100%;width:{max(10, int(rat * 100))}%;border-radius:99px;background:linear-gradient(90deg,{c},{c}AA)"></div></div>'
        '</div>'
        for cn, val, desc, c, pbg, ico, rat in tiles
    )
    bt_tag_pal = [("#EFF6FF", "#2563EB"), ("#ECFDF5", "#059669"), ("#EEF2FF", "#4F46E5"), ("#FFF7ED", "#EA580C"), ("#E0F2FE", "#0284C7"), ("#F1F5F9", "#0F172A")]
    bt_tags = "".join(
        f'<span style="background:{bg};color:{fg};padding:8px 16px;border-radius:99px;font-size:18px;font-weight:800;border:1px solid {fg}22">{_esc(t)}</span>'
        for t, (bg, fg) in zip(data["tags"], bt_tag_pal)
    )
    s_rat = (data["longest_streak"] or data["active_days"]) / max(1, data["active_days"])
    b_rat = min(1.0, data["agent_count"] / 7.0)
    p1 = (
        f'<div class="card bt" id="bt-01" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(1, "封面总览")
        + f'<div class="bt-hero aurora-p1" style="height:396px;padding:24px 28px;display:flex;flex-direction:column;justify-content:space-between;background-image:linear-gradient(95deg, rgba(8,14,32,0.88) 0%, rgba(10,16,36,0.68) 54%, rgba(10,16,36,0.14) 100%), url(\'{aurora1}\')">'
        '<div style="display:flex;gap:10px;align-items:center">'
        f'<span style="background:rgba(255,255,255,0.14);border:1px solid rgba(255,255,255,0.28);backdrop-filter:blur(10px);padding:6px 16px;border-radius:99px;font-size:17px;font-weight:800">{data["agent_count"]} 个活跃智能体</span>'
        f'<span style="background:rgba(16,185,129,0.25);border:1px solid rgba(52,211,153,0.5);color:#A7F3D0;padding:6px 16px;border-radius:99px;font-size:17px;font-weight:800">缓存命中 {data["cache_pct"]}%</span>'
        f'<span style="background:rgba(99,102,241,0.3);border:1px solid rgba(165,180,252,0.5);color:#C7D2FE;padding:6px 16px;border-radius:99px;font-size:17px;font-weight:800">LV.{data["rpg_level"]} · {data["rank_code"]}</span>'
        '</div>'
        '<div><div style="font-size:22px;font-weight:700;color:#CBD5E1">这一年，本地智能体共为你处理</div>'
        f'<div class="tnum" style="font-size:122px;font-weight:900;line-height:1.04;letter-spacing:-2px;margin:4px 0 6px;text-shadow:0 6px 28px rgba(56,189,248,0.28)">{_esc(_fmt(data["tokens"], loc))}</div>'
        f'<div class="tnum" style="font-size:19px;font-weight:800;color:#7DD3FC">精确 {data["tokens"]:,} Token · 主力搭档 {_esc(data["top_agent"])} ({data["top_agent_pct"]}%)</div></div>'
        '<div style="background:rgba(15,23,42,0.62);border:1px solid rgba(255,255,255,0.22);backdrop-filter:blur(14px);border-radius:18px;padding:13px 20px;display:flex;justify-content:space-between;align-items:center">'
        f'<span style="font-size:20px;font-weight:800">{_esc(data["analogy_line"])}</span>'
        f'<span style="font-size:18px;font-weight:800;color:#6EE7B7">省约 {_esc(data["est_saved_str"])}</span>'
        '</div></div>'
        f'<div class="bt-float-chip" style="top:444px;right:48px;transform:rotate(-2deg)">✦ 本地离线 · 0 字节上传</div>'
        + f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:14px">{bt_kpis}</div>'
        + '<div class="bt-glass" style="padding:16px 22px;flex:1;display:flex;justify-content:space-between;align-items:center;gap:16px">'
        '<div style="flex:1">'
        f'<div style="font-size:21px;font-weight:900;margin-bottom:10px">年度标签 · <span style="color:#2563EB">{_esc(data["personality"])}</span></div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:9px">{bt_tags}</div></div>'
        f'<div style="width:162px;height:162px;flex-shrink:0">{_svg_activity_rings(data["cache_pct"], s_rat, b_rat)}</div>'
        '</div>'
        '<div class="bt-footer"><span>仅含本地聚合统计 · 极简瓷光工作台</span><span style="color:#2563EB">右滑查看 02 阵营兵器 →</span></div>'
        '</div>'
    )

    # ---- Bento Page 02 ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    bcols = ["#2563EB", "#4F46E5", "#059669", "#EA580C", "#0284C7"]
    bt_ag_rows = "".join(
        f'<div style="margin-bottom:13px"><div style="display:flex;justify-content:space-between;align-items:baseline">'
        f'<span style="font-size:22px;font-weight:900"><i style="display:inline-block;width:12px;height:12px;border-radius:4px;background:{bcols[i % 5]};margin-right:9px"></i>{_esc(a["agent"])}</span>'
        f'<span class="tnum" style="font-size:20px;font-weight:900;color:{bcols[i % 5]}">{int(round(100 * a["sessions"] / tot_s))}% · {_esc(_fmt(a["tokens"], loc))}</span></div>'
        f'<div style="display:flex;align-items:center;gap:12px;margin-top:6px"><div style="flex:1;height:12px;border-radius:99px;background:#EEF2F8"><div style="height:100%;width:{max(6, round(100 * a["sessions"] / max_s, 1))}%;border-radius:99px;background:linear-gradient(90deg,{bcols[i % 5]},{bcols[i % 5]}BB)"></div></div>'
        f'<span class="tnum" style="font-size:17px;font-weight:700;color:#64748B;min-width:96px;text-align:right">{a["sessions"]:,}次</span></div></div>'
        for i, a in enumerate(agents[:5])
    )
    mod_pills = "".join(
        f'<div style="background:{bg};color:{fg};padding:12px 16px;border-radius:15px;display:flex;justify-content:space-between;align-items:center;border:1px solid {fg}20">'
        f'<span style="font-family:var(--font-mono);font-size:19px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(m)}</span>'
        f'<span class="tnum" style="font-family:var(--font-mono);font-size:16px;font-weight:900;opacity:0.8">#0{i + 1}</span></div>'
        for i, (m, (bg, fg)) in enumerate(zip(data["top_models"][:4], [("#EFF6FF","#2563EB"),("#EEF2FF","#4F46E5"),("#ECFDF5","#059669"),("#FFF7ED","#EA580C")]))
    )
    topics = data["topics"][:4]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    bt_tp_rows = "".join(
        f'<div style="display:grid;grid-template-columns:88px 1fr 56px;align-items:center;gap:10px">'
        f'<span style="font-size:20px;font-weight:800">{_esc(tl)}</span>'
        f'<div style="height:15px;border-radius:99px;background:#EEF2F8"><div style="height:100%;width:{max(6, round(100 * tc / max_tp, 1))}%;border-radius:99px;background:{bcols[i % 5]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:19px;font-weight:900;color:{bcols[i % 5]}">{int(round(100 * tc / tot_tp))}%</span></div>'
        for i, (tl, tc) in enumerate(topics)
    )
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    bt_tool_rows = "".join(
        f'<div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:16px;padding:11px 16px">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:7px">'
        f'<span style="font-family:var(--font-mono);font-size:21px;font-weight:800">{_esc(tn)}</span>'
        f'<span class="tnum" style="font-family:var(--font-mono);font-size:19px;font-weight:900;color:{bcols[i % 5]}">{tc:,} 次</span></div>'
        f'<div style="height:12px;border-radius:99px;background:#E2E8F0"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;border-radius:99px;background:linear-gradient(90deg,{bcols[i % 5]},{bcols[i % 5]}AA)"></div></div></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    p2 = (
        f'<div class="card bt" id="bt-02" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(2, "阵营兵器")
        + '<div class="bt-glass" style="padding:20px 26px;height:498px;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        f'<div><div style="font-size:27px;font-weight:900">智能体阵营占比与引力气泡</div><div style="font-size:18px;font-weight:700;color:#64748B;margin-top:2px">主力 {_esc(data["top_agent"])} ({data["top_agent_pct"]}%) · 单次最深 {data["max_messages_session"]:,} 轮</div></div>'
        f'<img src="{net_img}" style="width:76px;height:76px;border-radius:18px;object-fit:cover"/></div>'
        '<div style="display:grid;grid-template-columns:366px 1fr;gap:20px;align-items:center;flex:1">'
        f'<div style="display:flex;flex-direction:column;align-items:center"><div style="width:350px;height:336px">{_svg_bubble_cluster(agents, loc)}</div>'
        f'<div style="font-size:17px;font-weight:800;color:#64748B;margin-top:-6px">总计 {data["sessions"]:,} 次本地会话</div></div>'
        f'<div>{bt_ag_rows}</div></div></div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;flex:1">'
        '<div style="display:flex;flex-direction:column;gap:14px">'
        f'<div class="bt-glass" style="padding:16px 20px"><div style="font-size:23px;font-weight:900;margin-bottom:12px">高频模型底座</div><div style="display:flex;flex-direction:column;gap:10px">{mod_pills}</div></div>'
        f'<div class="bt-glass" style="padding:16px 20px;flex:1;display:flex;flex-direction:column;justify-content:space-between"><div style="font-size:23px;font-weight:900;margin-bottom:8px">协作场景 DNA</div><div style="display:flex;flex-direction:column;gap:16px">{bt_tp_rows}</div></div>'
        '</div>'
        '<div class="bt-glass" style="padding:16px 20px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:8px"><span style="font-size:23px;font-weight:900">高频工具前六</span><span style="font-size:18px;font-weight:800;color:#059669">场均 {data["tools_per_session"]:.1f} 次</span></div>'
        f'<div style="display:flex;flex-direction:column;gap:12px;flex:1;justify-content:space-between">{bt_tool_rows}</div>'
        '</div></div>'
        '<div class="bt-footer"><span>仅含本地聚合统计 · 极简瓷光工作台</span><span style="color:#2563EB">右滑查看 03 节奏效率 →</span></div>'
        '</div>'
    )

    # ---- Bento Page 03 ----
    bt_heat = ["#E8EDF5", "#A7F3D0", "#34D399", "#10B981", "#047857"]
    c_cols = ["#38BDF8", "#818CF8", "#34D399"]
    bt_circ = "".join(
        f'<div style="margin-bottom:8px"><div style="display:flex;justify-content:space-between;font-size:18px;font-weight:800">'
        f'<span>{cl}</span><span class="tnum" style="color:{c_cols[i]}">{cp}% ({cc:,})</span></div>'
        f'<div style="height:8px;border-radius:99px;background:rgba(255,255,255,0.14);margin-top:4px"><div style="height:100%;width:{max(5, cp)}%;border-radius:99px;background:{c_cols[i]}"></div></div></div>'
        for i, (cl, cc, cp) in enumerate(data["circadian"])
    )
    peak_m = data["peak_month"] or 1
    mpeak = max(data["monthly"]) if any(data["monthly"]) else 0
    p3 = (
        f'<div class="card bt" id="bt-03" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(3, "节奏效率")
        + '<div class="bt-hero aurora-p3" style="height:224px;padding:18px 22px;display:grid;grid-template-columns:1.05fr 1.2fr 0.85fr;gap:16px;align-items:center">'
        '<div><div style="font-size:18px;font-weight:800;color:#A5B4FC">个人专注高峰</div>'
        f'<div class="tnum" style="font-size:92px;font-weight:900;line-height:1.02">{data["peak_hour"]:02d}:00</div>'
        f'<div style="font-size:18px;font-weight:800;color:#6EE7B7;margin-top:4px">连击 {data["longest_streak"] or data["active_days"]} 天 · {data["peak_weekday_zh"]}最忙</div></div>'
        f'<div style="background:rgba(15,23,42,0.55);border:1px solid rgba(255,255,255,0.20);backdrop-filter:blur(12px);border-radius:18px;padding:12px 16px"><div style="font-size:18px;font-weight:900;margin-bottom:6px">昼夜精力分布</div>{bt_circ}</div>'
        '<div style="background:rgba(15,23,42,0.62);border:1px solid rgba(125,211,252,0.32);backdrop-filter:blur(12px);border-radius:18px;padding:14px 16px">'
        '<div style="font-size:17px;font-weight:800;color:#7DD3FC">全年最忙一日</div>'
        f'<div class="tnum" style="font-size:56px;font-weight:900;line-height:1.08;margin:4px 0">{data["max_daily"]:,}<span style="font-size:18px;font-weight:700;color:#CBD5E1"> 次</span></div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:19px;font-weight:800;color:#6EE7B7">{_esc(data["busiest_date"] or "—")}</div></div>'
        '</div>'
        '<div class="bt-glass" style="padding:14px 20px">'
        '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px">'
        f'<span style="font-size:23px;font-weight:900">年度每日协作热力图</span><span style="background:#ECFDF5;color:#059669;padding:5px 14px;border-radius:99px;font-size:17px;font-weight:800">活跃 {data["active_days"]} 天 · 日均 {data["sessions_per_day"]:.1f} 次</span></div>'
        f'<div style="height:210px">{_svg_heatmap(data["daily_counts"], data["year"], bt_heat, "#526278", radius=4, glow_col="rgba(5,150,105,0.45)")}</div></div>'
        '<div style="display:grid;grid-template-columns:1.65fr 1fr;gap:14px;height:256px">'
        '<div class="bt-glass" style="padding:12px 16px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2px"><span style="font-size:22px;font-weight:900">12 个月活跃节奏</span><span style="background:#EFF6FF;color:#2563EB;padding:4px 13px;border-radius:99px;font-size:17px;font-weight:800">{peak_m}月 {mpeak}次</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_monthly_trend(data["monthly"], "#2563EB", "#93C5FD", "#4F46E5", "#526278", radius=6)}</div></div>'
        '<div class="bt-glass" style="padding:12px 16px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:2px"><span style="font-size:22px;font-weight:900">星期偏好</span><span style="font-size:18px;font-weight:800;color:#4F46E5">{data["peak_weekday_zh"]}</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_weekday_bars(data["weekdays"], "#4F46E5", "#C7D2FE", "#526278", radius=6)}</div></div>'
        '</div>'
        '<div style="display:grid;grid-template-columns:0.84fr 1.16fr;gap:14px;height:300px">'
        '<div class="bt-glass" style="padding:12px 16px;display:flex;flex-direction:column;align-items:center">'
        '<div style="width:100%;font-size:22px;font-weight:900">24 小时极光光环钟</div>'
        f'<div style="width:242px;height:242px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "bento")}</div></div>'
        '<div class="bt-glass" style="padding:12px 18px;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        f'<div><div style="font-size:22px;font-weight:900">Token 流向与缓存</div><div style="font-size:16px;font-weight:800;color:#059669;margin-top:2px">缓存省 {_esc(_fmt(data["cached_tokens"], loc))} · 约 {_esc(data["est_saved_str"])}</div></div>'
        f'<img src="{prism_img}" style="width:56px;height:56px;border-radius:14px;object-fit:cover"/></div>'
        f'<div style="flex:1;min-height:0;display:flex;align-items:center">{_svg_token_sankey(data["input_tokens"], data["cached_tokens"], data["output_tokens"], data["reasoning_tokens"], loc)}</div>'
        '</div></div>'
        '<div class="bt-footer"><span>仅含本地聚合统计 · 极简瓷光工作台</span><span style="color:#2563EB">右滑查看 04 年度收官 →</span></div>'
        '</div>'
    )

    # ---- Bento Page 04 ----
    b_styles = [("#2563EB","#EFF6FF"),("#059669","#ECFDF5"),("#EA580C","#FFF7ED"),("#4F46E5","#EEF2FF"),("#D97706","#FEF3C7"),("#0284C7","#E0F2FE")]
    bt_badges = "".join(
        f'<div style="background:#F8FAFC;border:1.2px solid #E2E8F0;border-radius:18px;padding:12px 14px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;align-items:center;gap:10px"><span style="display:inline-flex;padding:8px;border-radius:12px;background:{bg}">{_svg_icon(k, 21, col)}</span>'
        f'<span style="font-size:20px;font-weight:900">{_esc(bt)}</span></div>'
        f'<div style="border-top:1px solid #E2E8F0;padding-top:8px;margin-top:8px;font-size:16px;font-weight:800;color:{col}">{_esc(bs)}</div></div>'
        for (k, bt, bs), (col, bg) in zip(data["rich_badges"], b_styles)
    )
    p4 = (
        f'<div class="card bt" id="bt-04" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(4, "年度收官")
        + '<div class="bt-hero aurora-p4" style="height:266px;padding:20px 24px;display:flex;justify-content:space-between;align-items:center">'
        '<div style="max-width:675px">'
        f'<span style="background:rgba(16,185,129,0.24);border:1px solid rgba(52,211,153,0.48);color:#A7F3D0;padding:5px 15px;border-radius:99px;font-size:17px;font-weight:800">{data["year"]} 年度工作签名 · LV.{data["rpg_level"]}</span>'
        f'<div style="font-size:52px;font-weight:900;line-height:1.12;margin:10px 0 8px">{_esc(data["personality"])}</div>'
        f'<div style="font-size:20px;font-weight:800;color:#C7D2FE">{_esc(data["analogy_line"])}</div>'
        '<div style="display:flex;gap:10px;margin-top:14px">'
        f'<span style="background:rgba(37,99,235,0.42);color:#DBEAFE;padding:6px 15px;border-radius:99px;font-size:18px;font-weight:800">Token {_esc(_fmt(data["tokens"], loc))}</span>'
        f'<span style="background:rgba(79,70,229,0.42);color:#E0E7FF;padding:6px 15px;border-radius:99px;font-size:18px;font-weight:800">{data["sessions"]:,} 会话</span>'
        f'<span style="background:rgba(5,150,105,0.42);color:#D1FAE5;padding:6px 15px;border-radius:99px;font-size:18px;font-weight:800">省约 {_esc(data["est_saved_str"])}</span>'
        '</div></div>'
        '<div class="bt-holo-wrap" style="width:222px;height:224px"><div class="bt-holo-inner">'
        '<div style="font-size:15px;font-weight:800;color:#A5B4FC">全息战力评级</div>'
        f'<div class="tnum" style="font-size:74px;font-weight:900;line-height:1;background:linear-gradient(135deg,#A7F3D0,#7DD3FC,#E9D5FF);-webkit-background-clip:text;-webkit-text-fill-color:transparent">{_esc(data["rank_code"])}</div>'
        f'<div style="font-size:18px;font-weight:800;color:#fff">{_esc(data["rank_title"])}</div>'
        f'<div style="height:8px;border-radius:99px;background:rgba(255,255,255,0.14);overflow:hidden"><div style="height:100%;width:{data["radar_avg"]}%;background:linear-gradient(90deg,#34D399,#38BDF8)"></div></div>'
        '</div></div></div>'
        '<div style="display:grid;grid-template-columns:0.88fr 1.12fr;gap:14px;height:520px">'
        '<div class="bt-glass" style="padding:14px 16px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:center"><span style="font-size:23px;font-weight:900">五维能力雷达</span><span style="background:#EFF6FF;color:#2563EB;padding:4px 13px;border-radius:99px;font-size:17px;font-weight:800">均分 {data["radar_avg"]}</span></div>'
        f'<div style="flex:1;min-height:0;display:flex;align-items:center">{_svg_radar(data["radar_axes"], "#2563EB", "#4F46E5", "#0EA5E9", "#B8C4D8", "#0F172A", "#2563EB")}</div>'
        '<div style="font-size:14px;color:#64748B;text-align:center;font-weight:700">由本机真实平台、缓存、工具与连击数据合成</div></div>'
        '<div class="bt-glass" style="padding:14px 16px;display:flex;flex-direction:column">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><span style="font-size:23px;font-weight:900">年度成就徽章墙</span><span style="font-size:18px;font-weight:800;color:#059669">解锁 6/6</span></div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;flex:1">{bt_badges}</div></div>'
        '</div>'
        '<div class="bt-glass" style="padding:16px 22px;height:282px;display:flex;justify-content:space-between;align-items:center">'
        '<div style="flex:1;padding-right:20px">'
        '<div style="display:flex;align-items:center;gap:12px;margin-bottom:12px">'
        '<span style="width:14px;height:14px;border-radius:50%;background:#059669;box-shadow:0 0 10px #059669"></span>'
        '<span style="font-size:24px;font-weight:900">隐私与本地优先验证</span>'
        '<span style="background:#ECFDF5;color:#059669;padding:5px 14px;border-radius:99px;font-size:17px;font-weight:800">0 字节云端上传</span></div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px 24px;border-top:1px solid #E2E8F0;padding-top:14px">'
        '<div><div style="font-size:15px;font-weight:700;color:#64748B">原始文件</div><div style="font-size:20px;font-weight:800">严格只读访问</div></div>'
        '<div><div style="font-size:15px;font-weight:700;color:#64748B">网络状态</div><div style="font-size:20px;font-weight:800">默认完全离线</div></div>'
        '<div><div style="font-size:15px;font-weight:700;color:#64748B">敏感过滤</div><div style="font-size:20px;font-weight:800">自动跳过密钥凭证</div></div>'
        '<div><div style="font-size:15px;font-weight:700;color:#64748B">输出范围</div><div style="font-size:20px;font-weight:800">仅聚合统计无正文</div></div>'
        '</div></div>'
        f'<img src="{vault_img}" style="width:196px;height:196px;border-radius:22px;object-fit:cover;flex-shrink:0"/>'
        '</div>'
        '<div class="bt-footer"><span>仅含本地聚合统计 · 极简瓷光工作台</span><span style="color:#059669">完 · 四联全套年报</span></div>'
        '</div>'
    )
    return [p1, p2, p3, p4]


def _build_tm_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]

    def _tm_wrap(page: int, cmd: str, tab_name: str, body: str) -> str:
        tabs = [("01", "总览"), ("02", "阵营"), ("03", "节奏"), ("04", "收官")]
        tab_html = "".join(
            f'<span style="padding:0 12px;display:flex;align-items:center;{"background:#238636;color:#fff" if i + 1 == page else "color:#8B949E"}">{n}:{t}</span>'
            for i, (n, t) in enumerate(tabs)
        )
        return (
            f'<div class="card tm" id="tm-0{page}">'
            + GRAIN_SVG
            + '<div class="tm-win">'
            + '<div class="tm-titlebar">'
            '<div class="tm-dots"><i style="background:#FF5F56"></i><i style="background:#FFBD2E"></i><i style="background:#27C93F"></i>'
            f'<span style="margin-left:10px;font-size:16px;font-weight:800;color:#C9D1D9">root@local:~/agent-wrapped — zsh ({tab_name})</span></div>'
            f'<div style="display:flex;gap:12px;font-size:15px;font-weight:800"><span style="color:#3FB950">● OFFLINE</span><span style="color:#FBBF24">CACHE {data["cache_pct"]}%</span><span style="color:#38BDF8">0{page}/04</span></div>'
            '</div>'
            '<div class="tm-body">'
            f'<div class="tm-prompt"><span style="color:#39FF14">❯</span><span style="color:#38BDF8">agent-wrapped</span><span style="color:#E6EDF3">{_esc(cmd)}</span>'
            '<span style="display:inline-block;width:10px;height:20px;background:#39FF14;margin-left:2px;box-shadow:0 0 8px #39FF14"></span></div>'
            + body
            + '</div>'
            '<div class="tm-statusbar">'
            f'<div style="display:flex;align-items:stretch"><span class="tm-seg" style="background:#38BDF8;color:#06090F">NORMAL</span>{tab_html}</div>'
            f'<div style="display:flex;align-items:stretch"><span class="tm-seg" style="color:#8B949E">utf-8</span><span class="tm-seg" style="background:#182332;color:#3FB950">0B UPLOAD</span><span class="tm-seg" style="background:#FBBF24;color:#06090F">{data["year"]}</span></div>'
            '</div></div></div>'
        )

    # ---- Terminal Page 01: fastfetch + btop KPI TUI ----
    palette_blocks = "".join(
        f'<i style="display:inline-block;width:24px;height:14px;background:{c}"></i>'
        for c in ("#FF5F56", "#39FF14", "#FBBF24", "#38BDF8", "#C084FC", "#2DD4BF", "#E6EDF3", "#48566A")
    )
    kpis = [
        ("01", "会话总数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次", "#39FF14", 94),
        ("02", "消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条", "#38BDF8", 86),
        ("03", "工具调用", f"{data['tool_calls']:,}", f"场均 {data['tools_per_session']:.1f} 次", "#FBBF24", 92),
        ("04", "活跃天数", f"{data['active_days']:,} 天", f"最长连击 {data['longest_streak'] or data['active_days']} 天", "#C084FC", min(100, int(100 * (data["longest_streak"] or 1) / max(1, data["active_days"])))),
        ("05", "单日峰值", f"{data['max_daily']:,} 次", f"{data['busiest_date'] or '—'}", "#FB7185", 88),
        ("06", "缓存省算力", data["est_saved_str"], f"命中 {data['cache_pct']}% · 净值 {data['est_net_str']}", "#2DD4BF", max(12, data["cache_pct"])),
    ]
    tm_kpis = "".join(
        f'<div class="tm-box" style="padding:18px 18px 14px">'
        f'<span class="tm-box-tag" style="color:{c}">[{num}] {lbl}</span>'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-top:2px">'
        f'<span class="tnum" style="font-size:{48 if len(val) >= 7 else 56}px;font-weight:900;color:{c};text-shadow:0 0 18px {c}44;line-height:1.08">{_esc(val)}</span>'
        f'<span style="font-size:16px;font-weight:700;color:#8B949E;font-family:var(--font-sans)">{_esc(sub)}</span></div>'
        f'<div class="tm-bar-track" style="margin-top:10px"><div style="height:100%;width:{pct}%;background:linear-gradient(90deg,{c}99,{c})"></div></div>'
        '</div>'
        for num, lbl, val, sub, c, pct in kpis
    )
    tm_tags = "".join(
        f'<span style="background:rgba(56,189,248,0.12);border:1px solid {c};color:{c};padding:6px 14px;border-radius:6px;font-size:17px;font-weight:800;font-family:var(--font-sans)">{_esc(t)}</span>'
        for t, c in zip(data["tags"], ("#39FF14", "#38BDF8", "#FBBF24", "#C084FC", "#2DD4BF", "#FB7185"))
    )
    p1 = _tm_wrap(
        1, f" --year {data['year']} --offline --tui", "01:封面总览",
        '<div class="tm-box glow-g" style="padding:20px 22px 16px;margin-top:6px;display:grid;grid-template-columns:250px 1fr;gap:22px;align-items:center">'
        '<span class="tm-box-tag g">┌─ fastfetch // AGENT-WRAPPED ─┐</span>'
        '<div style="background:#080D14;border:1.5px solid #24354B;border-radius:10px;padding:14px 12px;text-align:center;overflow:hidden">'
        '<pre style="font-size:11.5px;line-height:1.28;color:#39FF14;font-weight:900;text-shadow:0 0 10px rgba(57,255,20,0.45);margin-bottom:10px">'
        '╔══════════════════╗\n'
        '║  ▄▄▄  ▄   ▄  ▄▄  ║\n'
        '║ █▄▄█ █ █ █ ▀▄▄▀ ║\n'
        '║ █  █  ▀▄▀  ▄██▄ ║\n'
        '╚══ WRAPPED 2026 ══╝</pre>'
        f'<div style="font-size:16px;font-weight:900;color:#38BDF8;margin-bottom:8px">LV.{data["rpg_level"]} · RANK {data["rank_code"]}</div>'
        f'<div style="display:flex;justify-content:center;gap:2px">{palette_blocks}</div>'
        '</div>'
        '<div>'
        '<div style="font-size:18px;font-weight:800;color:#8B949E;font-family:var(--font-sans)">全年累计处理 Token 总量 (TOTAL_TOKENS)</div>'
        f'<div class="tnum" style="font-size:106px;font-weight:900;line-height:1.04;color:#39FF14;text-shadow:0 0 28px rgba(57,255,20,0.38);margin:4px 0 8px">{_esc(_fmt(data["tokens"], loc))}</div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:6px 16px;font-size:17px;font-weight:700;font-family:var(--font-sans)">'
        f'<div><span style="color:#38BDF8">EXACT:</span> <span class="tnum">{data["tokens"]:,}</span></div>'
        f'<div><span style="color:#38BDF8">TOP:</span> <span style="color:#FBBF24">{_esc(data["top_agent"])} ({data["top_agent_pct"]}%)</span></div>'
        f'<div><span style="color:#38BDF8">AGENTS:</span> {data["agent_count"]} 个本地平台</div>'
        f'<div><span style="color:#38BDF8">PEAK:</span> {data["peak_hour"]:02d}:00 · {data["peak_weekday_zh"]}</div>'
        '</div>'
        '<div style="margin-top:12px;padding:9px 14px;background:rgba(57,255,20,0.09);border-left:4px solid #39FF14;font-size:19px;font-weight:800;font-family:var(--font-sans);color:#E6EDF3">'
        f'{_esc(data["analogy_line"])}</div>'
        '</div></div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px 14px;margin-top:6px">{tm_kpis}</div>'
        '<div class="tm-box glow-c" style="padding:20px 20px 16px;margin-top:6px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        f'<span class="tm-box-tag">┌─ cat ~/.agent_persona.env ─┐</span>'
        '<div style="display:flex;flex-direction:column;gap:8px;font-size:18px;font-weight:800">'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">ROLE=</span><span style="color:#E6EDF3;font-family:var(--font-sans)">"{_esc(data["personality"])} · {_esc(data["rank_title"])}"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">DEEPEST_SESSION=</span><span style="color:#FBBF24;font-family:var(--font-sans)">"{data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))} ({_esc(data["max_tokens_agent"])})"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">LATEST_NIGHT=</span><span style="color:#C084FC;font-family:var(--font-sans)">"凌晨 {_esc(data["latest_night_time"] or "—")}"</span>  <span style="color:#8B949E">SAVED=</span><span style="color:#2DD4BF">"{_esc(data["est_saved_str"])}"</span></div>'
        '</div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:10px;padding-top:12px;border-top:1px dashed #24354B">{tm_tags}</div>'
        '</div>'
    )

    # ---- Terminal Page 02: htop process list + models + tools ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    t_cols = ["#39FF14", "#38BDF8", "#FBBF24", "#C084FC", "#2DD4BF"]
    proc_rows = []
    for i, item in enumerate(agents[:5]):
        pct = int(round(100 * item["sessions"] / tot_s))
        w_pct = max(6, round(100 * item["sessions"] / max_s, 1))
        c = t_cols[i % 5]
        proc_rows.append(
            '<div style="display:grid;grid-template-columns:72px 210px 1fr 118px 118px;align-items:center;gap:12px;padding:11px 0;border-bottom:1px dashed #223044">'
            f'<span class="tnum" style="color:#8B949E;font-size:17px">100{i + 1}</span>'
            f'<div><div style="font-size:22px;font-weight:900;color:{c}">{_esc(item["agent"])}</div><div class="tnum" style="font-size:15px;color:#8B949E;font-family:var(--font-sans)">{_esc(_fmt(item["tools"], loc))} 工具 · {_esc(_fmt(item["messages"], loc))} 消息</div></div>'
            f'<div class="tm-bar-track" style="height:16px"><div style="height:100%;width:{w_pct}%;background:linear-gradient(90deg,{c}88,{c})"></div></div>'
            f'<span class="tnum" style="text-align:right;font-size:18px;font-weight:800;color:#E6EDF3">{item["sessions"]:,} ({pct}%)</span>'
            f'<span class="tnum" style="text-align:right;font-size:21px;font-weight:900;color:{c}">{_esc(_fmt(item["tokens"], loc))}</span>'
            '</div>'
        )
    mod_lines = "".join(
        f'<div style="display:flex;justify-content:space-between;align-items:center;padding:9px 12px;background:#0C131D;border:1px solid #223044;border-radius:6px">'
        f'<span style="font-size:18px;font-weight:800;color:{"#39FF14" if i==0 else "#E6EDF3"}"><span style="color:#8B949E;margin-right:8px">-rwx</span>{_esc(m)}</span>'
        f'<span style="font-size:15px;font-weight:900;color:{"#39FF14" if i==0 else "#38BDF8"}">#0{i + 1}</span></div>'
        for i, m in enumerate(data["top_models"][:4])
    )
    topics = data["topics"][:4]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    tp_lines = "".join(
        f'<div style="display:grid;grid-template-columns:88px 1fr 56px;align-items:center;gap:10px;font-family:var(--font-sans)">'
        f'<span style="font-size:19px;font-weight:800">{_esc(tl)}</span>'
        f'<div class="tm-bar-track" style="height:13px"><div style="height:100%;width:{max(6, round(100 * tc / max_tp, 1))}%;background:{t_cols[i % 5]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:18px;font-weight:900;color:{t_cols[i % 5]}">{int(round(100 * tc / tot_tp))}%</span></div>'
        for i, (tl, tc) in enumerate(topics)
    )
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    tool_lines = "".join(
        f'<div style="margin-bottom:11px"><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:5px">'
        f'<span style="font-size:20px;font-weight:900;color:#E6EDF3"><span style="color:#39FF14">$ </span>{_esc(tn)}</span>'
        f'<span class="tnum" style="font-size:19px;font-weight:900;color:{t_cols[i % 5]}">{tc:,} 次</span></div>'
        f'<div class="tm-bar-track" style="height:12px"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;background:{t_cols[i % 5]}"></div></div></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    p2 = _tm_wrap(
        2, " top --agents --models --tools", "02:阵营兵器",
        '<div class="tm-box glow-g" style="padding:16px 20px 12px;margin-top:6px">'
        '<span class="tm-box-tag g">┌─ htop // AGENT PROCESS TABLE (SORT: SESSIONS) ─┐</span>'
        '<div style="display:grid;grid-template-columns:72px 210px 1fr 118px 118px;gap:12px;font-size:15px;font-weight:900;color:#06090F;background:#3FB950;padding:5px 8px;border-radius:4px;margin-bottom:4px">'
        '<span>PID</span><span>AGENT</span><span>CPU / LOAD</span><span style="text-align:right">SESS</span><span style="text-align:right">TOKENS</span></div>'
        + "".join(proc_rows)
        + f'<div style="display:flex;justify-content:space-between;margin-top:10px;font-size:17px;font-weight:800;font-family:var(--font-sans);color:#8B949E">'
        f'<span>主力进程：<b style="color:#39FF14">{_esc(data["top_agent"])}</b> ({data["top_agent_pct"]}%)</span>'
        f'<span>最深单次进程：<b style="color:#FBBF24">{data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))}</b></span></div>'
        '</div>'
        '<div style="display:grid;grid-template-columns:0.98fr 1.02fr;gap:14px;flex:1;margin-top:6px">'
        '<div style="display:flex;flex-direction:column;gap:16px">'
        f'<div class="tm-box" style="padding:18px 16px 14px"><span class="tm-box-tag">┌─ ls -la /models ─┐</span><div style="display:flex;flex-direction:column;gap:9px">{mod_lines}</div></div>'
        f'<div class="tm-box" style="padding:18px 16px 14px;flex:1;display:flex;flex-direction:column;justify-content:space-between"><span class="tm-box-tag m">┌─ cat topics.dna ─┐</span><div style="display:flex;flex-direction:column;gap:16px;margin-top:6px">{tp_lines}</div></div>'
        '</div>'
        '<div class="tm-box glow-c" style="padding:18px 18px 12px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<span class="tm-box-tag y">┌─ history | top 6 tools (场均 {data["tools_per_session"]:.1f} 次) ─┐</span>'
        f'<div style="margin-top:6px">{tool_lines}</div>'
        f'<div style="border-top:1px dashed #24354B;padding-top:8px;font-size:16px;color:#38BDF8;font-weight:800">TOTAL_EXECUTIONS = {data["tool_calls"]:,} ({_esc(_fmt(data["tool_calls"], loc))})</div>'
        '</div></div>'
    )

    # ---- Terminal Page 03: btop rhythm + phosphor matrix heatmap + df -h tokens ----
    tm_heat = ["#141D28", "#0E4429", "#006D32", "#26A641", "#39D353"]
    c_cols = ["#38BDF8", "#C084FC", "#39FF14"]
    circ_bars = "".join(
        f'<div style="margin-bottom:7px"><div style="display:flex;justify-content:space-between;font-size:17px;font-weight:800;font-family:var(--font-sans)">'
        f'<span>{cl}</span><span class="tnum" style="color:{c_cols[i]}">{cp}% ({cc:,})</span></div>'
        f'<div class="tm-bar-track" style="height:8px;margin-top:3px"><div style="height:100%;width:{max(5, cp)}%;background:{c_cols[i]}"></div></div></div>'
        for i, (cl, cc, cp) in enumerate(data["circadian"])
    )
    peak_m = data["peak_month"] or 1
    mpeak = max(data["monthly"]) if any(data["monthly"]) else 0
    df_parts = [
        ("/cache", "缓存命中", data["cached_tokens"], "#39FF14"),
        ("/input", "原始输入", data["input_tokens"], "#38BDF8"),
        ("/output", "模型输出", data["output_tokens"], "#C084FC"),
        ("/reason", "深度推理", data["reasoning_tokens"], "#FBBF24"),
    ]
    df_rows = "".join(
        f'<div style="margin-bottom:10px"><div style="display:flex;justify-content:space-between;font-size:18px;font-weight:800">'
        f'<span><span style="color:{c}">{mnt}</span> <span style="color:#8B949E;font-family:var(--font-sans)">{lbl} ({int(round(100 * v / data["tok_sum"]))}%)</span></span>'
        f'<span class="tnum" style="color:{c};font-size:20px">{_esc(_fmt(v, loc))}</span></div>'
        f'<div class="tm-bar-track" style="height:10px;margin-top:4px"><div style="height:100%;width:{max(3, round(100 * v / data["tok_sum"], 1))}%;background:{c}"></div></div></div>'
        for mnt, lbl, v, c in df_parts
    )
    p3 = _tm_wrap(
        3, " rhythm --tz=local --heatmap --df", "03:节奏效率",
        '<div class="tm-box glow-c" style="padding:16px 18px 12px;margin-top:6px;display:grid;grid-template-columns:1fr 1.2fr 0.85fr;gap:16px;align-items:center">'
        '<span class="tm-box-tag">┌─ btop // CIRCADIAN MONITOR ─┐</span>'
        '<div><div style="font-size:16px;color:#38BDF8;font-weight:800">PEAK_HOUR (LOCAL)</div>'
        f'<div class="tnum" style="font-size:84px;font-weight:900;line-height:1.02;color:#39FF14;text-shadow:0 0 24px rgba(57,255,20,0.35)">{data["peak_hour"]:02d}:00</div>'
        f'<div style="font-size:17px;font-weight:800;color:#FBBF24;font-family:var(--font-sans);margin-top:4px">连击 {data["longest_streak"] or data["active_days"]} 天 · {data["peak_weekday_zh"]}最忙</div></div>'
        f'<div style="background:#0A1018;border:1px solid #223044;border-radius:8px;padding:10px 14px">{circ_bars}</div>'
        '<div style="background:#0A1018;border:1px solid rgba(251,191,36,0.45);border-radius:8px;padding:12px 14px">'
        '<div style="font-size:15px;color:#FBBF24;font-weight:800">[MAX_BURST]</div>'
        f'<div class="tnum" style="font-size:50px;font-weight:900;line-height:1.08;color:#E6EDF3">{data["max_daily"]:,}<span style="font-size:16px;color:#8B949E"> 次</span></div>'
        f'<div class="tnum" style="font-size:17px;font-weight:800;color:#39FF14">{_esc(data["busiest_date"] or "—")}</div></div>'
        '</div>'
        '<div class="tm-box glow-g" style="padding:16px 16px 10px;margin-top:4px">'
        f'<span class="tm-box-tag g">┌─ DAILY HEATMAP // 活跃 {data["active_days"]} 天 · 日均 {data["sessions_per_day"]:.1f} 次 ─┐</span>'
        f'<div style="height:202px">{_svg_heatmap(data["daily_counts"], data["year"], tm_heat, "#8B949E", radius=3, glow_col="rgba(57,211,83,0.55)")}</div></div>'
        '<div style="display:grid;grid-template-columns:1.65fr 1fr;gap:14px;height:242px;margin-top:4px">'
        '<div class="tm-box" style="padding:16px 14px 8px;display:flex;flex-direction:column">'
        f'<span class="tm-box-tag">┌─ MONTHLY ({peak_m}月峰值 {mpeak}次) ─┐</span>'
        f'<div style="flex:1;min-height:0">{_svg_monthly_trend(data["monthly"], "#39FF14", "#1F6FEB", "#38BDF8", "#8B949E", radius=3)}</div></div>'
        '<div class="tm-box" style="padding:16px 14px 8px;display:flex;flex-direction:column">'
        f'<span class="tm-box-tag m">┌─ WEEKDAY ({data["peak_weekday_zh"]}) ─┐</span>'
        f'<div style="flex:1;min-height:0">{_svg_weekday_bars(data["weekdays"], "#C084FC", "#24354B", "#8B949E", radius=3)}</div></div>'
        '</div>'
        '<div style="display:grid;grid-template-columns:0.84fr 1.16fr;gap:14px;height:276px;margin-top:4px">'
        '<div class="tm-box" style="padding:16px 14px 8px;display:flex;flex-direction:column;align-items:center">'
        '<span class="tm-box-tag g">┌─ 24H OSCILLOSCOPE ─┐</span>'
        f'<div style="width:236px;height:236px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "terminal")}</div></div>'
        '<div class="tm-box glow-g" style="padding:16px 18px 10px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<span class="tm-box-tag y">┌─ df -h /tokens (省 ≈ {_esc(data["est_saved_str"])}) ─┐</span>'
        f'<div style="margin-top:4px">{df_rows}</div>'
        '</div></div>'
    )

    # ---- Terminal Page 04: gpg --verify + radar + 6 achievements + sha256 manifest ----
    tm_bcols = ["#39FF14", "#38BDF8", "#FBBF24", "#C084FC", "#2DD4BF", "#FB7185"]
    tm_badges = "".join(
        f'<div style="background:#0B111A;border:1px solid #24354B;border-left:4px solid {tm_bcols[i]};border-radius:8px;padding:10px 13px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;align-items:center;gap:8px;font-family:var(--font-sans)"><span style="color:{tm_bcols[i]};font-family:var(--font-mono);font-size:14px;font-weight:900">[OK]</span>'
        f'<span style="font-size:19px;font-weight:900;color:#E6EDF3">{_esc(bt)}</span></div>'
        f'<div style="font-size:16px;font-weight:800;color:{tm_bcols[i]};font-family:var(--font-sans);margin-top:6px">{_esc(bs)}</div></div>'
        for i, (_, bt, bs) in enumerate(data["rich_badges"])
    )
    p4 = _tm_wrap(
        4, " verify --signature --export", "04:年度收官",
        '<div class="tm-box glow-g" style="padding:18px 22px 16px;margin-top:6px;display:flex;justify-content:space-between;align-items:center">'
        '<span class="tm-box-tag g">┌─ USER_SIGNATURE // ANNUAL PROFILE ─┐</span>'
        '<div style="max-width:660px;font-family:var(--font-sans)">'
        f'<div style="font-size:17px;font-weight:800;color:#38BDF8;font-family:var(--font-mono)">ROLE_CLASS :: LV.{data["rpg_level"]} · {data["year"]}</div>'
        f'<div style="font-size:50px;font-weight:900;color:#E6EDF3;line-height:1.12;margin:6px 0">{_esc(data["personality"])}</div>'
        f'<div style="font-size:20px;font-weight:800;color:#39FF14">{_esc(data["analogy_line"])}</div>'
        f'<div style="font-size:18px;font-weight:700;color:#8B949E;margin-top:8px">{data["sessions"]:,} 会话 · {data["active_days"]} 活跃日 · 缓存省约 <b style="color:#FBBF24">{_esc(data["est_saved_str"])}</b></div>'
        '</div>'
        '<div style="width:214px;background:#080E15;border:2px solid #39FF14;border-radius:12px;padding:12px 14px;text-align:center;box-shadow:0 0 24px rgba(57,255,20,0.22)">'
        '<div style="font-size:14px;font-weight:800;color:#38BDF8">SYSTEM RANK</div>'
        f'<div class="tnum" style="font-size:70px;font-weight:900;line-height:1.02;color:#39FF14;text-shadow:0 0 20px rgba(57,255,20,0.5);margin:4px 0">{_esc(data["rank_code"])}</div>'
        f'<div style="font-size:17px;font-weight:800;color:#E6EDF3;font-family:var(--font-sans)">{_esc(data["rank_title"])}</div>'
        f'<div class="tm-bar-track" style="height:8px;margin-top:8px"><div style="height:100%;width:{data["radar_avg"]}%;background:linear-gradient(90deg,#38BDF8,#39FF14)"></div></div>'
        '</div></div>'
        '<div style="display:grid;grid-template-columns:0.88fr 1.12fr;gap:14px;height:492px;margin-top:6px">'
        '<div class="tm-box" style="padding:16px 12px 10px;display:flex;flex-direction:column">'
        f'<span class="tm-box-tag">┌─ RADAR // AVG {data["radar_avg"]}/100 ─┐</span>'
        f'<div style="flex:1;min-height:0;display:flex;align-items:center">{_svg_radar(data["radar_axes"], "#39FF14", "#39FF14", "#38BDF8", "#304258", "#E6EDF3", "#38BDF8")}</div></div>'
        '<div class="tm-box" style="padding:18px 14px 12px;display:flex;flex-direction:column">'
        '<span class="tm-box-tag y">┌─ ls /achievements/ (6/6 UNLOCKED) ─┐</span>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;flex:1;margin-top:4px">{tm_badges}</div></div>'
        '</div>'
        '<div class="tm-box glow-c" style="padding:20px 22px 16px;margin-top:6px;flex:1;display:flex;justify-content:space-between;align-items:center">'
        '<span class="tm-box-tag g">┌─ sha256sum --check privacy.manifest ─┐</span>'
        '<div style="flex:1;padding-right:18px;font-size:18px;line-height:1.72;font-weight:800">'
        '<div><span style="color:#39FF14">[PASS]</span> READ_ONLY_FS=true <span style="color:#8B949E;font-family:var(--font-sans)">（原始日志严格只读）</span></div>'
        '<div><span style="color:#39FF14">[PASS]</span> NETWORK_OFFLINE=true <span style="color:#8B949E;font-family:var(--font-sans)">（默认完全离线零上传）</span></div>'
        '<div><span style="color:#39FF14">[PASS]</span> SECRET_FILTER=active <span style="color:#8B949E;font-family:var(--font-sans)">（自动跳过密钥与凭证）</span></div>'
        f'<div style="font-size:15px;color:#8B949E">SHA256: <span style="color:#38BDF8">{abs(hash((data["tokens"], data["sessions"], data["year"]))):016x}</span>  manifest: <span style="color:#39FF14">OK</span></div>'
        f'<div style="margin-top:6px;color:#38BDF8">TOTAL_TOKENS = <b style="color:#39FF14;font-size:26px">{_esc(_fmt(data["tokens"], loc))}</b> <span style="color:#8B949E">({data["tokens"]:,})</span></div>'
        '</div>'
        '<div style="display:flex;flex-direction:column;align-items:center;gap:8px;background:#070B11;border:1.5px solid #263549;padding:14px;border-radius:10px">'
        f'{_svg_datamatrix(data["tokens"] + data["sessions"], 124, "#39FF14")}'
        f'<span style="font-size:14px;color:#38BDF8;font-weight:800">VERIFIED // {data["year"]}</span></div>'
        '</div>'
    )
    return [p1, p2, p3, p4]


def build_deck_html(report: Mapping[str, Any], themes: tuple[str, ...] = THEMES) -> str:
    """Build a 100% offline standalone HTML document containing all selected theme decks."""
    data = _enrich_data(report)
    rows_html: list[str] = []
    for theme in themes:
        if theme == "Editorial":
            pages = _build_ed_pages(data)
        elif theme == "Receipt":
            pages = _build_rc_pages(data)
        elif theme == "Terminal":
            pages = _build_tm_pages(data)
        else:
            pages = _build_bt_pages(data)
        rows_html.append(f'<div class="theme-row" data-theme="{theme}">{"".join(pages)}</div>')

    return (
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"/>'
        f'<title>智能体年鉴 {data["year"]} · Agent Wrapped</title>'
        f'<style>{BASE_CSS}</style></head><body>'
        f'<div class="deck-stage">{"".join(rows_html)}</div></body></html>'
    )


def _find_chromium_binary() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        shutil.which("msedge"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    ]
    for c in candidates:
        if c and Path(c).exists():
            return str(c)
    return None


def _render_via_playwright(
    html_path: Path,
    card_targets: list[tuple[str, Path]],
) -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return False

    browser_bin = _find_chromium_binary()
    try:
        with sync_playwright() as p:
            launch_kwargs: dict[str, Any] = {"headless": True}
            if browser_bin:
                launch_kwargs["executable_path"] = browser_bin
            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            page.evaluate("document.body.classList.add('capture-mode')")
            page.wait_for_timeout(120)
            for dom_id, target_path in card_targets:
                raw_tmp = target_path.with_suffix(".2x.png")
                loc = page.locator(f"#{dom_id}")
                loc.scroll_into_view_if_needed()
                loc.screenshot(path=str(raw_tmp), type="png")
                with Image.open(raw_tmp) as im:
                    im.convert("RGB").resize((W, H), Image.Resampling.LANCZOS).save(target_path, "PNG", optimize=True)
                raw_tmp.unlink(missing_ok=True)
            browser.close()
        return True
    except Exception:
        return False


def _render_single_via_browser_cli(html_doc: str, target_path: Path, browser_bin: str) -> bool:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            html_f = Path(tmp) / "card.html"
            raw_png = Path(tmp) / "raw.png"
            html_f.write_text(html_doc, encoding="utf-8")
            cmd = [
                browser_bin,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=2",
                f"--window-size={W},{H}",
                f"--screenshot={raw_png}",
                html_f.resolve().as_uri(),
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=30, check=False)
            if res.returncode != 0 or not raw_png.exists():
                return False
            with Image.open(raw_png) as im:
                im.convert("RGB").resize((W, H), Image.Resampling.LANCZOS).save(target_path, "PNG", optimize=True)
            return True
    except Exception:
        return False


def export_html_card_series(
    report: Mapping[str, Any],
    output_dir: str | Path,
    *,
    stem: str = "agent_wrapped",
    themes: tuple[str, ...] = THEMES,
    save_html: bool = True,
) -> dict[str, list[Path]]:
    """Export all 3 themes x 4 pages via HTML/CSS/SVG + local Chromium, falling back to Pillow."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    html_doc = build_deck_html(report, themes=themes)
    html_file = out / f"{stem}_interactive.html"
    if save_html:
        html_file.write_text(html_doc, encoding="utf-8")

    prefix_map = {"Editorial": "ed", "Receipt": "rc", "BentoLight": "bt", "Terminal": "tm"}
    targets: list[tuple[str, Path]] = []
    paths_by_theme: dict[str, list[Path]] = {}
    for theme in themes:
        t_paths: list[Path] = []
        pref = prefix_map[theme]
        for idx, pname in enumerate(PAGE_NAMES, start=1):
            p = out / f"{stem}_{theme.lower()}_{pname}.png"
            targets.append((f"{pref}-0{idx}", p))
            t_paths.append(p)
        paths_by_theme[theme] = t_paths

    tmp_html = html_file if save_html else (out / f"._{stem}_render.html")
    if not save_html:
        tmp_html.write_text(html_doc, encoding="utf-8")

    rendered = _render_via_playwright(tmp_html, targets)
    if not save_html:
        tmp_html.unlink(missing_ok=True)

    if not rendered:
        # Fallback 2: direct Chromium/Edge CLI per card
        browser_bin = _find_chromium_binary()
        if browser_bin:
            data = _enrich_data(report)
            ok_all = True
            for theme in themes:
                pages = (
                    _build_ed_pages(data)
                    if theme == "Editorial"
                    else (_build_rc_pages(data) if theme == "Receipt" else (_build_tm_pages(data) if theme == "Terminal" else _build_bt_pages(data)))
                )
                for page_html, target_path in zip(pages, paths_by_theme[theme], strict=True):
                    single_doc = (
                        f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"/><style>{BASE_CSS}'
                        f'body{{margin:0;padding:0;overflow:hidden;}}</style></head><body>{page_html}</body></html>'
                    )
                    if not _render_single_via_browser_cli(single_doc, target_path, browser_bin):
                        ok_all = False
                        break
                if not ok_all:
                    break
            rendered = ok_all

    if not rendered:
        # Fallback 3: guaranteed zero-dependency Pillow renderer
        return pil_series.export_all_card_series(report, out, stem=stem, themes=themes)

    for theme, t_paths in paths_by_theme.items():
        pil_series.export_theme_strip(t_paths, theme, out / f"{stem}_{theme.lower()}_strip.png")
    pil_series._export_contact_sheet(paths_by_theme, out / f"{stem}_series_contact_sheet.png")
    return paths_by_theme
