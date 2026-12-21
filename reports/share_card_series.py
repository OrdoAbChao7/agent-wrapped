"""Flagship 4-card narrative deck renderer for Agent Wrapped (3 distinct aesthetics x 4 pages).

Enhanced with gflow-generated tactile paper/desk/architectural studio backdrops,
custom per-page risograph prints, woodcut stamps, and Apple-style 3D ceramic &
frosted-glass sculptures — rendered at 2x supersampling (2160x2700 -> 1080x1350).

Pages per theme:
  01 overview  — 年度封面 · 总量揭晓
  02 agents    — 阵营与兵器 · 多 Agent / 模型 / 工具
  03 rhythm    — 时间与效率 · 月度走势 / 24小时节律 / Token 缓存构成
  04 workbench — 年度收官 · 里程碑与本地离线印记
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import share_card_new as base

PAGE_NAMES = ("overview", "agents", "rhythm", "workbench")
PAGE_TITLES_ZH = {
    "overview": "01 封面总览",
    "agents": "02 阵营兵器",
    "rhythm": "03 节奏效率",
    "workbench": "04 年度收官",
}
THEMES = ("Editorial", "Receipt", "BentoLight")
THEME_TITLES_ZH = {
    "Editorial": "Editorial · 瑞士印艺典藏画报",
    "Receipt": "Receipt · 复古热敏分段票据",
    "BentoLight": "BentoLight · 苹果极简工作台",
}

W, H = base.W, base.H
SW, SH = base.SW, base.SH
ASSET_DIR = base.ASSET_DIR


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


def _text_w(text: str, size: int, style: str = "sans", bold: bool = False) -> float:
    return base._text_w(text, size, style=style, bold=bold)


def _fit(text: Any, size: int, max_w: float, *, style: str = "sans", bold: bool = False) -> str:
    return base._fit(str(text or ""), size, max_w, style=style, bold=bold)


def _fmt(val: int | float) -> str:
    return base._fmt_compact(val)


def _extract_deck_data(report: Mapping[str, Any]) -> dict[str, Any]:
    data = base._extract_metrics(report)
    total = int(data["tokens"] or 0)
    cached = int(data["cached_tokens"] or 0)
    out_tok = int(data["output_tokens"] or 0)
    reason = int(data["reasoning_tokens"] or 0)
    in_tok = int(data["input_tokens"] or 0)
    # Normalize OpenAI-style inclusive input_tokens (where input already includes cached)
    if total > 0 and (in_tok + cached + out_tok) > int(total * 1.02):
        in_tok = max(0, total - cached - out_tok - reason)
        data["input_tokens"] = in_tok
    tok_sum = max(1, in_tok + out_tok + cached + reason)
    data["tok_sum"] = tok_sum
    data["cache_pct"] = min(99, int(round(100 * cached / tok_sum))) if cached > 0 else 0
    data["personality"] = str(report.get("personality") or _derive_title(data))
    data["headline"] = str(
        report.get("headline")
        or f"在 {data['active_days']} 个活跃日里，与 {data['agent_count']} 个本地 Agent 协作完成 {data['sessions']:,} 次深度会话。"
    )
    raw_ach = list(report.get("achievements") or [])
    if not raw_ach:
        raw_ach = [
            f"主力搭档 {data['top_agent']} 承担了最多协作",
            f"缓存命中率达到 {data['cache_pct']}%，节省 {_fmt(cached)} Token",
            f"最长连续活跃 {data['longest_streak'] or data['active_days']} 天，高峰集中在 {data['peak_hour']:02d}:00",
        ]
    data["milestones"] = raw_ach[:3]
    data["sessions_per_day"] = data["sessions"] / max(1, data["active_days"])
    data["messages_per_session"] = data["messages"] / max(1, data["sessions"])
    data["tools_per_session"] = data["tool_calls"] / max(1, data["sessions"])
    data["monthly_total"] = sum(data["monthly"])
    data["peak_month"] = (data["monthly"].index(max(data["monthly"])) + 1) if any(data["monthly"]) else 0
    return data


def _draw_segmented_bar(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    width: float,
    height: float,
    parts: list[tuple[str, int, tuple[int, int, int]]],
    *,
    radius: float = 0,
    gap: float = 3.0,
) -> None:
    """Safely draw proportional horizontal segments without overflowing width or inverting x0/x1."""
    active = [(lbl, max(0, int(val)), col) for lbl, val, col in parts if val and val > 0]
    if not active or width <= 4:
        return
    total = sum(v for _, v, _ in active) or 1
    usable = max(4.0, width - gap * (len(active) - 1))
    min_seg = min(10.0, usable / max(1, len(active) * 2))
    raw_ws = [max(min_seg, usable * (v / total)) for _, v, _ in active]
    scale = usable / sum(raw_ws)
    widths = [w * scale for w in raw_ws]

    cur = float(x)
    end_limit = x + width
    for idx, ((_, _, col), seg_w) in enumerate(zip(active, widths)):
        x1 = cur
        x2 = end_limit if idx == len(active) - 1 else min(end_limit, cur + seg_w)
        if x2 > x1 + 0.5:
            if radius > 0:
                draw.rounded_rectangle((_s(x1), _s(y), _s(x2), _s(y + height)), radius=_s(radius), fill=(*col, 255))
            else:
                draw.rectangle((_s(x1), _s(y), _s(x2), _s(y + height)), fill=(*col, 255))
        cur = x2 + gap


def _derive_title(data: Mapping[str, Any]) -> str:
    if data["tool_calls"] >= 500:
        return "多 Agent 工程建筑师"
    if data["peak_hour"] >= 22 or data["peak_hour"] <= 3:
        return "深夜代码守夜人"
    if data["agent_count"] >= 4:
        return "跨平台协作调度者"
    return "本地 AI 深度构建者"


def _paste_cropped_woodcut(
    canvas: Image.Image,
    filename: str,
    center_x: float,
    top_y: float,
    box_w: float,
    box_h: float,
) -> bool:
    path = ASSET_DIR / filename
    if not path.exists():
        return False
    try:
        im = Image.open(path).convert("RGB")
        inv = ImageOps.invert(im.convert("L"))
        bbox = inv.point(lambda p: 255 if p > 35 else 0).getbbox()
        if bbox:
            pad_px = max(12, int(max(bbox[2] - bbox[0], bbox[3] - bbox[1]) * 0.14))
            im = im.crop(
                (
                    max(0, bbox[0] - pad_px),
                    max(0, bbox[1] - pad_px),
                    min(im.width, bbox[2] + pad_px),
                    min(im.height, bbox[3] + pad_px),
                )
            )
        ratio = min(box_w / max(1, im.width), box_h / max(1, im.height))
        rw, rh = max(20, int(im.width * ratio)), max(20, int(im.height * ratio))
        dx = int(round(center_x - rw / 2))
        dy = int(round(top_y + (box_h - rh) / 2))
        base._paste_soft_vignette(canvas, im, (_s(dx), _s(dy)), (_s(rw), _s(rh)), multiply=True)
        return True
    except OSError:
        return False


def _paste_asset(
    canvas: Image.Image,
    filename: str,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    multiply: bool = False,
) -> bool:
    path = ASSET_DIR / filename
    if not path.exists():
        return False
    try:
        im = Image.open(path)
        base._paste_soft_vignette(canvas, im, (_s(x), _s(y)), (_s(w), _s(h)), multiply=multiply)
        return True
    except OSError:
        return False


def _load_bg(filename: str, fallback_rgb: tuple[int, int, int], veil_rgba: tuple[int, int, int, int] | None = None) -> Image.Image:
    path = ASSET_DIR / filename
    if path.exists():
        try:
            bg = ImageOps.fit(Image.open(path).convert("RGBA"), (SW, SH), method=Image.Resampling.LANCZOS)
            if veil_rgba is not None:
                bg.alpha_composite(Image.new("RGBA", (SW, SH), veil_rgba))
            return bg
        except OSError:
            pass
    return Image.new("RGBA", (SW, SH), (*fallback_rgb, 255))


def _draw_trend_overlay(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    line_color: tuple[int, int, int],
    dot_fill: tuple[int, int, int],
    dot_ring: tuple[int, int, int],
) -> None:
    if len(pts) < 2:
        return
    s_pts = [(_s(x), _s(y)) for x, y in pts]
    draw.line(s_pts, fill=(*line_color, 185), width=_s(2.5), joint="curve")
    for x, y in pts:
        draw.ellipse((_s(x - 4.5), _s(y - 4.5), _s(x + 4.5), _s(y + 4.5)), fill=(*dot_fill, 255), outline=(*dot_ring, 255), width=_s(2))


# ======================================================================
# STYLE 1: Editorial — 瑞士印艺典藏画报（gflow 棉纸基底 + 4 幅孔版插画）
# ======================================================================
ED_PAPER = (244, 240, 232)
ED_INK = (22, 22, 20)
ED_MUTED = (104, 99, 90)
ED_FAINT = (154, 148, 137)
ED_RULE = (204, 198, 186)
ED_VERMILION = (217, 74, 39)
ED_COBALT = (34, 78, 156)
ED_FOREST = (38, 108, 76)
ED_OCHRE = (182, 134, 58)


def _ed_base(data: Mapping[str, Any], page: int, section_tag: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    # Authentic gflow-scanned archival cotton rag paper texture
    canvas = _load_bg("gflow_ed_paper_bg.jpg", ED_PAPER, veil_rgba=(244, 240, 232, 65))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 70
    base._draw_crop_marks(draw, ED_FAINT)

    # Subtle architectural margin ruler ticks along left spine
    for ry in range(130, 1240, 48):
        tick_len = 10 if (ry - 130) % 192 == 0 else 5
        draw.line((_s(26), _s(ry), _s(26 + tick_len), _s(ry)), fill=(*ED_FAINT, 130), width=_s(1))

    # Top Masthead
    draw.line((_s(m), _s(54), _s(W - m), _s(54)), fill=(*ED_INK, 255), width=_s(3))
    _text(draw, m, 67, "AGENT WRAPPED", 16, ED_INK, style="mono", bold=True)
    _text(draw, W / 2 - 20, 66, f"{data['year']} 年度档案 · {section_tag}", 14, ED_MUTED, style="sans", bold=True, anchor="ma")
    for i, col in enumerate((ED_INK, ED_VERMILION, ED_COBALT, ED_FOREST, ED_OCHRE)):
        sx = W - m - 166 + i * 15
        draw.rectangle((_s(sx), _s(70), _s(sx + 10), _s(80)), fill=(*col, 255))
    _text(draw, W - m, 67, f"{page:02d} / 04", 15, ED_VERMILION, style="mono", bold=True, anchor="ra")
    draw.line((_s(m), _s(98), _s(W - m), _s(98)), fill=(*ED_RULE, 255), width=_s(1))
    return canvas, draw


def _ed_footer(draw: ImageDraw.ImageDraw, page: int, next_hint: str) -> None:
    m = 70
    draw.line((_s(m), _s(1264), _s(W - m), _s(1264)), fill=(*ED_INK, 255), width=_s(2))
    _text(draw, m, 1284, "本地只读解析 · 零云端上传 · 典藏印艺版", 13, ED_MUTED, style="sans")
    _text(draw, W - m, 1284, next_hint, 13, ED_INK, style="sans", bold=True, anchor="ra")


def _ed_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 1, "封面总览")
    _paste_asset(canvas, "motif_swiss_editorial.jpg", 554, 136, 462, 462, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 70

    # Faint editorial drafting crosshairs behind emblem corner
    draw.line((_s(554), _s(367), _s(1016), _s(367)), fill=(*ED_RULE, 90), width=_s(1))
    draw.line((_s(785), _s(136), _s(785), _s(598)), fill=(*ED_RULE, 90), width=_s(1))

    _text(draw, m, 140, "NO. 01  //  年度封面", 14, ED_VERMILION, style="sans", bold=True)
    _text(draw, m, 180, "多 Agent", 72, ED_INK, style="serif", bold=True)
    _text(draw, m, 268, "年度使用档案。", 64, ED_INK, style="serif", bold=True)
    _text(draw, m, 366, "从本地日志与 SQLite 中生长出的个人工作年鉴", 18, ED_MUTED, style="sans")

    # Hero Token Display + Print Accent Tag
    _text(draw, m, 464, "全年累计处理 TOKEN", 14, ED_MUTED, style="sans", bold=True)
    _text(draw, m, 494, _fmt(data["tokens"]), 116, ED_INK, style="display", bold=True)
    _text(draw, m, 624, f"精确总量 {data['tokens']:,} Tokens  ·  缓存命中 {data['cache_pct']}%", 17, ED_VERMILION, style="sans", bold=True)
    _text(draw, 785, 610, "图 01 — 孔版印艺年度主徽章", 12, ED_FAINT, style="sans", anchor="ma")

    # Compact reading-density ribbon
    micro = [
        ("日均会话", f"{data['sessions_per_day']:.1f} 次", ED_VERMILION),
        ("每次消息", f"{data['messages_per_session']:.1f} 条", ED_COBALT),
        ("每次工具", f"{data['tools_per_session']:.1f} 次", ED_FOREST),
    ]
    micro_w = (W - 2 * m) / 3
    for i, (lbl, val, col) in enumerate(micro):
        mx = m + i * micro_w
        _text(draw, mx, 650, lbl, 12, ED_MUTED, style="sans", bold=True)
        _text(draw, mx, 671, val, 19, col, style="mono", bold=True)

    # Spacious 2x2 Editorial KPI Grid with subtle letterpress left accent bars
    draw.line((_s(m), _s(688), _s(W - m), _s(688)), fill=(*ED_INK, 255), width=_s(2))
    grid = [
        ("总会话数", f"{data['sessions']:,}", f"覆盖 {data['agent_count']} 个本地 Agent 平台", ED_VERMILION),
        ("消息轮次", f"{data['messages']:,}", "完整记录每轮提问与生成", ED_INK),
        ("工具调用", f"{data['tool_calls']:,}", "命令执行、代码读写与检索", ED_COBALT),
        ("活跃天数", f"{data['active_days']:,} 天", f"最长连续协作 {data['longest_streak'] or data['active_days']} 天", ED_FOREST),
    ]
    col_w = (W - 2 * m) / 2
    for idx, (lbl, val, sub, col) in enumerate(grid):
        r, c = divmod(idx, 2)
        gx = m + c * col_w + (26 if c == 1 else 0)
        gy = 718 + r * 176
        if c == 1:
            draw.line((_s(m + col_w), _s(gy - 4), _s(m + col_w), _s(gy + 132)), fill=(*ED_RULE, 255), width=_s(1))
        if r == 1 and c == 0:
            draw.line((_s(m), _s(gy - 22), _s(W - m), _s(gy - 22)), fill=(*ED_RULE, 255), width=_s(1))
        draw.rectangle((_s(gx), _s(gy + 3), _s(gx + 4), _s(gy + 19)), fill=(*col, 255))
        _text(draw, gx + 14, gy, lbl, 15, ED_MUTED, style="sans", bold=True)
        _text(draw, gx, gy + 32, val, 58, ED_INK if idx < 2 else col, style="display", bold=True)
        _text(draw, gx, gy + 106, sub, 14, ED_FAINT, style="sans")

    # Editorial 4-Chapter Story Index Strip
    strip_y = 1096
    draw.line((_s(m), _s(strip_y), _s(W - m), _s(strip_y)), fill=(*ED_RULE, 255), width=_s(1))
    _text(draw, m, strip_y + 18, "本期四联目录", 13, ED_MUTED, style="sans", bold=True)
    chapters = [
        ("01", "封面总览", "总量揭晓", True),
        ("02", "阵营兵器", f"{data['agent_count']} 个搭档", False),
        ("03", "节奏效率", f"{data['peak_hour']:02d}:00 高峰", False),
        ("04", "年度收官", "本地印记", False),
    ]
    cw = (W - 2 * m) / 4
    for i, (num, title, desc, active) in enumerate(chapters):
        cx = m + i * cw
        cy = strip_y + 52
        bg_c = ED_VERMILION if active else ED_RULE
        fg_c = ED_PAPER if active else ED_INK
        draw.rectangle((_s(cx), _s(cy), _s(cx + 34), _s(cy + 26)), fill=(*bg_c, 255))
        _text(draw, cx + 17, cy + 13, num, 13, fg_c, style="mono", bold=True, anchor="mm")
        _text(draw, cx + 44, cy + 2, title, 15, ED_INK if active else ED_MUTED, style="sans", bold=True)
        _text(draw, cx + 44, cy + 26, desc, 12, ED_FAINT, style="sans")

    _ed_footer(draw, 1, "下一页 → 02 阵营与兵器")
    return canvas


def _ed_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 2, "阵营与兵器")
    _paste_asset(canvas, "motif_swiss_agents.jpg", 622, 124, 392, 392, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 70

    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    top_pct = int(round(100 * agents[0]["sessions"] / tot_s)) if agents else 0

    _text(draw, m, 138, "NO. 02  //  多 AGENT 阵营", 14, ED_FOREST, style="sans", bold=True)
    _text(draw, m, 174, "谁陪你走过", 56, ED_INK, style="serif", bold=True)
    _text(draw, m, 248, "这一年。", 56, ED_INK, style="serif", bold=True)

    _text(draw, m, 342, "年度主力搭档", 14, ED_MUTED, style="sans", bold=True)
    _text(draw, m, 372, _fit(data["top_agent"], 48, 520, bold=True), 48, ED_VERMILION, style="sans", bold=True)
    _text(draw, m, 438, f"承担 {top_pct}% 的会话协作 · 消耗 {_fmt(agents[0]['tokens']) if agents else '0'} Token", 16, ED_INK, style="sans")
    _text(draw, 818, 522, "图 02 — 多 Agent 协作几何构成", 12, ED_FAINT, style="sans", anchor="ma")

    # Spacious 5-Agent Distribution Table with numbered color badges
    draw.line((_s(m), _s(558), _s(W - m), _s(558)), fill=(*ED_INK, 255), width=_s(2))
    _text(draw, m, 576, "各平台协作分布", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m, 577, "会话占比  /  工具调用  /  Token 总量", 13, ED_MUTED, style="sans", anchor="ra")

    bar_colors = [ED_VERMILION, ED_INK, ED_COBALT, ED_FOREST, ED_OCHRE]
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    for i, item in enumerate(agents[:5]):
        y = 626 + i * 74
        col = bar_colors[i % len(bar_colors)]
        pct = int(round(100 * item["sessions"] / tot_s))
        draw.rectangle((_s(m), _s(y + 4), _s(m + 26), _s(y + 26)), fill=(*col, 255))
        _text(draw, m + 13, y + 15, f"{i + 1}", 13, ED_PAPER, style="mono", bold=True, anchor="mm")
        _text(draw, m + 36, y, _fit(item["agent"], 21, 200, bold=True), 21, ED_INK, style="sans", bold=True)
        _text(draw, m + 36, y + 31, f"{item['messages']:,} 条消息", 13, ED_FAINT, style="sans")

        bx1, bx2 = 314, 672
        bw = max(14, int((bx2 - bx1) * item["sessions"] / max_s))
        draw.rectangle((_s(bx1), _s(y + 10), _s(bx2), _s(y + 26)), fill=(228, 222, 212, 220))
        draw.rectangle((_s(bx1), _s(y + 10), _s(bx1 + bw), _s(y + 26)), fill=(*col, 255))

        _text(draw, 790, y + 4, f"{item['sessions']:,}次 ({pct}%)", 15, ED_INK, style="sans", bold=True, anchor="ra")
        _text(draw, 905, y + 4, f"{item['tools']:,} 工具", 14, ED_MUTED, style="sans", anchor="ra")
        _text(draw, W - m, y + 5, _fmt(item["tokens"]), 16, col, style="mono", bold=True, anchor="ra")
        if i < len(agents[:5]) - 1:
            draw.line((_s(m), _s(y + 60), _s(W - m), _s(y + 60)), fill=(220, 214, 204, 220), width=_s(1))

    # Bottom Split: Top Models & Top Tools
    bot_y = 1016
    draw.line((_s(m), _s(bot_y), _s(W - m), _s(bot_y)), fill=(*ED_RULE, 255), width=_s(1))
    mid_x = W / 2
    draw.line((_s(mid_x), _s(bot_y + 12), _s(mid_x), _s(1242)), fill=(*ED_RULE, 255), width=_s(1))

    _text(draw, m, bot_y + 20, "常用主力模型", 15, ED_INK, style="sans", bold=True)
    tx, ty = float(m), float(bot_y + 62)
    for idx, mod in enumerate(data["top_models"][:4]):
        tw = min(210.0, _text_w(mod, 14, style="mono", bold=True) + 26)
        if tx + tw > mid_x - 24:
            tx = float(m)
            ty += 48
        bcol = ED_VERMILION if idx == 0 else ED_INK
        fill_c = (244, 226, 219, 255) if idx == 0 else (249, 246, 240, 255)
        draw.rectangle((_s(tx), _s(ty), _s(tx + tw), _s(ty + 34)), fill=fill_c, outline=(*bcol, 235), width=_s(1))
        _text(draw, tx + tw / 2, ty + 17, _fit(mod, 14, tw - 16, style="mono", bold=True), 14, bcol, style="mono", bold=True, anchor="mm")
        tx += tw + 12

    rx = mid_x + 28
    _text(draw, rx, bot_y + 20, "高频工具调用 TOP 4", 15, ED_INK, style="sans", bold=True)
    tools = data["top_tools"][:4]
    max_t = max((c for _, c in tools), default=1) or 1
    for i, (tname, tcnt) in enumerate(tools):
        ty2 = bot_y + 60 + i * 44
        _text(draw, rx, ty2, _fit(tname, 15, 190, style="mono", bold=True), 15, ED_INK, style="mono", bold=True)
        _text(draw, W - m, ty2, f"{tcnt:,} 次", 14, ED_FOREST, style="sans", bold=True, anchor="ra")
        bx1, bx2 = rx, W - m
        bw = max(10, int((bx2 - bx1) * tcnt / max_t))
        draw.rectangle((_s(bx1), _s(ty2 + 24), _s(bx2), _s(ty2 + 31)), fill=(228, 222, 212, 220))
        draw.rectangle((_s(bx1), _s(ty2 + 24), _s(bx1 + bw), _s(ty2 + 31)), fill=(*ED_FOREST, 255))

    _ed_footer(draw, 2, "下一页 → 03 时间与效率")
    return canvas


def _ed_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 3, "时间与效率")
    _paste_asset(canvas, "motif_swiss_rhythm.jpg", 620, 124, 392, 392, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 70

    _text(draw, m, 138, "NO. 03  //  时间节律与缓存", 14, ED_COBALT, style="sans", bold=True)
    _text(draw, m, 174, "你的专注，", 56, ED_INK, style="serif", bold=True)
    _text(draw, m, 248, "有自己的时区。", 56, ED_INK, style="serif", bold=True)

    _text(draw, m, 344, "最常出现的高峰时刻", 14, ED_MUTED, style="sans", bold=True)
    _text(draw, m, 374, f"{data['peak_hour']:02d}:00", 84, ED_COBALT, style="display", bold=True)
    _text(draw, m, 474, f"最长连续活跃 {data['longest_streak'] or data['active_days']} 天  ·  最忙日 {data['busiest_date'] or '—'}", 16, ED_INK, style="sans", bold=True)
    _text(draw, 816, 522, "图 03 — 节律日晷几何印章", 12, ED_FAINT, style="sans", anchor="ma")

    # 12-Month Bar Chart + Trend Polyline Overlay
    draw.line((_s(m), _s(558), _s(W - m), _s(558)), fill=(*ED_INK, 255), width=_s(2))
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, m, 576, "年度月度走势（1 — 12 月）", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m, 576, f"{peak_m} 月最高 · {mpeak:,} 次会话", 14, ED_VERMILION, style="sans", bold=True, anchor="ra")

    mx1, mx2 = m, W - m
    mtop, mbot = 640, 832
    mstep = (mx2 - mx1) / 12
    # Subtle horizontal gridlines behind bars
    for frac in (0.33, 0.66, 1.0):
        gy = mbot - (mbot - mtop) * frac
        draw.line((_s(mx1), _s(gy), _s(mx2), _s(gy)), fill=(*ED_RULE, 110), width=_s(1))

    trend_pts: list[tuple[float, float]] = []
    for i, v in enumerate(mvals):
        cx1 = mx1 + i * mstep + 11
        cx2 = mx1 + (i + 1) * mstep - 11
        bh = max(8, int((mbot - mtop) * (v / mpeak))) if v > 0 else 4
        is_pk = v == mpeak and v > 0
        col = ED_VERMILION if is_pk else (ED_INK if v > 0 else ED_RULE)
        draw.rectangle((_s(cx1), _s(mbot - bh), _s(cx2), _s(mbot)), fill=(*col, 235))
        trend_pts.append(((cx1 + cx2) / 2, mbot - bh - 10))
        if v > 0:
            _text(draw, (cx1 + cx2) / 2, mbot - bh - 30, str(v), 12, ED_VERMILION if is_pk else ED_MUTED, style="mono", bold=is_pk, anchor="ma")
        _text(draw, (cx1 + cx2) / 2, mbot + 14, f"{i + 1}月", 13, ED_INK if is_pk else ED_MUTED, style="sans", bold=is_pk, anchor="ma")
    _draw_trend_overlay(draw, trend_pts, ED_COBALT, ED_PAPER, ED_COBALT)

    # 24-Hour Circadian Rhythm with Day/Night Zone Bands
    draw.line((_s(m), _s(886), _s(W - m), _s(886)), fill=(*ED_RULE, 255), width=_s(1))
    _text(draw, m, 904, "24 小时活跃分布", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m, 905, "深夜 (00-06) · 日间 (09-18) · 晚间 (19-24)", 12, ED_MUTED, style="sans", anchor="ra")

    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    hx1, hx2 = m, W - m
    htop, hbot = 944, 1054
    hstep = (hx2 - hx1) / 24
    # Subtle pre-blended paper-tinted bands for night vs daytime (clean Pillow RGB blending)
    night_tint = (232, 232, 230, 255)
    draw.rectangle((_s(hx1), _s(htop), _s(hx1 + 6 * hstep), _s(hbot)), fill=night_tint)
    draw.rectangle((_s(hx1 + 19 * hstep), _s(htop), _s(hx2), _s(hbot)), fill=night_tint)
    for hi, hv in enumerate(hvals):
        bx1 = hx1 + hi * hstep + 3
        bx2 = hx1 + (hi + 1) * hstep - 3
        bh = max(4, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 3
        col = ED_COBALT if hi == data["peak_hour"] else (ED_INK if hv > 0 else ED_RULE)
        draw.rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), fill=(*col, 240))
    for mh in (0, 3, 6, 9, 12, 15, 18, 21, 23):
        _text(draw, hx1 + (mh + 0.5) * hstep, hbot + 10, f"{mh:02d}时", 11, ED_MUTED, style="sans", anchor="ma")

    # Token Composition Bar
    draw.line((_s(m), _s(1106), _s(W - m), _s(1106)), fill=(*ED_RULE, 255), width=_s(1))
    _text(draw, m, 1124, "TOKEN 构成与缓存命中", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m, 1124, f"缓存命中率 {data['cache_pct']}% · 节省 {_fmt(data['cached_tokens'])}", 14, ED_VERMILION, style="sans", bold=True, anchor="ra")

    parts = [
        ("输入", data["input_tokens"], ED_INK),
        ("缓存命中", data["cached_tokens"], ED_VERMILION),
        ("输出", data["output_tokens"], ED_COBALT),
        ("推理", data["reasoning_tokens"], ED_FOREST),
    ]
    bar_x, bar_y, bar_w, bar_h = m, 1164, W - 2 * m, 24
    _draw_segmented_bar(draw, bar_x, bar_y, bar_w, bar_h, parts, radius=0, gap=2.5)

    lx = float(m)
    for lbl, val, col in parts:
        pct = int(round(100 * val / data["tok_sum"]))
        draw.rectangle((_s(lx), _s(1206), _s(lx + 11), _s(1217)), fill=(*col, 255))
        cap = f"{lbl} {pct}% ({_fmt(val)})"
        _text(draw, lx + 18, 1202, cap, 14, ED_MUTED, style="sans")
        lx += _text_w(cap, 14, style="sans") + 38

    _ed_footer(draw, 3, "下一页 → 04 典藏封底")
    return canvas


def _ed_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 4, "典藏封底")
    # Brand-new gflow-generated MoMA-grade Bauhaus risograph compass & prism artwork!
    if not _paste_asset(canvas, "gflow_ed_closing_art.jpg", 604, 116, 408, 408, multiply=True):
        _paste_asset(canvas, "motif_swiss_editorial.jpg", 666, 134, 344, 344, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 70

    _text(draw, m, 144, "NO. 04  //  年度工作签", 14, ED_VERMILION, style="sans", bold=True)
    _text(draw, m, 184, _fit(data["personality"], 54, 520, style="serif", bold=True), 54, ED_INK, style="serif", bold=True)
    _text(draw, m, 272, _fit(data["headline"], 17, 520, style="sans"), 17, ED_MUTED, style="sans")
    draw.rectangle((_s(m), _s(328), _s(m + 228), _s(368)), fill=(*ED_INK, 255))
    _text(draw, m + 114, 348, f"FY {data['year']}  ·  LOCAL ARCHIVE", 13, ED_PAPER, style="mono", bold=True, anchor="mm")
    _text(draw, m, 402, "图 04 — 孔版印艺罗盘与棱镜封底章", 12, ED_FAINT, style="sans")

    close_micro = [
        ("全年节奏", f"{data['monthly_total']:,} 月度会话", ED_VERMILION),
        ("高峰月份", f"{data['peak_month']:02d} 月", ED_COBALT),
        ("协作效率", f"{data['tools_per_session']:.1f} 工具/次", ED_FOREST),
    ]
    for i, (lbl, val, col) in enumerate(close_micro):
        cx = m + i * 300
        _text(draw, cx, 448, lbl, 12, ED_MUTED, style="sans", bold=True)
        _text(draw, cx, 470, val, 18, col, style="mono", bold=True)

    # 3 Annual Milestones with Editorial Numbering
    draw.line((_s(m), _s(524), _s(W - m), _s(524)), fill=(*ED_INK, 255), width=_s(2))
    _text(draw, m, 546, "这一年值得留档的三件事", 16, ED_INK, style="sans", bold=True)

    mile_cols = [ED_VERMILION, ED_COBALT, ED_FOREST]
    for i, text in enumerate(data["milestones"][:3]):
        y = 602 + i * 102
        col = mile_cols[i % len(mile_cols)]
        draw.rectangle((_s(m), _s(y + 4), _s(m + 44), _s(y + 44)), fill=(*col, 255))
        _text(draw, m + 22, y + 24, f"0{i + 1}", 18, ED_PAPER, style="mono", bold=True, anchor="mm")
        _text(draw, m + 68, y + 10, _fit(text, 22, 840, bold=True), 22, ED_INK, style="sans", bold=True)
        if i < 2:
            draw.line((_s(m + 68), _s(y + 74), _s(W - m), _s(y + 74)), fill=(*ED_RULE, 255), width=_s(1))

    # Closing Archive Colophon Box
    box_top, box_bot = 934, 1222
    draw.rectangle((_s(m), _s(box_top), _s(W - m), _s(box_bot)), fill=(235, 229, 218, 210), outline=(*ED_INK, 255), width=_s(2))
    _text(draw, m + 36, box_top + 30, "年度归档声明  //  COLOPHON", 14, ED_VERMILION, style="sans", bold=True)
    _text(draw, m + 36, box_top + 66, _fmt(data["tokens"]), 72, ED_INK, style="display", bold=True)
    _text(draw, m + 36, box_top + 152, "TOTAL TOKENS · 全量本地统计", 14, ED_MUTED, style="sans", bold=True)

    right_col_x = W - m - 36
    _text(draw, right_col_x, box_top + 40, f"{data['sessions']:,} 次会话 · {data['messages']:,} 条消息", 18, ED_INK, style="sans", bold=True, anchor="ra")
    _text(draw, right_col_x, box_top + 78, f"{data['tool_calls']:,} 次工具调用 · {data['active_days']} 个活跃日", 16, ED_MUTED, style="sans", anchor="ra")
    _text(draw, right_col_x, box_top + 120, "云端上传字节：0 B", 16, ED_FOREST, style="sans", bold=True, anchor="ra")
    _text(draw, right_col_x, box_top + 158, "所有原始日志只读访问，正文保留在本机", 13, ED_FAINT, style="sans", anchor="ra")

    draw.line((_s(m + 36), _s(box_bot - 64), _s(W - m - 36), _s(box_bot - 64)), fill=(*ED_RULE, 255), width=_s(1))
    _text(draw, m + 36, box_bot - 42, "把这组四联画报存作你的年度工作纪念。", 15, ED_INK, style="sans", bold=True)
    _text(draw, right_col_x, box_bot - 41, f"ARCHIVE-{data['year']}-LOCAL", 13, ED_MUTED, style="mono", anchor="ra")

    _ed_footer(draw, 4, "完 · 四联典藏全套")
    return canvas


# ======================================================================
# STYLE 2: Receipt — 复古热敏分段票据（gflow 实拍洞石橡木阳光桌面 + 4 枚木刻章）
# ======================================================================
RC_DESK = (224, 219, 209)
RC_PAPER = (252, 250, 245)
RC_INK = (25, 25, 23)
RC_MUTED = (106, 102, 94)
RC_FAINT = (156, 150, 140)
RC_RED = (186, 50, 42)
RC_BLUE = (36, 78, 134)


def _rc_slip(page: int) -> tuple[Image.Image, float, float]:
    # Real gflow Kinfolk travertine stone + brushed oak + dappled afternoon sunlight desktop!
    canvas = _load_bg("gflow_rc_desk_bg.jpg", RC_DESK, veil_rgba=(240, 235, 226, 22))

    rx1, rx2 = 96, W - 96
    ry1, ry2 = 54, H - 54
    tooth_w, tooth_h = 18, 10
    poly: list[tuple[int, int]] = []
    x = float(rx1)
    up = True
    while x <= rx2:
        poly.append((_s(x), _s(ry1 + (0 if up else tooth_h))))
        x += tooth_w / 2
        up = not up
    poly.append((_s(rx2), _s(ry1 + tooth_h)))
    x = float(rx2)
    down = True
    while x >= rx1:
        poly.append((_s(x), _s(ry2 - (0 if down else tooth_h))))
        x -= tooth_w / 2
        down = not down
    poly.append((_s(rx1), _s(ry2 - tooth_h)))

    # Grounded dual-layer studio drop shadow (crisp contact + soft diffused cast)
    sh_soft = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(sh_soft, "RGBA").polygon([(px + _s(12), py + _s(18)) for px, py in poly], fill=(28, 22, 16, 62))
    sh_soft = sh_soft.filter(ImageFilter.GaussianBlur(_s(22)))
    canvas.alpha_composite(sh_soft)

    sh_contact = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(sh_contact, "RGBA").polygon([(px + _s(2), py + _s(4)) for px, py in poly], fill=(24, 20, 15, 38))
    sh_contact = sh_contact.filter(ImageFilter.GaussianBlur(_s(4)))
    canvas.alpha_composite(sh_contact)

    # Tactile thermal paper slip textured softly with archival paper fiber
    paper_mask = Image.new("L", (SW, SH), 0)
    ImageDraw.Draw(paper_mask).polygon(poly, fill=255)
    paper_base = Image.new("RGB", (SW, SH), RC_PAPER)
    paper_tex = ASSET_DIR / "gflow_ed_paper_bg.jpg"
    if paper_tex.exists():
        try:
            tex = ImageOps.fit(Image.open(paper_tex).convert("RGB"), (SW, SH), method=Image.Resampling.LANCZOS)
            paper_base = Image.blend(paper_base, tex, 0.28)
        except OSError:
            pass
    paper_rgba = paper_base.convert("RGBA")
    paper_rgba.putalpha(paper_mask)
    canvas.alpha_composite(paper_rgba)

    # Subtle punched binder pinhole centered near top edge of slip
    pdraw = ImageDraw.Draw(canvas, "RGBA")
    pdraw.ellipse((_s(rx1 + 24), _s(ry1 + 24), _s(rx1 + 36), _s(ry1 + 36)), fill=(215, 208, 196, 180), outline=(185, 178, 166, 200), width=_s(1))
    return canvas, rx1 + 54, rx2 - 54


def _rc_dashed(draw: ImageDraw.ImageDraw, y_pos: float, char: str = "-") -> None:
    _text(draw, W / 2, y_pos, ((char + " ") * 38).strip(), 13, RC_FAINT, style="mono", anchor="ma")


def _rc_footer(draw: ImageDraw.ImageDraw, pad_l: float, pad_r: float, page: int, label: str) -> None:
    _rc_dashed(draw, 1218, "-")
    _text(draw, pad_l, 1244, f"票据编号 #{page:02d}/04 · {label}", 13, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 1244, "LOCAL ONLY · 0 B", 13, RC_INK, style="mono", bold=True, anchor="ra")


def _rc_stamp_circle(canvas: Image.Image, x: float, y: float, top_t: str, mid_t: str, bot_t: str, color: tuple[int, int, int]) -> None:
    st = Image.new("RGBA", (_s(146), _s(146)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st, "RGBA")
    sd.ellipse((_s(6), _s(6), _s(140), _s(140)), outline=(*color, 185), width=_s(3))
    sd.ellipse((_s(14), _s(14), _s(132), _s(132)), outline=(*color, 125), width=_s(1))
    _text(sd, 73, 46, top_t, 15, (*color, 200), style="sans", bold=True, anchor="mm")
    _text(sd, 73, 73, mid_t, 22, (*color, 205), style="mono", bold=True, anchor="mm")
    _text(sd, 73, 101, bot_t, 13, (*color, 180), style="sans", bold=True, anchor="mm")
    rot = st.rotate(-13, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, (_s(x), _s(y)))


def _rc_stamp_rect(canvas: Image.Image, x: float, y: float, title: str, sub: str, color: tuple[int, int, int], angle: float = 9) -> None:
    st = Image.new("RGBA", (_s(250), _s(96)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st, "RGBA")
    sd.rounded_rectangle((_s(5), _s(5), _s(245), _s(91)), radius=_s(9), outline=(*color, 195), width=_s(4))
    sd.rounded_rectangle((_s(12), _s(12), _s(238), _s(84)), radius=_s(5), outline=(*color, 125), width=_s(1))
    _text(sd, 125, 36, title, 21, (*color, 205), style="sans", bold=True, anchor="mm")
    _text(sd, 125, 67, sub, 13, (*color, 185), style="sans", bold=True, anchor="mm")
    rot = st.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, (_s(x), _s(y)))


def _rc_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(1)
    _paste_cropped_woodcut(canvas, "motif_receipt_emblem.jpg", W / 2, 92, 124, 112)
    _rc_stamp_circle(canvas, pad_r - 142, 88, "本地核验", str(data["year"]), "离线归档", RC_BLUE)
    draw = ImageDraw.Draw(canvas, "RGBA")
    mid = W / 2

    _text(draw, mid, 224, "***  AGENT WRAPPED  ***", 28, RC_INK, style="mono", bold=True, anchor="ma")
    _text(draw, mid, 266, "本地多 AGENT 年度使用总单", 18, RC_MUTED, style="sans", bold=True, anchor="ma")
    _text(draw, mid, 298, f"FY {data['year']}  ·  SQLite 只读解析  ·  SLIP 01 / 04", 13, RC_FAINT, style="sans", anchor="ma")
    _rc_dashed(draw, 336, "=")

    _text(draw, mid, 378, "全年累计 TOKEN 总量", 16, RC_MUTED, style="sans", bold=True, anchor="ma")
    _text(draw, mid, 412, _fmt(data["tokens"]), 112, RC_INK, style="mono", bold=True, anchor="ma")
    _text(draw, mid, 542, f"精确记录：{data['tokens']:,} Tokens  ·  缓存命中 {data['cache_pct']}%", 15, RC_RED, style="sans", bold=True, anchor="ma")
    _rc_dashed(draw, 588, "=")

    _text(draw, pad_l, 606, "日均会话", 12, RC_FAINT, style="sans", bold=True)
    _text(draw, pad_l + 122, 603, f"{data['sessions_per_day']:.1f} 次", 17, RC_BLUE, style="mono", bold=True)
    _text(draw, mid - 20, 606, "每次消息", 12, RC_FAINT, style="sans", bold=True, anchor="ma")
    _text(draw, mid + 92, 603, f"{data['messages_per_session']:.1f} 条", 17, RC_INK, style="mono", bold=True, anchor="ma")
    _text(draw, pad_r, 606, f"峰值月份 {data['peak_month']:02d}月", 12, RC_RED, style="sans", bold=True, anchor="ra")

    rows = [
        ("01  总会话数", f"{data['sessions']:,} 次", f"覆盖 {data['agent_count']} 个 Agent 平台"),
        ("02  消息轮次", f"{data['messages']:,} 条", "完整收录用户提问与回复"),
        ("03  工具调用", f"{data['tool_calls']:,} 次", "终端命令 / 文件读写 / 检索"),
        ("04  活跃天数", f"{data['active_days']:,} 天", f"最长连击 {data['longest_streak'] or data['active_days']} 天"),
        ("05  主力搭档", data["top_agent"], f"最忙日期 {data['busiest_date'] or '—'}"),
    ]
    y = 650
    for lbl, val, note in rows:
        _text(draw, pad_l, y, lbl, 19, RC_INK, style="sans", bold=True)
        _text(draw, pad_r, y - 2, val, 22, RC_INK, style="mono", bold=True, anchor="ra")
        _text(draw, pad_l + 42, y + 30, note, 13, RC_FAINT, style="sans")
        y += 96
        if y < 1090:
            draw.line((_s(pad_l), _s(y - 22), _s(pad_r), _s(y - 22)), fill=(230, 225, 215, 255), width=_s(1))

    _text(draw, mid, 1142, "—  翻阅下联查看分平台消费明细  —", 14, RC_MUTED, style="sans", anchor="ma")
    _rc_footer(draw, pad_l, pad_r, 1, "开票总览")
    return canvas


def _rc_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(2)
    # Brand-new gflow woodcut guild emblem (crossed compass + fountain nib + gears)!
    _paste_cropped_woodcut(canvas, "gflow_rc_toolkit_stamp.jpg", pad_r - 78, 88, 128, 128)
    draw = ImageDraw.Draw(canvas, "RGBA")
    mid = W / 2

    _text(draw, pad_l, 96, "AGENT WRAPPED // 分平台账单  ·  SLIP 02 / 04", 14, RC_RED, style="sans", bold=True)
    _text(draw, pad_l, 134, "各 Agent 明细清单", 34, RC_INK, style="sans", bold=True)
    _text(draw, pad_l, 184, f"共 {data['agent_count']} 个本地 Agent 参与协作，按会话次数排序", 15, RC_MUTED, style="sans")
    _rc_dashed(draw, 230, "=")

    _text(draw, pad_l, 258, "次数    AGENT 平台", 14, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r - 236, 258, "消息", 14, RC_MUTED, style="sans", bold=True, anchor="ra")
    _text(draw, pad_r - 122, 258, "工具", 14, RC_MUTED, style="sans", bold=True, anchor="ra")
    _text(draw, pad_r, 258, "TOKEN", 14, RC_MUTED, style="mono", bold=True, anchor="ra")
    _rc_dashed(draw, 288, "-")

    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    y = 320
    for i, item in enumerate(agents[:5]):
        qty = f"{item['sessions']:03d}x"
        pct = int(round(100 * item["sessions"] / tot_s))
        _text(draw, pad_l, y, f"{qty}  {_fit(item['agent'], 20, 290, style='mono', bold=True)}", 20, RC_INK, style="mono", bold=True)
        _text(draw, pad_r - 236, y + 2, f"{item['messages']:,}", 16, RC_MUTED, style="mono", anchor="ra")
        _text(draw, pad_r - 122, y + 2, f"{item['tools']:,}", 16, RC_MUTED, style="mono", anchor="ra")
        _text(draw, pad_r, y, _fmt(item["tokens"]), 20, RC_RED if i == 0 else RC_INK, style="mono", bold=True, anchor="ra")

        bx1, bx2 = pad_l + 68, pad_r - 120
        bw = max(12, int((bx2 - bx1) * item["sessions"] / max_s))
        draw.rectangle((_s(bx1), _s(y + 36), _s(bx2), _s(y + 45)), fill=(235, 230, 221, 255))
        draw.rectangle((_s(bx1), _s(y + 36), _s(bx1 + bw), _s(y + 45)), fill=(*(RC_RED if i == 0 else RC_INK), 220))
        _text(draw, pad_r, y + 31, f"占比 {pct:02d}%", 13, RC_MUTED, style="sans", bold=True, anchor="ra")
        y += 88

    _rc_dashed(draw, 778, "=")

    _text(draw, pad_l, 810, "高频调用模型", 16, RC_INK, style="sans", bold=True)
    for i, mod in enumerate(data["top_models"][:4]):
        my = 854 + i * 44
        _text(draw, pad_l, my, f"[{i + 1:02d}]", 14, RC_RED if i == 0 else RC_FAINT, style="mono", bold=True)
        _text(draw, pad_l + 46, my, _fit(mod, 16, 290, style="mono", bold=True), 16, RC_INK, style="mono", bold=True)

    mid_x = W / 2 + 12
    draw.line((_s(mid_x - 22), _s(814), _s(mid_x - 22), _s(1024)), fill=(222, 217, 207, 255), width=_s(1))
    _text(draw, mid_x, 810, "高频工具 TOP 4", 16, RC_INK, style="sans", bold=True)
    for i, (tname, tcnt) in enumerate(data["top_tools"][:4]):
        ty = 854 + i * 44
        _text(draw, mid_x, ty, _fit(tname, 16, 220, style="mono", bold=True), 16, RC_INK, style="mono", bold=True)
        _text(draw, pad_r, ty, f"{tcnt:,}x", 16, RC_BLUE, style="mono", bold=True, anchor="ra")

    _rc_dashed(draw, 1056, "-")
    _text(draw, pad_l, 1086, "平台小计", 18, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 1082, f"{data['sessions']:,} 会话 / {data['tool_calls']:,} 工具", 20, RC_INK, style="sans", bold=True, anchor="ra")
    _text(draw, mid, 1148, "—  翻阅下联查看时段走势与缓存减免  —", 14, RC_MUTED, style="sans", anchor="ma")
    _rc_footer(draw, pad_l, pad_r, 2, "平台明细账")
    return canvas


def _rc_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(3)
    _paste_cropped_woodcut(canvas, "motif_receipt_clock.jpg", pad_r - 78, 92, 130, 130)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l, 96, "AGENT WRAPPED // 时段与缓存  ·  SLIP 03 / 04", 14, RC_BLUE, style="sans", bold=True)
    _text(draw, pad_l, 134, "时间节律与缓存减免", 32, RC_INK, style="sans", bold=True)
    _text(draw, pad_l, 184, f"活跃高峰 {data['peak_hour']:02d}:00 · 最长连击 {data['longest_streak'] or data['active_days']} 天", 15, RC_MUTED, style="sans", bold=True)
    _rc_dashed(draw, 238, "=")

    # Big 12-Month Thermal Bar Graph + Trend Line
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, pad_l, 268, "年度月度热敏柱图（1 — 12 月）", 15, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 269, f"{peak_m}月峰值 {mpeak}次", 14, RC_RED, style="sans", bold=True, anchor="ra")

    gx1, gx2 = pad_l, pad_r
    gtop, gbot = 330, 514
    gstep = (gx2 - gx1) / 12
    pts: list[tuple[float, float]] = []
    for i, mv in enumerate(mvals):
        bx1 = gx1 + i * gstep + 9
        bx2 = gx1 + (i + 1) * gstep - 9
        bh = max(6, int((gbot - gtop) * (mv / mpeak))) if mv > 0 else 4
        is_pk = mv == mpeak and mv > 0
        draw.rectangle((_s(bx1), _s(gbot - bh), _s(bx2), _s(gbot)), fill=(*(RC_RED if is_pk else RC_INK), 225))
        pts.append(((bx1 + bx2) / 2, gbot - bh - 9))
        if mv > 0:
            _text(draw, (bx1 + bx2) / 2, gbot - bh - 28, str(mv), 12, RC_RED if is_pk else RC_MUTED, style="mono", bold=is_pk, anchor="ma")
        _text(draw, (bx1 + bx2) / 2, gbot + 12, f"{i + 1}月", 12, RC_INK if is_pk else RC_MUTED, style="sans", bold=is_pk, anchor="ma")
    _draw_trend_overlay(draw, pts, RC_BLUE, RC_PAPER, RC_BLUE)

    _rc_dashed(draw, 566, "-")

    # 24H Circadian Thermal Strip
    _text(draw, pad_l, 596, "24 小时热敏节律图", 15, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 597, f"峰值日期：{data['busiest_date'] or '—'}", 13, RC_MUTED, style="sans", anchor="ra")
    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    htop, hbot = 638, 760
    hstep = (gx2 - gx1) / 24
    for hi, hv in enumerate(hvals):
        bx1 = gx1 + hi * hstep + 3
        bx2 = gx1 + (hi + 1) * hstep - 3
        bh = max(4, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 3
        col = RC_BLUE if hi == data["peak_hour"] else RC_INK
        draw.rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), fill=(*col, 220))
    for mh in (0, 6, 12, 18, 23):
        _text(draw, gx1 + (mh + 0.5) * hstep, hbot + 10, f"{mh:02d}时", 11, RC_MUTED, style="sans", anchor="ma")

    _rc_dashed(draw, 808, "=")

    # Token Breakdown & Cache Discount Ledger + Subtle Indigo Cache Stamp
    _text(draw, pad_l, 838, "TOKEN 构成与缓存减免明细", 15, RC_INK, style="sans", bold=True)
    rows = [
        ("原始输入 TOKEN", _fmt(data["input_tokens"]), RC_INK),
        ("模型输出 TOKEN", _fmt(data["output_tokens"]), RC_INK),
        (f"缓存命中节省（命中率 {data['cache_pct']}%）", f"-{_fmt(data['cached_tokens'])}", RC_RED),
        ("深度推理思考 TOKEN", _fmt(data["reasoning_tokens"]), RC_BLUE),
    ]
    y = 884
    for lbl, val, col in rows:
        _text(draw, pad_l, y, lbl, 16, RC_MUTED, style="sans")
        _text(draw, pad_r, y, val, 18, col, style="mono", bold=True, anchor="ra")
        y += 46

    _rc_stamp_rect(canvas, W / 2 - 48, 922, f"缓存节流 {data['cache_pct']}%", f"节省 {_fmt(data['cached_tokens'])}", RC_BLUE, angle=-7)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _rc_dashed(draw, 1082, "-")
    _text(draw, pad_l, 1114, "净计总 TOKEN", 18, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 1108, _fmt(data["tokens"]), 30, RC_INK, style="mono", bold=True, anchor="ra")
    _rc_footer(draw, pad_l, pad_r, 3, "时段与缓存账单")
    return canvas


def _rc_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(4)
    _paste_cropped_woodcut(canvas, "motif_receipt_seal.jpg", W / 2, 92, 130, 130)
    draw = ImageDraw.Draw(canvas, "RGBA")
    mid = W / 2

    _text(draw, mid, 238, "年度核验封单", 30, RC_INK, style="sans", bold=True, anchor="ma")
    _text(draw, mid, 284, _fit(data["personality"], 22, 660, bold=True), 22, RC_RED, style="sans", bold=True, anchor="ma")
    _text(draw, mid, 322, _fit(data["headline"], 14, 720), 14, RC_MUTED, style="sans", anchor="ma")
    _rc_dashed(draw, 362, "=")

    _text(draw, pad_l, 396, "年度核验记录", 15, RC_MUTED, style="sans", bold=True)
    y = 442
    for i, item in enumerate(data["milestones"][:3]):
        bx, by = pad_l, y + 3
        draw.rectangle((_s(bx), _s(by), _s(bx + 20), _s(by + 20)), outline=(*RC_BLUE, 220), width=_s(2))
        draw.line((_s(bx + 4), _s(by + 10), _s(bx + 9), _s(by + 15), _s(bx + 16), _s(by + 5)), fill=(*RC_BLUE, 240), width=_s(2))
        _text(draw, pad_l + 30, y, f"0{i + 1}", 15, RC_BLUE, style="mono", bold=True)
        _text(draw, pad_l + 74, y, _fit(item, 18, 668, bold=True), 18, RC_INK, style="sans", bold=True)
        y += 66

    _rc_dashed(draw, 656, "-")

    _text(draw, pad_l, 692, "年度总计 TOKEN", 18, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 682, _fmt(data["tokens"]), 46, RC_INK, style="mono", bold=True, anchor="ra")
    _text(draw, pad_l, 756, "累计会话 / 消息 / 工具", 15, RC_MUTED, style="sans")
    _text(draw, pad_r, 756, f"{data['sessions']:,} / {data['messages']:,} / {data['tool_calls']:,}", 16, RC_INK, style="mono", bold=True, anchor="ra")
    _text(draw, pad_l, 796, "云端上传字节数", 15, RC_MUTED, style="sans")
    _text(draw, pad_r, 796, "0 B", 18, RC_RED, style="mono", bold=True, anchor="ra")

    _rc_stamp_rect(canvas, mid - 126, 858, "纯本地解析", "0 字节云端上传", RC_RED, angle=7)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l, 956, "日均会话", 12, RC_FAINT, style="sans", bold=True)
    _text(draw, pad_l + 118, 953, f"{data['sessions_per_day']:.1f}", 17, RC_BLUE, style="mono", bold=True)
    _text(draw, mid - 16, 956, "每次消息", 12, RC_FAINT, style="sans", bold=True, anchor="ma")
    _text(draw, mid + 86, 953, f"{data['messages_per_session']:.1f}", 17, RC_INK, style="mono", bold=True, anchor="ma")
    _text(draw, pad_r, 956, f"{data['tools_per_session']:.1f} 工具/次", 12, RC_RED, style="sans", bold=True, anchor="ra")

    tear_y = 1020
    _text(draw, pad_l, tear_y - 2, "沿线裁切", 11, RC_FAINT, style="sans", bold=True)
    for dx in range(int(pad_l + 56), int(pad_r), 14):
        draw.line((_s(dx), _s(tear_y + 6), _s(dx + 7), _s(tear_y + 6)), fill=(*RC_FAINT, 210), width=_s(1))

    bx1, bx2 = pad_l + 44, pad_r - 44
    by1, by2 = 1054, 1138
    rnd = random.Random(data["tokens"] + data["sessions"] + 2026)
    cx = bx1
    while cx < bx2 - 6:
        bw = rnd.choice([2, 3, 4, 6, 7])
        gap = rnd.choice([2, 3, 5, 6])
        if cx + bw <= bx2:
            draw.rectangle((_s(cx), _s(by1), _s(cx + bw), _s(by2)), fill=(*RC_INK, 235))
        cx += bw + gap
    _text(draw, mid, 1152, f"AW-{data['year']}-{data['sessions']:05d}-{data['agent_count']:02d}A-LOCAL", 13, RC_MUTED, style="mono", anchor="ma")
    _text(draw, mid, 1180, "感谢坚持本地优先开发与创作。", 15, RC_INK, style="sans", bold=True, anchor="ma")
    _rc_footer(draw, pad_l, pad_r, 4, "核验封单")
    return canvas


# ======================================================================
# STYLE 3: BentoLight — 苹果极简工作室（gflow 天窗建筑柔光基底 + 5 组 3D 雕塑）
# ======================================================================
BT_BG = (242, 244, 248)
BT_CARD = (255, 255, 255, 245)
BT_CARD_SOLID = (255, 255, 255, 255)
BT_BORDER = (224, 230, 240, 235)
BT_INK = (17, 24, 39)
BT_MUTED = (96, 112, 134)
BT_FAINT = (144, 158, 178)
BT_BLUE = (37, 99, 235)
BT_INDIGO = (79, 70, 229)
BT_EMERALD = (5, 150, 105)
BT_CORAL = (234, 88, 12)
BT_SLATE = (100, 116, 139)


def _bt_base(data: Mapping[str, Any], page: int, label: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    # Real gflow Tadao-Ando / Apple architectural daylight gallery backdrop!
    canvas = _load_bg("gflow_bt_studio_bg.jpg", BT_BG, veil_rgba=(242, 245, 250, 115))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 52
    _text(draw, m, 46, "Agent Wrapped", 24, BT_INK, style="sans", bold=True)
    _text(draw, m + 188, 52, f"{data['year']} · {label}", 15, BT_MUTED, style="sans")

    draw.rounded_rectangle((_s(W - m - 144), _s(42), _s(W - m), _s(78)), radius=_s(18), fill=BT_CARD_SOLID, outline=BT_BORDER, width=_s(1))
    for i in range(4):
        dx = W - m - 122 + i * 16
        active = (i + 1) == page
        draw.ellipse((_s(dx), _s(56), _s(dx + 8), _s(64)), fill=(*(BT_BLUE if active else (203, 213, 225)), 255))
    _text(draw, W - m - 18, 60, f"{page:02d}/04", 13, BT_INK, style="mono", bold=True, anchor="rm")
    return canvas, draw


def _bt_footer(draw: ImageDraw.ImageDraw, page: int, hint: str) -> None:
    m = 52
    _text(draw, m, 1292, "仅含本地聚合统计 · 隐藏正文与私有路径", 13, BT_MUTED, style="sans")
    _text(draw, W - m, 1292, hint, 13, BT_BLUE if page < 4 else BT_EMERALD, style="sans", bold=True, anchor="ra")


def _bt_draw_mini_icon(draw: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, color: tuple[int, int, int], bg_tint: tuple[int, int, int, int]) -> None:
    """Draw a crisp Apple-style 44x44 vector glyph badge in card corners."""
    r = 22
    draw.rounded_rectangle((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), radius=_s(12), fill=bg_tint)
    c = (*color, 255)
    w = _s(2.4)
    if kind == "sessions":
        draw.rounded_rectangle((_s(cx - 10), _s(cy - 8), _s(cx + 10), _s(cy + 6)), radius=_s(4), outline=c, width=w)
        draw.line((_s(cx - 4), _s(cy + 6), _s(cx - 7), _s(cy + 11), _s(cx + 1), _s(cy + 6)), fill=c, width=w)
    elif kind == "messages":
        draw.line((_s(cx - 9), _s(cy - 5), _s(cx + 9), _s(cy - 5)), fill=c, width=w)
        draw.line((_s(cx - 9), _s(cy), _s(cx + 9), _s(cy)), fill=c, width=w)
        draw.line((_s(cx - 9), _s(cy + 5), _s(cx + 3), _s(cy + 5)), fill=c, width=w)
    elif kind == "tools":
        draw.ellipse((_s(cx - 9), _s(cy - 9), _s(cx + 9), _s(cy + 9)), outline=c, width=w)
        draw.ellipse((_s(cx - 3.5), _s(cy - 3.5), _s(cx + 3.5), _s(cy + 3.5)), fill=c)
    else:  # streak
        draw.line((_s(cx - 7), _s(cy + 7), _s(cx - 2), _s(cy - 1), _s(cx + 3), _s(cy + 2), _s(cx + 8), _s(cy - 8)), fill=c, width=w)
        draw.ellipse((_s(cx + 6), _s(cy - 10), _s(cx + 10), _s(cy - 6)), fill=c)


def _bt_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 1, "封面总览")
    m = 52
    gap = 20

    base._rounded_card_with_shadow(canvas, (m, 102, W - m, 646), 32, BT_CARD_SOLID, BT_BORDER, shadow_alpha=18, shadow_offset=10, shadow_blur=24)
    _paste_asset(canvas, "motif_bento_ceramic.jpg", W - m - 420, 148, 386, 386, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rounded_rectangle((_s(m + 38), _s(144), _s(m + 196), _s(178)), radius=_s(17), fill=(239, 246, 255, 255))
    _text(draw, m + 117, 161, f"{data['agent_count']} 个活跃 Agent", 14, BT_BLUE, style="sans", bold=True, anchor="mm")
    draw.rounded_rectangle((_s(m + 208), _s(144), _s(m + 368), _s(178)), radius=_s(17), fill=(236, 253, 245, 255))
    _text(draw, m + 288, 161, f"缓存命中 {data['cache_pct']}%", 14, BT_EMERALD, style="sans", bold=True, anchor="mm")

    _text(draw, m + 38, 224, "这一年，共处理", 22, BT_MUTED, style="sans")
    _text(draw, m + 38, 266, _fmt(data["tokens"]), 112, BT_INK, style="display", bold=True)
    _text(draw, m + 40, 396, "TOKENS", 18, BT_BLUE, style="mono", bold=True)

    draw.line((_s(m + 38), _s(452), _s(m + 470), _s(452)), fill=(241, 245, 249, 255), width=_s(2))
    _text(draw, m + 38, 480, f"主力搭档：{data['top_agent']}", 24, BT_INK, style="sans", bold=True)
    _text(draw, m + 38, 524, f"累计活跃 {data['active_days']} 天 · 峰值日期 {data['busiest_date'] or '—'}", 16, BT_MUTED, style="sans")
    _text(draw, m + 38, 566, "本地离线只读解析 · 零云端上传", 14, BT_EMERALD, style="sans", bold=True)

    micro = [
        ("日均会话", f"{data['sessions_per_day']:.1f}", BT_BLUE),
        ("每次消息", f"{data['messages_per_session']:.1f}", BT_INDIGO),
        ("每次工具", f"{data['tools_per_session']:.1f}", BT_CORAL),
    ]
    for i, (lbl, val, col) in enumerate(micro):
        mx = m + 38 + i * 142
        _text(draw, mx, 596, lbl, 11, BT_FAINT, style="sans", bold=True)
        _text(draw, mx, 614, val, 18, col, style="mono", bold=True)

    # Spacious 2x2 KPI Bento Grid with Apple-style corner vector icon badges
    tw = (W - 2 * m - gap) / 2
    th = 276
    tiles = [
        ("会话总数", f"{data['sessions']:,}", f"跨 {data['agent_count']} 个平台统一归档", BT_BLUE, (239, 246, 255, 255), "sessions"),
        ("消息轮次", f"{data['messages']:,}", "完整记录每轮提问与生成", BT_EMERALD, (236, 253, 245, 255), "messages"),
        ("工具调用", f"{data['tool_calls']:,}", "终端、文件与自动化动作", BT_CORAL, (255, 247, 237, 255), "tools"),
        ("最长连击", f"{data['longest_streak'] or data['active_days']} 天", f"总计 {data['active_days']} 个活跃工作日", BT_INDIGO, (238, 242, 255, 255), "streak"),
    ]
    for i, (cn, val, desc, col, pill_bg, icon_k) in enumerate(tiles):
        r, c = divmod(i, 2)
        x1 = m + c * (tw + gap)
        y1 = 670 + r * (th + gap)
        base._rounded_card_with_shadow(canvas, (x1, y1, x1 + tw, y1 + th), 28, BT_CARD, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.rounded_rectangle((_s(x1 + 30), _s(y1 + 30), _s(x1 + 128), _s(y1 + 62)), radius=_s(16), fill=pill_bg)
        _text(draw, x1 + 79, y1 + 46, cn, 14, col, style="sans", bold=True, anchor="mm")
        _bt_draw_mini_icon(draw, icon_k, x1 + tw - 52, y1 + 52, col, pill_bg)
        _text(draw, x1 + 30, y1 + 94, val, 68, BT_INK, style="display", bold=True)
        ratio = [data['sessions'] / max(1, data['monthly_total']), data['messages'] / max(1, data['sessions'] * 20), data['tool_calls'] / max(1, data['sessions'] * 4), data['longest_streak'] / max(1, data['active_days'])][i]
        ratio = max(0.08, min(1.0, ratio))
        draw.rounded_rectangle((_s(x1 + 30), _s(y1 + 182), _s(x1 + tw - 30), _s(y1 + 190)), radius=_s(4), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(x1 + 30), _s(y1 + 182), _s(x1 + 30 + (tw - 60) * ratio), _s(y1 + 190)), radius=_s(4), fill=(*col, 210))
        _text(draw, x1 + 30, y1 + 202, desc, 14, BT_MUTED, style="sans")

    _bt_footer(draw, 1, "右滑查看 02 阵营与工具 →")
    return canvas


def _bt_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 2, "阵营与工具")
    m = 52
    gap = 20

    # Top Hero Card: Multi-Agent Constellation with gflow 5-Sphere Ceramic/Glass Sculpture!
    base._rounded_card_with_shadow(canvas, (m, 102, W - m, 678), 30, BT_CARD_SOLID, BT_BORDER, shadow_alpha=18, shadow_offset=10, shadow_blur=24)
    # Place gflow 3D multi-agent orbital sculpture cleanly in upper-right gallery alcove
    _paste_asset(canvas, "gflow_bt_network_sculpture.jpg", W - m - 230, 114, 206, 206, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, m + 36, 134, "各 Agent 协作占比", 26, BT_INK, style="sans", bold=True)
    _text(draw, m + 36, 174, f"你的 {data['agent_count']} 支本地 AI 工作队伍，按会话次数分布", 15, BT_MUTED, style="sans")

    agents = data["agents"]
    cols = [BT_BLUE, BT_INDIGO, BT_EMERALD, BT_CORAL, BT_SLATE]
    tot_s = sum(a["sessions"] for a in agents) or 1
    slices = [(a["sessions"], cols[i % len(cols)]) for i, a in enumerate(agents[:5])]
    dcx, dcy = m + 190, 444
    base._draw_donut(draw, dcx, dcy, 144, 94, slices, (255, 255, 255), gap_deg=3.0)
    _text(draw, dcx, dcy - 18, f"{data['sessions']:,}", 42, BT_INK, style="display", bold=True, anchor="mm")
    _text(draw, dcx, dcy + 24, "累计会话", 14, BT_MUTED, style="sans", bold=True, anchor="mm")

    # Legend shifted smoothly below the sculpture zone on right
    lx = m + 380
    for i, item in enumerate(agents[:5]):
        ly = 312 + i * 68
        col = cols[i % len(cols)]
        pct = int(round(100 * item["sessions"] / tot_s))
        draw.rounded_rectangle((_s(lx), _s(ly + 6), _s(lx + 14), _s(ly + 20)), radius=_s(4), fill=(*col, 255))
        _text(draw, lx + 26, ly, _fit(item["agent"], 19, 270, bold=True), 19, BT_INK, style="sans", bold=True)
        _text(draw, W - m - 36, ly + 1, f"{pct}%", 19, col, style="mono", bold=True, anchor="ra")
        _text(draw, lx + 26, ly + 28, f"{item['sessions']:,} 会话 · {item['tools']:,} 工具 · {_fmt(item['tokens'])}", 13, BT_MUTED, style="sans")

    # Bottom Split Cards (y=700..1258)
    left_w = 436
    rx = m + left_w + gap
    base._rounded_card_with_shadow(canvas, (m, 700, m + left_w, 1258), 28, BT_CARD_SOLID, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    _paste_asset(canvas, "motif_bento_blocks.jpg", m + 106, 998, 224, 224, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 32, 732, "高频主力模型", 22, BT_INK, style="sans", bold=True)
    _text(draw, m + 32, 766, "出现频次最高的模型底座", 14, BT_MUTED, style="sans")

    pill_styles = [
        ((239, 246, 255, 255), BT_BLUE),
        ((238, 242, 255, 255), BT_INDIGO),
        ((236, 253, 245, 255), BT_EMERALD),
        ((255, 247, 237, 255), BT_CORAL),
    ]
    for i, mod in enumerate(data["top_models"][:4]):
        pbg, pfg = pill_styles[i % len(pill_styles)]
        py = 810 + i * 46
        pw = min(370.0, _text_w(mod, 15, style="mono", bold=True) + 34)
        draw.rounded_rectangle((_s(m + 32), _s(py), _s(m + 32 + pw), _s(py + 34)), radius=_s(17), fill=pbg)
        _text(draw, m + 32 + pw / 2, py + 17, _fit(mod, 15, pw - 20, style="mono", bold=True), 15, pfg, style="mono", bold=True, anchor="mm")

    base._rounded_card_with_shadow(canvas, (rx, 700, W - m, 1258), 28, BT_CARD, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 32, 732, "高频工具 TOP 4", 22, BT_INK, style="sans", bold=True)
    _text(draw, rx + 32, 766, f"累计触发 {data['tool_calls']:,} 次自动工具调用", 14, BT_MUTED, style="sans")

    tools = data["top_tools"][:4]
    max_t = max((c for _, c in tools), default=1) or 1
    for i, (tname, tcnt) in enumerate(tools):
        ty = 828 + i * 102
        col = cols[i % len(cols)]
        _text(draw, rx + 32, ty, _fit(tname, 19, 290, style="mono", bold=True), 19, BT_INK, style="mono", bold=True)
        _text(draw, W - m - 32, ty + 2, f"{tcnt:,} 次", 17, col, style="sans", bold=True, anchor="ra")
        bx1, bx2 = rx + 32, W - m - 32
        bw = max(16, int((bx2 - bx1) * tcnt / max_t))
        draw.rounded_rectangle((_s(bx1), _s(ty + 36), _s(bx2), _s(ty + 52)), radius=_s(8), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(bx1), _s(ty + 36), _s(bx1 + bw), _s(ty + 52)), radius=_s(8), fill=(*col, 255))

    _bt_footer(draw, 2, "右滑查看 03 节奏与效率 →")
    return canvas


def _bt_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 3, "节奏与效率")
    m = 52
    gap = 20

    base._rounded_card_with_shadow(canvas, (m, 102, W - m, 412), 30, BT_CARD_SOLID, BT_BORDER, shadow_alpha=18, shadow_offset=10, shadow_blur=24)
    _paste_asset(canvas, "motif_bento_time.jpg", W - m - 294, 120, 266, 266, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rounded_rectangle((_s(m + 36), _s(134), _s(m + 194), _s(168)), radius=_s(17), fill=(238, 242, 255, 255))
    _text(draw, m + 115, 151, "个人专注时区", 14, BT_INDIGO, style="sans", bold=True, anchor="mm")
    _text(draw, m + 36, 186, f"{data['peak_hour']:02d}:00", 96, BT_INK, style="display", bold=True)
    _text(draw, m + 36, 304, f"最高频交互时段 · 最长连击 {data['longest_streak'] or data['active_days']} 天", 18, BT_INDIGO, style="sans", bold=True)
    _text(draw, m + 36, 344, f"全年最忙日期：{data['busiest_date'] or '—'}  ·  共 {data['active_days']} 个活跃日", 15, BT_MUTED, style="sans")

    # Middle Card: 12-Month Rhythm + Smooth Trend Overlay
    base._rounded_card_with_shadow(canvas, (m, 432, W - m, 842), 28, BT_CARD, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    draw = ImageDraw.Draw(canvas, "RGBA")
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, m + 34, 464, "月度活跃节奏", 22, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(W - m - 190), _s(460), _s(W - m - 34), _s(494)), radius=_s(17), fill=(239, 246, 255, 255))
    _text(draw, W - m - 112, 477, f"{peak_m}月最高 · {mpeak}次", 14, BT_BLUE, style="sans", bold=True, anchor="mm")

    cx1_all, cx2_all = m + 38, W - m - 38
    ctop, cbot = 550, 774
    step = (cx2_all - cx1_all) / 12
    pts: list[tuple[float, float]] = []
    for i, v in enumerate(mvals):
        x1 = cx1_all + i * step + 10
        x2 = cx1_all + (i + 1) * step - 10
        bh = max(10, int((cbot - ctop) * (v / mpeak))) if v > 0 else 8
        is_pk = v == mpeak and v > 0
        col = BT_BLUE if is_pk else ((191, 219, 254) if v > 0 else (241, 245, 249))
        draw.rounded_rectangle((_s(x1), _s(cbot - bh), _s(x2), _s(cbot)), radius=_s(10), fill=(*col, 255))
        pts.append(((x1 + x2) / 2, cbot - bh - 10))
        if v > 0:
            _text(draw, (x1 + x2) / 2, cbot - bh - 30, str(v), 13, BT_BLUE if is_pk else BT_MUTED, style="mono", bold=is_pk, anchor="ma")
        _text(draw, (x1 + x2) / 2, cbot + 16, f"{i + 1}月", 13, BT_INK if is_pk else BT_MUTED, style="sans", bold=is_pk, anchor="ma")
    _draw_trend_overlay(draw, pts, BT_INDIGO, (255, 255, 255), BT_INDIGO)

    # Bottom Split: Left 24H Circadian Chart | Right Token Composition
    lw = 486
    rx = m + lw + gap
    base._rounded_card_with_shadow(canvas, (m, 862, m + lw, 1258), 28, BT_CARD, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 30, 894, "24 小时活跃分布", 20, BT_INK, style="sans", bold=True)
    _text(draw, m + 30, 928, f"高峰出现在 {data['peak_hour']:02d}:00", 14, BT_INDIGO, style="sans", bold=True)

    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    hx1, hx2 = m + 30, m + lw - 30
    htop, hbot = 980, 1184
    hstep = (hx2 - hx1) / 24
    for hi, hv in enumerate(hvals):
        bx1 = hx1 + hi * hstep + 2
        bx2 = hx1 + (hi + 1) * hstep - 2
        bh = max(6, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 4
        col = BT_INDIGO if hi == data["peak_hour"] else ((199, 210, 254) if hv > 0 else (241, 245, 249))
        draw.rounded_rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), radius=_s(4), fill=(*col, 255))
    for mh in (0, 6, 12, 18, 23):
        _text(draw, hx1 + (mh + 0.5) * hstep, hbot + 14, f"{mh:02d}时", 12, BT_MUTED, style="sans", anchor="ma")

    base._rounded_card_with_shadow(canvas, (rx, 862, W - m, 1258), 28, BT_CARD, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 30, 894, "Token 构成效率", 20, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(rx + 30), _s(932), _s(rx + 216), _s(966)), radius=_s(17), fill=(236, 253, 245, 255))
    _text(draw, rx + 123, 949, f"缓存命中 {data['cache_pct']}%", 14, BT_EMERALD, style="sans", bold=True, anchor="mm")

    t_parts = [
        ("输入 Token", data["input_tokens"], BT_BLUE),
        ("缓存命中", data["cached_tokens"], BT_EMERALD),
        ("输出 Token", data["output_tokens"], BT_INDIGO),
        ("推理思考", data["reasoning_tokens"], BT_CORAL),
    ]
    bx1_t, bw_t = rx + 30, (W - m - 30) - (rx + 30)
    _draw_segmented_bar(draw, bx1_t, 992, bw_t, 22, t_parts, radius=8, gap=4.0)

    for i, (lbl, val, col) in enumerate(t_parts):
        ly = 1044 + i * 48
        pct = int(round(100 * val / data["tok_sum"]))
        draw.ellipse((_s(rx + 30), _s(ly + 6), _s(rx + 42), _s(ly + 18)), fill=(*col, 255))
        _text(draw, rx + 54, ly, lbl, 16, BT_INK, style="sans", bold=True)
        _text(draw, W - m - 30, ly + 1, f"{pct}%  ·  {_fmt(val)}", 15, BT_MUTED, style="mono", bold=True, anchor="ra")

    _bt_footer(draw, 3, "右滑查看 04 年度收官 →")
    return canvas


def _bt_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 4, "年度收官")
    m = 52

    base._rounded_card_with_shadow(canvas, (m, 102, W - m, 536), 32, BT_CARD_SOLID, BT_BORDER, shadow_alpha=18, shadow_offset=10, shadow_blur=24)
    _paste_asset(canvas, "motif_bento_vault.jpg", W - m - 360, 140, 326, 326, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rounded_rectangle((_s(m + 38), _s(144), _s(m + 210), _s(180)), radius=_s(18), fill=(236, 253, 245, 255))
    _text(draw, m + 124, 162, f"{data['year']} 年度工作签名", 14, BT_EMERALD, style="sans", bold=True, anchor="mm")
    _text(draw, m + 38, 212, _fit(data["personality"], 48, 560, bold=True), 48, BT_INK, style="sans", bold=True)
    _text(draw, m + 38, 292, _fit(data["headline"], 17, 560), 17, BT_MUTED, style="sans")

    chips = [
        (f"Token {_fmt(data['tokens'])}", (239, 246, 255, 255), BT_BLUE),
        (f"{data['sessions']:,} 次会话", (238, 242, 255, 255), BT_INDIGO),
        (f"{data['active_days']} 个活跃日", (236, 253, 245, 255), BT_EMERALD),
    ]
    cx = float(m + 38)
    for label, bg_c, fg_c in chips:
        cw = _text_w(label, 15, style="sans", bold=True) + 32
        draw.rounded_rectangle((_s(cx), _s(374), _s(cx + cw), _s(414)), radius=_s(20), fill=bg_c)
        _text(draw, cx + cw / 2, 394, label, 15, fg_c, style="sans", bold=True, anchor="mm")
        cx += cw + 12

    _text(draw, m + 38, 456, "所有原始日志严格只读，零数据离开你的电脑。", 15, BT_EMERALD, style="sans", bold=True)
    _text(draw, m + 38, 486, "日均会话", 11, BT_FAINT, style="sans", bold=True)
    _text(draw, m + 132, 483, f"{data['sessions_per_day']:.1f}", 17, BT_BLUE, style="mono", bold=True)
    _text(draw, m + 250, 486, "每次消息", 11, BT_FAINT, style="sans", bold=True)
    _text(draw, m + 344, 483, f"{data['messages_per_session']:.1f}", 17, BT_INDIGO, style="mono", bold=True)
    _text(draw, m + 462, 486, "高峰月份", 11, BT_FAINT, style="sans", bold=True)
    _text(draw, m + 558, 483, f"{data['peak_month']:02d}月", 17, BT_CORAL, style="mono", bold=True)

    mile_styles = [
        ("01", BT_BLUE, (239, 246, 255, 255)),
        ("02", BT_EMERALD, (236, 253, 245, 255)),
        ("03", BT_CORAL, (255, 247, 237, 255)),
    ]
    for i, text in enumerate(data["milestones"][:3]):
        y1 = 558 + i * 150
        num, col, bg_c = mile_styles[i % len(mile_styles)]
        base._rounded_card_with_shadow(canvas, (m, y1, W - m, y1 + 130), 26, BT_CARD, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.rounded_rectangle((_s(m + 30), _s(y1 + 36), _s(m + 88), _s(y1 + 94)), radius=_s(18), fill=bg_c)
        _text(draw, m + 59, y1 + 65, num, 22, col, style="mono", bold=True, anchor="mm")
        _text(draw, m + 114, y1 + 48, _fit(text, 22, 810, bold=True), 22, BT_INK, style="sans", bold=True)
        _text(draw, m + 114, y1 + 84, "来自本地 SQLite 真实解析记录", 13, BT_FAINT, style="sans")

    base._rounded_card_with_shadow(canvas, (m, 1024, W - m, 1258), 28, (250, 252, 255, 240), BT_BORDER, shadow_alpha=12, shadow_offset=5, shadow_blur=14)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.ellipse((_s(m + 34), _s(1062), _s(m + 48), _s(1076)), fill=(*BT_EMERALD, 255))
    _text(draw, m + 62, 1056, "隐私与本地优先验证", 20, BT_INK, style="sans", bold=True)
    _text(draw, W - m - 34, 1058, "0 BYTES UPLOADED", 14, BT_EMERALD, style="mono", bold=True, anchor="ra")
    draw.line((_s(m + 34), _s(1106), _s(W - m - 34), _s(1106)), fill=BT_BORDER, width=_s(1))

    checks = [
        ("原始文件", "严格只读访问"),
        ("网络状态", "默认完全关闭"),
        ("敏感过滤", "自动跳过凭证与密钥"),
        ("输出范围", "仅聚合统计，不含正文"),
    ]
    cw = (W - 2 * m - 68) / 4
    for i, (k, v) in enumerate(checks):
        cx = m + 34 + i * cw
        _text(draw, cx, 1134, k, 13, BT_FAINT, style="sans", bold=True)
        _text(draw, cx, 1164, v, 15, BT_INK, style="sans", bold=True)
    _text(draw, m + 34, 1212, f"Agent Wrapped · {data['year']} 本地多 Agent 使用分析工具", 13, BT_MUTED, style="sans")

    _bt_footer(draw, 4, "完 · 共 4 页全套年报")
    return canvas


# ======================================================================
# Public API & Contact Sheets
# ======================================================================
def render_card_series(report: Mapping[str, Any], theme: str = "Editorial") -> list[Image.Image]:
    theme_key = theme if theme in THEMES else "Editorial"
    data = _extract_deck_data(report)
    if theme_key == "Editorial":
        return [_ed_page_01(data), _ed_page_02(data), _ed_page_03(data), _ed_page_04(data)]
    if theme_key == "Receipt":
        return [_rc_page_01(data), _rc_page_02(data), _rc_page_03(data), _rc_page_04(data)]
    return [_bt_page_01(data), _bt_page_02(data), _bt_page_03(data), _bt_page_04(data)]


def export_theme_strip(paths: list[Path], theme: str, output_path: Path) -> Path:
    tw, th = 420, 525
    pad_x, pad_y = 32, 30
    gap = 20
    header_h = 64
    label_h = 34
    cw = pad_x * 2 + 4 * tw + 3 * gap
    ch = pad_y * 2 + header_h + th + label_h
    sheet = Image.new("RGB", (cw, ch), (20, 22, 26))
    draw = ImageDraw.Draw(sheet)

    font_title = base._load_font(15, style="sans", bold=True, text="中文标题")
    font_sub = base._load_font(10, style="sans", bold=False, text="中文子标题")
    title_str = THEME_TITLES_ZH.get(theme, theme)
    draw.text((pad_x, pad_y), f"{title_str}  ·  gflow 视觉增强四联版", font=font_title, fill=(242, 245, 248))
    draw.text((cw - pad_x, pad_y + 8), "4 × 1080×1350 (4:5)", font=font_sub, fill=(148, 163, 184), anchor="ra")

    for i, p in enumerate(paths[:4]):
        x = pad_x + i * (tw + gap)
        y = pad_y + header_h
        with Image.open(p) as src:
            thumb = src.convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x, y))
        draw.text((x, y + th + 10), PAGE_TITLES_ZH[PAGE_NAMES[i]], font=font_sub, fill=(215, 222, 232))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, "PNG", optimize=True)
    return output_path


def export_card_series(
    report: Mapping[str, Any],
    output_dir: str | Path,
    *,
    theme: str = "Editorial",
    stem: str = "agent_wrapped",
    include_strip: bool = True,
) -> list[Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for page_name, hi_res in zip(PAGE_NAMES, render_card_series(report, theme), strict=True):
        path = output / f"{stem}_{theme.lower()}_{page_name}.png"
        hi_res.convert("RGB").resize((W, H), Image.Resampling.LANCZOS).save(path, "PNG", optimize=True)
        paths.append(path)
    if include_strip:
        export_theme_strip(paths, theme, output / f"{stem}_{theme.lower()}_strip.png")
    return paths


def _export_contact_sheet(paths_by_theme: Mapping[str, list[Path]], output_path: Path) -> Path:
    tw, th = 300, 375
    margin_x, margin_y = 36, 30
    gap_x, gap_y = 18, 30
    label_h = 34
    col_hdr_h = 32
    header_h = 56
    active_themes = [t for t in THEMES if t in paths_by_theme]
    width = margin_x * 2 + 4 * tw + 3 * gap_x
    height = (
        margin_y * 2
        + header_h
        + col_hdr_h
        + len(active_themes) * (label_h + th)
        + max(0, len(active_themes) - 1) * gap_y
    )
    sheet = Image.new("RGB", (width, height), (20, 22, 26))
    draw = ImageDraw.Draw(sheet)

    font_title = base._load_font(15, style="sans", bold=True, text="中文")
    font_label = base._load_font(11, style="sans", bold=True, text="中文")
    font_page = base._load_font(9, style="sans", bold=True, text="中文")

    draw.text((margin_x, margin_y), "Agent Wrapped · gflow 视觉增强三套四联全览", font=font_title, fill=(242, 245, 248))
    draw.text((width - margin_x, margin_y + 8), "3 Styles × 4 Pages · 1080×1350", font=font_page, fill=(148, 163, 184), anchor="ra")

    col_y = margin_y + header_h
    for col, pname in enumerate(PAGE_NAMES):
        cx = margin_x + col * (tw + gap_x)
        draw.text((cx, col_y), PAGE_TITLES_ZH[pname], font=font_page, fill=(148, 163, 184))

    for row, theme in enumerate(active_themes):
        y = col_y + col_hdr_h + row * (label_h + th + gap_y)
        draw.text((margin_x, y + 4), THEME_TITLES_ZH.get(theme, theme), font=font_label, fill=(235, 240, 248))
        for col, path in enumerate(paths_by_theme[theme][:4]):
            x = margin_x + col * (tw + gap_x)
            with Image.open(path) as source:
                thumb = source.convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            sheet.paste(thumb, (x, y + label_h))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, "PNG", optimize=True)
    return output_path


def export_all_card_series(
    report: Mapping[str, Any],
    output_dir: str | Path,
    *,
    stem: str = "agent_wrapped",
    themes: tuple[str, ...] = THEMES,
) -> dict[str, list[Path]]:
    paths_by_theme = {theme: export_card_series(report, output_dir, theme=theme, stem=stem) for theme in themes}
    _export_contact_sheet(paths_by_theme, Path(output_dir) / f"{stem}_series_contact_sheet.png")
    return paths_by_theme
