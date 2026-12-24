"""Mobile-first high-density 4-card narrative deck renderer for Agent Wrapped (3 themes x 4 pages).

Engineered specifically for effortless readability on smartphone screens (WeChat Moments /
Xiaohongshu / mobile gallery) at 4:5 (1080x1350, 2x supersampled 2160x2700 -> LANCZOS):
  - Tight outer margins (32-36px) & dense modular grids maximize usable canvas width (~1010px)
  - Mobile-legible typography floor (17-20px captions, 21-26px body/lists, 28-34px headings,
    60-74px KPI figures, 120-136px Hero numbers) — crisp on a 6-inch phone without zooming
  - Locale-aware compact units (万 / 亿 / 万亿 for Chinese cards; K / M / B / T for English)
  - 18+ bespoke procedural & AI artistic components across Editorial, Receipt, and BentoLight.
"""
from __future__ import annotations

from datetime import date, timedelta
import math
import random
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import art_components as art
from . import share_card_new as base

PAGE_NAMES = ("overview", "agents", "rhythm", "workbench")
PAGE_TITLES_ZH = {
    "overview": "01 封面总览",
    "agents": "02 阵营兵器",
    "rhythm": "03 节奏效率",
    "workbench": "04 年度收官",
}
THEMES = ("Editorial", "Receipt", "BentoLight", "Terminal")
THEME_TITLES_ZH = {
    "Editorial": "瑞士印艺典藏画报",
    "Receipt": "复古热敏分段票据",
    "BentoLight": "极简瓷光工作台",
    "Terminal": "极客终端命令行",
}

W, H = base.W, base.H
SW, SH = base.SW, base.SH
ASSET_DIR = base.ASSET_DIR

WEEKDAY_KEYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAY_LABELS_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
WEEKDAY_SHORT_ZH = ("一", "二", "三", "四", "五", "六", "日")

TOPIC_MAP_ZH = {
    "Coding": "代码开发",
    "Code": "代码开发",
    "Programming": "代码开发",
    "Debugging": "排查调试",
    "Debug": "排查调试",
    "Research": "调研检索",
    "Writing": "文档写作",
    "Design": "方案设计",
    "Data": "数据分析",
    "DevOps": "工程运维",
    "General": "综合协作",
    "Other": "日常对话",
    "Chat": "自由探讨",
}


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


def _fmt(val: int | float, locale: str = "zh") -> str:
    return base._fmt_compact(val, locale=locale)


def _derive_title(data: Mapping[str, Any]) -> str:
    if data["tool_calls"] >= 500:
        return "多智能体指挥官"
    if data["peak_hour"] >= 22 or data["peak_hour"] <= 3:
        return "深夜代码守夜人"
    if data["agent_count"] >= 4:
        return "跨平台协作调度者"
    return "本地智能深度构建者"


def _extract_deck_data(report: Mapping[str, Any]) -> dict[str, Any]:
    data = base._extract_metrics(report)
    loc = str(report.get("locale") or "zh")
    data["locale"] = loc
    total = int(data["tokens"] or 0)
    cached = int(data["cached_tokens"] or 0)
    out_tok = int(data["output_tokens"] or 0)
    reason = int(data["reasoning_tokens"] or 0)
    in_tok = int(data["input_tokens"] or 0)
    if total > 0 and (in_tok + cached + out_tok) > int(total * 1.02):
        in_tok = max(0, total - cached - out_tok - reason)
        data["input_tokens"] = in_tok
    tok_sum = max(1, in_tok + out_tok + cached + reason)
    data["tok_sum"] = tok_sum
    data["cache_pct"] = min(99, int(round(100 * cached / tok_sum))) if cached > 0 else 0
    data["personality"] = str(report.get("personality") or _derive_title(data))
    data["headline"] = str(
        report.get("headline")
        or f"在 {data['active_days']} 个活跃日里，与 {data['agent_count']} 个本地智能体完成 {data['sessions']:,} 次协作。"
    ).replace("Agent", "智能体")

    # Preserve up to 6 tools & 6 models directly
    raw_tools = report.get("top_tools") or {}
    parsed_tools: list[tuple[str, int]] = []
    if isinstance(raw_tools, Mapping):
        for name, cnt in sorted(raw_tools.items(), key=lambda kv: int(kv[1] or 0), reverse=True):
            c = int(cnt or 0)
            if name and c > 0:
                parsed_tools.append((str(name), c))
    else:
        for item in raw_tools:
            if isinstance(item, Mapping):
                name = str(item.get("tool_name") or item.get("tool") or item.get("name") or "")
                cnt = int(item.get("count") or item.get("calls") or 0)
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                name, cnt = str(item[0]), int(item[1] or 0)
            else:
                continue
            if name and cnt > 0:
                parsed_tools.append((name, cnt))
    if parsed_tools:
        data["top_tools"] = parsed_tools[:6]

    raw_models = report.get("top_models") or []
    parsed_models: list[str] = []
    for item in raw_models:
        if isinstance(item, Mapping):
            mname = str(item.get("model") or item.get("name") or "")
        elif isinstance(item, (list, tuple)) and item:
            mname = str(item[0])
        else:
            mname = str(item or "")
        if mname and mname.lower() != "unknown" and mname not in parsed_models:
            parsed_models.append(mname)
    if parsed_models:
        data["top_models"] = parsed_models[:6]

    # Daily counts for heatmap
    raw_daily = report.get("daily_counts") or {}
    daily_counts: dict[str, int] = {}
    if isinstance(raw_daily, Mapping):
        for k, v in raw_daily.items():
            try:
                cnt = int(v or 0)
                if cnt > 0:
                    daily_counts[str(k)[:10]] = cnt
            except (TypeError, ValueError):
                continue
    data["daily_counts"] = daily_counts
    data["max_daily"] = int(report.get("max_daily_conversations") or max(daily_counts.values(), default=0))

    # Weekdays
    raw_wd = report.get("weekdays") or {}
    weekdays = [int(raw_wd.get(k, 0) or 0) for k in WEEKDAY_KEYS]
    data["weekdays"] = weekdays
    if any(weekdays):
        pk_wd = weekdays.index(max(weekdays))
        data["peak_weekday_idx"] = pk_wd
        data["peak_weekday_zh"] = WEEKDAY_LABELS_ZH[pk_wd]
    else:
        data["peak_weekday_idx"] = 0
        data["peak_weekday_zh"] = "暂无"

    # Topics DNA
    raw_topics = report.get("topics") or {}
    topic_rows: list[tuple[str, int]] = []
    if isinstance(raw_topics, Mapping):
        merged: dict[str, int] = {}
        for k, v in raw_topics.items():
            cnt = int(v or 0)
            if cnt <= 0:
                continue
            label = TOPIC_MAP_ZH.get(str(k), str(k))
            merged[label] = merged.get(label, 0) + cnt
        topic_rows = sorted(merged.items(), key=lambda kv: kv[1], reverse=True)[:5]
    data["topics"] = topic_rows

    # Circadian 3-bucket split
    hvals = data["hourly"]
    night_c = sum(hvals[0:6])
    day_c = sum(hvals[6:18])
    eve_c = sum(hvals[18:24])
    h_tot = max(1, night_c + day_c + eve_c)
    if night_c + day_c + eve_c > 0:
        day_p = int(round(100 * day_c / h_tot))
        eve_p = int(round(100 * eve_c / h_tot))
        night_p = max(0, 100 - day_p - eve_p)
    else:
        day_p, eve_p, night_p = 0, 0, 0
    data["circadian"] = [
        ("日间", day_c, day_p),
        ("晚间", eve_c, eve_p),
        ("深夜", night_c, night_p),
    ]

    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    data["top_agent_pct"] = int(round(100 * agents[0]["sessions"] / tot_s)) if agents else 0
    data["sessions_per_day"] = data["sessions"] / max(1, data["active_days"])
    data["messages_per_session"] = data["messages"] / max(1, data["sessions"])
    data["tools_per_session"] = data["tool_calls"] / max(1, data["sessions"])
    data["monthly_total"] = sum(data["monthly"])
    data["peak_month"] = (data["monthly"].index(max(data["monthly"])) + 1) if any(data["monthly"]) else 0

    # Human analogies (locale-aware units!)
    books_equiv = total // 500_000
    if books_equiv >= 10_000:
        books_str = f"≈ 精读 {_fmt(books_equiv, loc)}本《三体》"
    elif books_equiv >= 1:
        books_str = f"≈ 精读 {books_equiv:,}本《三体》"
    elif total > 0:
        books_str = f"≈ 精读 {max(1, total // 1_500):,}篇长文"
    else:
        books_str = "等待首次本地扫描"

    code_lines = out_tok // 15
    if code_lines >= 1:
        code_str = f"生成 {_fmt(code_lines, loc)}行代码"
    elif data["messages"] > 0:
        code_str = f"沉淀 {data['messages']:,}轮对话"
    else:
        code_str = "纯本地离线分析"
    data["analogy_line"] = f"{books_str} · {code_str}"

    # 5-Axis Radar + Rank
    if data["sessions"] <= 0:
        scores = [0, 0, 0, 0, 0]
    else:
        s_breadth = min(100, int(round(min(data["agent_count"], 7) / 7 * 90 + (10 if data["agent_count"] >= 5 else 0))))
        s_cache = min(100, max(18, data["cache_pct"]))
        s_auto = min(100, int(round(min(data["tools_per_session"], 55.0) / 55.0 * 65 + min(data["tool_calls"], 80_000) / 80_000 * 35)))
        s_auto = max(12, s_auto) if data["tool_calls"] > 0 else 8
        streak_val = data["longest_streak"] or data["active_days"]
        s_grit = max(15, min(100, int(round(min(streak_val, 60) / 60 * 55 + min(data["active_days"], 150) / 150 * 45))))
        s_depth = max(18, min(100, int(round(min(data["messages_per_session"], 35.0) / 35.0 * 50 + min(total, 5_000_000_000) / 5_000_000_000 * 50))))
        scores = [s_breadth, s_cache, s_auto, s_grit, s_depth]

    radar_labels = ("平台广度", "缓存效率", "工具自动", "持续毅力", "深度协作")
    data["radar_axes"] = list(zip(radar_labels, scores))
    avg_score = int(round(sum(scores) / len(scores))) if scores else 0
    data["radar_avg"] = avg_score
    if avg_score >= 82:
        data["rank_code"], data["rank_title"] = "SSS", "殿堂级指挥官"
    elif avg_score >= 68:
        data["rank_code"], data["rank_title"] = "SS", "传奇级建筑师"
    elif avg_score >= 50:
        data["rank_code"], data["rank_title"] = "S", "精英级构建者"
    elif avg_score >= 30:
        data["rank_code"], data["rank_title"] = "A+", "进阶协作者"
    else:
        data["rank_code"], data["rank_title"] = "A", "启程探索者"

    streak_n = data["longest_streak"] or data["active_days"]
    data["tags"] = [
        f"#{data['personality'][:7]}",
        f"#缓存 {data['cache_pct']}%" if data["cache_pct"] >= 30 else "#直连派",
        f"#{data['peak_hour']:02d}点巅峰",
        f"#连击{streak_n}天" if streak_n > 0 else "#全新启程",
        f"#{_fmt(data['tool_calls'], loc)}工具" if data["tool_calls"] > 0 else "#纯思辨",
        f"#{data['peak_month']}月冲刺王" if data["peak_month"] > 0 else "#零上传",
    ]

    bdate_short = data["busiest_date"][5:] if len(data["busiest_date"]) >= 10 else (data["busiest_date"] or "—")
    data["badges"] = [
        ("crown", "王牌搭档", f"{_fit(data['top_agent'], 16, 136)} {data['top_agent_pct']}%"),
        ("bolt", "缓存节流", f"省 {_fmt(cached, loc)}"),
        ("flame", "毅力连击", f"连续 {streak_n} 天"),
        ("gear", "自动执行", f"场均 {data['tools_per_session']:.1f} 次"),
        ("clock", "单日爆发", f"{bdate_short} · {data['max_daily']}次"),
        ("shield", "本地零上传", f"{data['agent_count']} 平台只读"),
    ]
    data["milestones"] = list(report.get("achievements") or [])[:3]
    return data


# ======================================================================
# Shared Mobile-Legible Vector & Compositing Helpers
# ======================================================================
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


def _paste_asset(canvas: Image.Image, filename: str, x: float, y: float, w: float, h: float, *, multiply: bool = False) -> bool:
    path = ASSET_DIR / filename
    if not path.exists():
        return False
    try:
        im = Image.open(path)
        base._paste_soft_vignette(canvas, im, (_s(x), _s(y)), (_s(w), _s(h)), multiply=multiply)
        return True
    except OSError:
        return False


def _paste_cover_panel(
    canvas: Image.Image,
    filename: str,
    box: tuple[float, float, float, float],
    *,
    radius: float = 0,
    fallback_rgb: tuple[int, int, int] = (24, 24, 22),
    left_scrim_rgb: tuple[int, int, int] | None = None,
    left_scrim_alpha: int = 165,
    shadow: bool = False,
    border_rgba: tuple[int, int, int, int] | None = None,
) -> None:
    x1, y1, x2, y2 = box
    pw, ph = max(2, _s(x2 - x1)), max(2, _s(y2 - y1))
    sx1, sy1 = _s(x1), _s(y1)

    if shadow:
        sh = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh, "RGBA")
        if radius > 0:
            sd.rounded_rectangle((sx1, sy1 + _s(8), sx1 + pw, sy1 + ph + _s(8)), radius=_s(radius), fill=(15, 23, 42, 42))
        else:
            sd.rectangle((sx1, sy1 + _s(6), sx1 + pw, sy1 + ph + _s(6)), fill=(15, 23, 42, 34))
        sh = sh.filter(ImageFilter.GaussianBlur(_s(16)))
        canvas.alpha_composite(sh)

    path = ASSET_DIR / filename
    if path.exists():
        try:
            tile = ImageOps.fit(Image.open(path).convert("RGBA"), (pw, ph), method=Image.Resampling.LANCZOS)
        except OSError:
            tile = Image.new("RGBA", (pw, ph), (*fallback_rgb, 255))
    else:
        tile = Image.new("RGBA", (pw, ph), (*fallback_rgb, 255))

    if left_scrim_rgb is not None and left_scrim_alpha > 0:
        strip = Image.new("L", (pw, 1), 0)
        for ix in range(pw):
            frac = ix / max(1, pw - 1)
            if frac <= 0.45:
                a = left_scrim_alpha
            elif frac <= 0.80:
                t = (frac - 0.45) / 0.35
                a = int(left_scrim_alpha * max(0.0, 1.0 - t) ** 1.4)
            else:
                a = 0
            strip.putpixel((ix, 0), max(0, min(255, a)))
        scrim = Image.new("RGBA", (pw, ph), (*left_scrim_rgb, 255))
        scrim.putalpha(strip.resize((pw, ph)))
        tile.alpha_composite(scrim)

    mask = Image.new("L", (pw, ph), 255 if radius <= 0 else 0)
    if radius > 0:
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), radius=_s(radius), fill=255)
    tile.putalpha(mask)
    canvas.alpha_composite(tile, (sx1, sy1))

    if border_rgba is not None:
        od = ImageDraw.Draw(canvas, "RGBA")
        if radius > 0:
            od.rounded_rectangle((sx1, sy1, sx1 + pw, sy1 + ph), radius=_s(radius), outline=border_rgba, width=_s(1.5))
        else:
            od.rectangle((sx1, sy1, sx1 + pw, sy1 + ph), outline=border_rgba, width=_s(1.5))


def _paste_cropped_woodcut(canvas: Image.Image, filename: str, center_x: float, top_y: float, box_w: float, box_h: float) -> bool:
    path = ASSET_DIR / filename
    if not path.exists():
        return False
    try:
        im = Image.open(path).convert("RGB")
        inv = ImageOps.invert(im.convert("L"))
        bbox = inv.point(lambda p: 255 if p > 35 else 0).getbbox()
        if bbox:
            pad_px = max(10, int(max(bbox[2] - bbox[0], bbox[3] - bbox[1]) * 0.10))
            im = im.crop((max(0, bbox[0] - pad_px), max(0, bbox[1] - pad_px), min(im.width, bbox[2] + pad_px), min(im.height, bbox[3] + pad_px)))
        ratio = min(box_w / max(1, im.width), box_h / max(1, im.height))
        rw, rh = max(18, int(im.width * ratio)), max(18, int(im.height * ratio))
        dx = int(round(center_x - rw / 2))
        dy = int(round(top_y + (box_h - rh) / 2))
        base._paste_soft_vignette(canvas, im, (_s(dx), _s(dy)), (_s(rw), _s(rh)), multiply=True)
        return True
    except OSError:
        return False


def _paste_frieze_band(canvas: Image.Image, filename: str, x: float, y: float, w: float, h: float) -> bool:
    path = ASSET_DIR / filename
    if not path.exists():
        return False
    try:
        im = Image.open(path).convert("RGB")
        inv = ImageOps.invert(im.convert("L"))
        bbox = inv.point(lambda p: 255 if p > 30 else 0).getbbox()
        if bbox:
            im = im.crop((0, max(0, bbox[1] - 4), im.width, min(im.height, bbox[3] + 4)))
        fitted = ImageOps.fit(im, (_s(w), _s(h)), method=Image.Resampling.LANCZOS).convert("RGB")
        sx, sy = _s(x), _s(y)
        fw, fh = fitted.size
        base_crop = canvas.crop((sx, sy, sx + fw, sy + fh)).convert("RGB")
        blended = ImageChops.multiply(base_crop, fitted)
        canvas.paste(Image.blend(base_crop, blended, 0.72), (sx, sy))
        return True
    except OSError:
        return False


def _alpha_overlay(canvas: Image.Image, draw_fn) -> None:
    layer = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer, "RGBA"))
    canvas.alpha_composite(layer)


def _draw_trend_overlay(draw: ImageDraw.ImageDraw, pts: list[tuple[float, float]], line_color: tuple[int, int, int], dot_fill: tuple[int, int, int], dot_ring: tuple[int, int, int]) -> None:
    if len(pts) < 2:
        return
    draw.line([(_s(x), _s(y)) for x, y in pts], fill=(*line_color, 215), width=_s(3.0), joint="curve")
    for x, y in pts:
        draw.ellipse((_s(x - 4.5), _s(y - 4.5), _s(x + 4.5), _s(y + 4.5)), fill=(*dot_fill, 255), outline=(*dot_ring, 255), width=_s(2.2))


def _draw_annual_heatmap(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float,
    daily_counts: Mapping[str, int],
    year: int,
    levels: list[tuple[int, int, int]],
    label_color: tuple[int, int, int],
    *,
    cell_radius: float = 4.0,
) -> None:
    """Mobile-optimized chunky GitHub-style daily heatmap (larger squares, 16px labels)."""
    parsed_dates: list[date] = []
    for ds in daily_counts:
        try:
            parsed_dates.append(date.fromisoformat(ds))
        except ValueError:
            continue

    if parsed_dates:
        min_d, max_d = min(parsed_dates), max(parsed_dates)
        recent_22 = [d for d in parsed_dates if d >= max_d - timedelta(days=22 * 7)]
        if len(recent_22) >= max(5, int(len(parsed_dates) * 0.82)):
            n_weeks = 24
        else:
            n_weeks = 36
        end_d = max_d + timedelta(days=(6 - max_d.weekday()))
        start_d = end_d - timedelta(days=n_weeks * 7 - 1)
    else:
        n_weeks = 24
        end_d = date(year, 12, 31)
        end_d = end_d + timedelta(days=(6 - end_d.weekday()))
        start_d = end_d - timedelta(days=n_weeks * 7 - 1)

    left_lbl_w = 34.0
    top_lbl_h = 28.0
    bot_leg_h = 28.0
    grid_x = x + left_lbl_w
    grid_y = y + top_lbl_h
    grid_w = max(80.0, w - left_lbl_w)
    grid_h = max(60.0, h - top_lbl_h - bot_leg_h)

    gap = 4.5 if n_weeks <= 24 else 3.2
    cell = min((grid_w - gap * (n_weeks - 1)) / n_weeks, (grid_h - gap * 6) / 7)
    cell = max(6.0, cell)
    actual_grid_w = n_weeks * cell + (n_weeks - 1) * gap
    actual_grid_h = 7 * cell + 6 * gap
    gx0 = grid_x + (grid_w - actual_grid_w) / 2
    gy0 = grid_y + (grid_h - actual_grid_h) / 2

    nz_vals = sorted(v for v in daily_counts.values() if v > 0)
    if nz_vals:
        q1 = nz_vals[max(0, int(len(nz_vals) * 0.25) - 1)]
        q2 = nz_vals[max(0, int(len(nz_vals) * 0.55) - 1)]
        q3 = nz_vals[max(0, int(len(nz_vals) * 0.82) - 1)]
    else:
        q1, q2, q3 = 1, 3, 6

    for row_idx, lbl in ((0, "一"), (2, "三"), (4, "五"), (6, "日")):
        ly = gy0 + row_idx * (cell + gap) + cell / 2
        _text(draw, gx0 - 10, ly, lbl, 15, label_color, style="sans", bold=True, anchor="rm")

    last_month = -1
    last_label_x = -999.0
    for wk in range(n_weeks):
        wk_start = start_d + timedelta(days=wk * 7)
        cx = gx0 + wk * (cell + gap)
        if wk_start.month != last_month and (cx - last_label_x) >= 62:
            _text(draw, cx, gy0 - 22, f"{wk_start.month}月", 16, label_color, style="sans", bold=True)
            last_month = wk_start.month
            last_label_x = cx

        for dow in range(7):
            cur_d = wk_start + timedelta(days=dow)
            cnt = int(daily_counts.get(cur_d.isoformat(), 0) or 0)
            lv = 0 if cnt <= 0 else (1 if cnt <= q1 else (2 if cnt <= q2 else (3 if cnt <= q3 else 4)))
            cy = gy0 + dow * (cell + gap)
            col = levels[min(lv, len(levels) - 1)]
            if cell_radius > 0:
                draw.rounded_rectangle((_s(cx), _s(cy), _s(cx + cell), _s(cy + cell)), radius=_s(min(cell_radius, cell / 3)), fill=(*col, 255))
            else:
                draw.rectangle((_s(cx), _s(cy), _s(cx + cell), _s(cy + cell)), fill=(*col, 255))

    leg_y = gy0 + actual_grid_h + 10
    leg_cell = 15.0
    leg_x = gx0 + actual_grid_w - (len(levels) * (leg_cell + 5) + 28)
    _text(draw, leg_x - 8, leg_y + leg_cell / 2, "低", 15, label_color, style="sans", bold=True, anchor="rm")
    for idx, col in enumerate(levels):
        lx = leg_x + idx * (leg_cell + 5)
        if cell_radius > 0:
            draw.rounded_rectangle((_s(lx), _s(leg_y), _s(lx + leg_cell), _s(leg_y + leg_cell)), radius=_s(3), fill=(*col, 255))
        else:
            draw.rectangle((_s(lx), _s(leg_y), _s(lx + leg_cell), _s(leg_y + leg_cell)), fill=(*col, 255))
    _text(draw, leg_x + len(levels) * (leg_cell + 5) + 6, leg_y + leg_cell / 2, "高", 15, label_color, style="sans", bold=True, anchor="lm")

    span_txt = f"活跃 {len(parsed_dates)} 天 · 近 {n_weeks} 周趋势" if parsed_dates else "等待本地活跃记录"
    _text(draw, gx0, leg_y + leg_cell / 2, span_txt, 15, label_color, style="sans", bold=True, anchor="lm")


def _draw_radar_chart(
    canvas: Image.Image,
    cx: float,
    cy: float,
    radius: float,
    axes: list[tuple[str, int]],
    *,
    stroke_rgb: tuple[int, int, int],
    fill_rgba: tuple[int, int, int, int],
    grid_rgb: tuple[int, int, int],
    label_rgb: tuple[int, int, int],
    score_rgb: tuple[int, int, int],
    dot_fill_rgb: tuple[int, int, int] = (255, 255, 255),
) -> None:
    """Mobile-legible 5-axis capability radar chart (18px labels, 17px scores)."""
    n = len(axes) or 5
    angles = [-math.pi / 2 + i * (2 * math.pi / n) for i in range(n)]

    def _pt(ang: float, r: float) -> tuple[float, float]:
        return cx + math.cos(ang) * r, cy + math.sin(ang) * r

    draw = ImageDraw.Draw(canvas, "RGBA")
    for ring in (0.25, 0.5, 0.75, 1.0):
        ring_pts = [(_s(px), _s(py)) for px, py in (_pt(a, radius * ring) for a in angles)]
        draw.polygon(ring_pts, outline=(*grid_rgb, 190 if ring == 1.0 else 120), width=_s(1.6 if ring == 1.0 else 1.1))
    for a in angles:
        ex, ey = _pt(a, radius)
        draw.line((_s(cx), _s(cy), _s(ex), _s(ey)), fill=(*grid_rgb, 135), width=_s(1.1))

    val_pts = [_pt(a, radius * max(0.08, min(1.0, sc / 100.0))) for a, (_, sc) in zip(angles, axes)]
    s_val_pts = [(_s(px), _s(py)) for px, py in val_pts]
    art._overlay(canvas, lambda d: d.polygon(s_val_pts, fill=fill_rgba), box=(cx - radius - 8, cy - radius - 8, cx + radius + 8, cy + radius + 8))

    draw = ImageDraw.Draw(canvas, "RGBA")
    if len(s_val_pts) >= 3:
        draw.line([*s_val_pts, s_val_pts[0]], fill=(*stroke_rgb, 255), width=_s(3.2), joint="curve")
    for px, py in val_pts:
        draw.ellipse((_s(px - 5.5), _s(py - 5.5), _s(px + 5.5), _s(py + 5.5)), fill=(*dot_fill_rgb, 255), outline=(*stroke_rgb, 255), width=_s(2.4))

    for i, (a, (lbl, sc)) in enumerate(zip(angles, axes)):
        if i == 0:
            lx, ly = _pt(a, radius + 34)
            anchor = "mb"
            _text(draw, lx, ly - 22, lbl, 18, label_rgb, style="sans", bold=True, anchor="mm")
            _text(draw, lx, ly - 1, f"{sc}分", 17, score_rgb, style="mono", bold=True, anchor="mm")
        elif i == 1:
            lx, ly = _pt(a, radius + 22)
            _text(draw, lx + 4, ly - 11, lbl, 18, label_rgb, style="sans", bold=True, anchor="lm")
            _text(draw, lx + 4, ly + 12, f"{sc}分", 17, score_rgb, style="mono", bold=True, anchor="lm")
        elif i == 2:
            lx, ly = _pt(a, radius + 26)
            _text(draw, lx, ly + 2, lbl, 18, label_rgb, style="sans", bold=True, anchor="ma")
            _text(draw, lx, ly + 25, f"{sc}分", 17, score_rgb, style="mono", bold=True, anchor="ma")
        elif i == 3:
            lx, ly = _pt(a, radius + 26)
            _text(draw, lx, ly + 2, lbl, 18, label_rgb, style="sans", bold=True, anchor="ma")
            _text(draw, lx, ly + 25, f"{sc}分", 17, score_rgb, style="mono", bold=True, anchor="ma")
        else:
            lx, ly = _pt(a, radius + 22)
            _text(draw, lx - 4, ly - 11, lbl, 18, label_rgb, style="sans", bold=True, anchor="rm")
            _text(draw, lx - 4, ly + 12, f"{sc}分", 17, score_rgb, style="mono", bold=True, anchor="rm")


def _draw_weekday_bars(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    w: float,
    h: float,
    weekdays: list[int],
    *,
    peak_rgb: tuple[int, int, int],
    bar_rgb: tuple[int, int, int],
    empty_rgb: tuple[int, int, int],
    label_rgb: tuple[int, int, int],
    radius: float = 5.0,
) -> None:
    peak = max(weekdays) if any(weekdays) else 1
    top_y = y + 28
    bot_y = y + h - 30
    step = w / 7
    for i, val in enumerate(weekdays):
        bx1 = x + i * step + 5
        bx2 = x + (i + 1) * step - 5
        bh = max(8, int((bot_y - top_y) * (val / peak))) if val > 0 else 6
        is_pk = val == peak and val > 0
        col = peak_rgb if is_pk else (bar_rgb if val > 0 else empty_rgb)
        if radius > 0:
            draw.rounded_rectangle((_s(bx1), _s(bot_y - bh), _s(bx2), _s(bot_y)), radius=_s(radius), fill=(*col, 255))
        else:
            draw.rectangle((_s(bx1), _s(bot_y - bh), _s(bx2), _s(bot_y)), fill=(*col, 255))
        cx = (bx1 + bx2) / 2
        if is_pk:
            _text(draw, cx, bot_y - bh - 24, str(val), 16, peak_rgb, style="mono", bold=True, anchor="ma")
        _text(draw, cx, bot_y + 10, WEEKDAY_SHORT_ZH[i], 18, peak_rgb if is_pk else label_rgb, style="sans", bold=True, anchor="ma")


def _draw_badge_icon(draw: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, r: float, fg_rgb: tuple[int, int, int], bg_rgba: tuple[int, int, int, int], *, rounded: bool = True) -> None:
    if rounded:
        draw.rounded_rectangle((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), radius=_s(r * 0.52), fill=bg_rgba)
    else:
        draw.rectangle((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), fill=bg_rgba)
    c = (*fg_rgb, 255)
    w = _s(2.4)
    u = r * 0.48
    if kind == "crown":
        pts = [(_s(cx - u), _s(cy + u * 0.65)), (_s(cx - u), _s(cy - u * 0.45)), (_s(cx - u * 0.35), _s(cy + u * 0.1)), (_s(cx), _s(cy - u * 0.75)), (_s(cx + u * 0.35), _s(cy + u * 0.1)), (_s(cx + u), _s(cy - u * 0.45)), (_s(cx + u), _s(cy + u * 0.65))]
        draw.line([*pts, pts[0]], fill=c, width=w, joint="curve")
    elif kind == "bolt":
        pts = [(_s(cx + u * 0.15), _s(cy - u)), (_s(cx - u * 0.65), _s(cy + u * 0.1)), (_s(cx + u * 0.05), _s(cy + u * 0.1)), (_s(cx - u * 0.2), _s(cy + u)), (_s(cx + u * 0.65), _s(cy - u * 0.15)), (_s(cx - u * 0.05), _s(cy - u * 0.15))]
        draw.polygon(pts, fill=c)
    elif kind == "flame":
        pts = [(_s(cx), _s(cy - u)), (_s(cx + u * 0.75), _s(cy + u * 0.15)), (_s(cx + u * 0.35), _s(cy + u * 0.9)), (_s(cx - u * 0.35), _s(cy + u * 0.9)), (_s(cx - u * 0.75), _s(cy + u * 0.15))]
        draw.polygon(pts, outline=c, width=w)
        draw.ellipse((_s(cx - u * 0.28), _s(cy + u * 0.08), _s(cx + u * 0.28), _s(cy + u * 0.68)), fill=c)
    elif kind == "gear":
        draw.ellipse((_s(cx - u * 0.75), _s(cy - u * 0.75), _s(cx + u * 0.75), _s(cy + u * 0.75)), outline=c, width=w)
        draw.ellipse((_s(cx - u * 0.28), _s(cy - u * 0.28), _s(cx + u * 0.28), _s(cy + u * 0.28)), fill=c)
        for deg in range(0, 360, 60):
            rad = math.radians(deg)
            draw.line((_s(cx + math.cos(rad) * u * 0.72), _s(cy + math.sin(rad) * u * 0.72), _s(cx + math.cos(rad) * u * 1.05), _s(cy + math.sin(rad) * u * 1.05)), fill=c, width=w)
    elif kind == "clock":
        draw.ellipse((_s(cx - u * 0.85), _s(cy - u * 0.85), _s(cx + u * 0.85), _s(cy + u * 0.85)), outline=c, width=w)
        draw.line((_s(cx), _s(cy), _s(cx), _s(cy - u * 0.5)), fill=c, width=w)
        draw.line((_s(cx), _s(cy), _s(cx + u * 0.45), _s(cy + u * 0.2)), fill=c, width=w)
    else:
        pts = [(_s(cx), _s(cy - u * 0.9)), (_s(cx + u * 0.8), _s(cy - u * 0.5)), (_s(cx + u * 0.65), _s(cy + u * 0.35)), (_s(cx), _s(cy + u * 0.95)), (_s(cx - u * 0.65), _s(cy + u * 0.35)), (_s(cx - u * 0.8), _s(cy - u * 0.5))]
        draw.polygon(pts, outline=c, width=w)
        draw.line((_s(cx - u * 0.3), _s(cy + u * 0.05), _s(cx - u * 0.04), _s(cy + u * 0.32), _s(cx + u * 0.38), _s(cy - u * 0.22)), fill=c, width=w)


def _draw_tag_pills(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    max_w: float,
    tags: list[str],
    palette: list[tuple[tuple[int, int, int, int], tuple[int, int, int], tuple[int, int, int, int] | None]],
    *,
    font_size: int = 19,
    pill_h: float = 42.0,
    radius: float = 21.0,
    gap_x: float = 10.0,
    gap_y: float = 10.0,
    max_rows: int = 2,
) -> float:
    cx, cy = float(x), float(y)
    row = 0
    for idx, tag in enumerate(tags):
        pw = min(max_w, _text_w(tag, font_size, style="sans", bold=True) + 28.0)
        if cx > x and cx + pw > x + max_w:
            row += 1
            if row >= max_rows:
                break
            cx = float(x)
            cy += pill_h + gap_y
        bg_rgba, fg_rgb, border_rgba = palette[idx % len(palette)]
        if radius > 0:
            draw.rounded_rectangle((_s(cx), _s(cy), _s(cx + pw), _s(cy + pill_h)), radius=_s(radius), fill=bg_rgba, outline=border_rgba, width=_s(1.2) if border_rgba else 0)
        else:
            draw.rectangle((_s(cx), _s(cy), _s(cx + pw), _s(cy + pill_h)), fill=bg_rgba, outline=border_rgba, width=_s(1.2) if border_rgba else 0)
        _text(draw, cx + pw / 2, cy + pill_h / 2, _fit(tag, font_size, pw - 16, bold=True), font_size, fg_rgb, style="sans", bold=True, anchor="mm")
        cx += pw + gap_x
    return cy + pill_h


# ======================================================================
# STYLE 1: Editorial — 瑞士印艺典藏画报（移动端大字高密版）
# ======================================================================
ED_PAPER = (244, 240, 232)
ED_PANEL = (238, 233, 223, 240)
ED_OBSIDIAN = (24, 24, 22)
ED_CREAM = (246, 241, 232)
ED_INK = (22, 22, 20)
ED_MUTED = (88, 83, 74)
ED_FAINT = (134, 128, 118)
ED_RULE = (200, 194, 182)
ED_VERMILION = (217, 74, 39)
ED_COBALT = (34, 78, 156)
ED_FOREST = (34, 110, 76)
ED_OCHRE = (182, 132, 52)


def _ed_base(data: Mapping[str, Any], page: int, section_tag: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    canvas = _load_bg("gflow_ed_paper_bg.jpg", ED_PAPER, veil_rgba=(244, 240, 232, 72))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 36
    draw.line((_s(m), _s(26), _s(W - m), _s(26)), fill=(*ED_INK, 255), width=_s(3))
    _text(draw, m, 36, "智能体年鉴", 22, ED_INK, style="serif", bold=True)
    _text(draw, W / 2, 38, f"{data['year']} · {section_tag}", 19, ED_MUTED, style="sans", bold=True, anchor="ma")
    _text(draw, W - m, 38, f"第 {page:02d}/04 页", 19, ED_VERMILION, style="sans", bold=True, anchor="ra")
    draw.line((_s(m), _s(68), _s(W - m), _s(68)), fill=(*ED_RULE, 255), width=_s(1.5))
    return canvas, draw


def _ed_footer(draw: ImageDraw.ImageDraw, next_hint: str) -> None:
    m = 36
    draw.line((_s(m), _s(1292), _s(W - m), _s(1292)), fill=(*ED_INK, 255), width=_s(2))
    _text(draw, m, 1306, "纯本地只读解析 · 0 字节云端上传", 17, ED_MUTED, style="sans", bold=True)
    _text(draw, W - m, 1306, next_hint, 17, ED_INK, style="sans", bold=True, anchor="ra")


def _ed_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 1, "封面总览")
    m = 36
    uw = W - 2 * m
    loc = data["locale"]

    # Bold Full-Width Obsidian Bauhaus Hero (y=80..480)
    _paste_cover_panel(canvas, "scene_editorial_hero.jpg", (m, 80, W - m, 480), radius=0, fallback_rgb=ED_OBSIDIAN, left_scrim_rgb=ED_OBSIDIAN, left_scrim_alpha=175, shadow=True, border_rgba=(*ED_INK, 255))
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rectangle((_s(m + 26), _s(104), _s(m + 226), _s(142)), fill=(*ED_VERMILION, 255))
    _text(draw, m + 126, 123, f"{data['year']} 年度使用档案", 18, ED_CREAM, style="sans", bold=True, anchor="mm")
    draw.rectangle((_s(m + 240), _s(104), _s(m + 456), _s(142)), fill=(38, 38, 34, 240), outline=(*ED_OCHRE, 220), width=_s(1.5))
    _text(draw, m + 348, 123, f"评级 {data['rank_code']} · 缓存 {data['cache_pct']}%", 18, ED_OCHRE, style="sans", bold=True, anchor="mm")

    _text(draw, m + 26, 162, "全年累计处理 Token", 22, (206, 200, 190), style="sans", bold=True)
    tok_hero = _fmt(data["tokens"], loc)
    _text(draw, m + 24, 198, tok_hero, 118 if len(tok_hero) >= 6 else 134, ED_CREAM, style="display", bold=True)
    _text(draw, m + 26, 346, f"精确 {data['tokens']:,} Token · {data['agent_count']} 个本地平台", 20, (238, 156, 126), style="sans", bold=True)

    # Bottom High-Contrast Analogy Strip inside Hero
    draw.rectangle((_s(m), _s(406), _s(W - m), _s(480)), fill=(16, 16, 14, 238))
    draw.line((_s(m), _s(406), _s(W - m), _s(406)), fill=(*ED_VERMILION, 220), width=_s(2.5))
    _text(draw, m + 26, 443, _fit(data["analogy_line"], 23, uw - 52, bold=True), 23, ED_CREAM, style="sans", bold=True, anchor="lm")

    # 2x3 Giant Mobile-Legible Editorial KPI Grid (y=494..1040)
    cells = [
        ("总会话数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次深度协作", ED_VERMILION),
        ("消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条问答往返", ED_INK),
        ("工具调用", f"{data['tool_calls']:,}", f"场均 {data['tools_per_session']:.1f} 次自动执行", ED_COBALT),
        ("活跃天数", f"{data['active_days']:,} 天", f"最长连续 {data['longest_streak'] or data['active_days']} 天不断档", ED_FOREST),
        ("单日峰值", f"{data['max_daily']:,} 次", f"最忙日期 {data['busiest_date'] or '—'}", ED_OCHRE),
        ("主力搭档", _fit(data["top_agent"], 42, 440, bold=True), f"占比 {data['top_agent_pct']}% · 高峰 {data['peak_hour']:02d}:00", ED_VERMILION),
    ]
    cw = (uw - 14) / 2
    ch = 172
    for idx, (lbl, val, sub, col) in enumerate(cells):
        r, c = divmod(idx, 2)
        x1 = m + c * (cw + 14)
        y1 = 494 + r * (ch + 14)
        draw.rectangle((_s(x1), _s(y1), _s(x1 + cw), _s(y1 + ch)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
        draw.rectangle((_s(x1), _s(y1), _s(x1 + cw), _s(y1 + 6)), fill=(*col, 255))
        _text(draw, x1 + 22, y1 + 20, f"0{idx + 1}  {lbl}", 20, ED_MUTED, style="sans", bold=True)
        vsz = 44 if idx == 5 else (56 if len(val) >= 7 else 64)
        _text(draw, x1 + 22, y1 + 56, val, vsz, ED_INK if idx in (0, 1) else col, style="display" if idx != 5 else "sans", bold=True)
        _text(draw, x1 + 22, y1 + 134, _fit(sub, 18, cw - 44), 18, ED_MUTED, style="sans", bold=True)

    # Swiss Bauhaus geometric divider ribbon
    art.draw_ed_bauhaus_ribbon(draw, m, 1052, uw, 22)

    # Bottom Persona Tag Block (y=1086..1278)
    draw.rectangle((_s(m), _s(1086), _s(W - m), _s(1278)), fill=(248, 245, 238, 240), outline=(*ED_INK, 230), width=_s(1.6))
    _paste_asset(canvas, "motif_swiss_editorial.jpg", W - m - 164, 1106, 150, 150, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 22, 1102, f"年度标签 · {data['personality']}", 21, ED_VERMILION, style="sans", bold=True)
    tag_palette = [
        ((246, 226, 219, 255), ED_VERMILION, (*ED_VERMILION, 200)),
        ((224, 234, 248, 255), ED_COBALT, (*ED_COBALT, 200)),
        ((222, 239, 231, 255), ED_FOREST, (*ED_FOREST, 200)),
        ((244, 236, 218, 255), ED_OCHRE, (*ED_OCHRE, 200)),
        ((236, 232, 224, 255), ED_INK, (*ED_INK, 180)),
        ((246, 226, 219, 255), ED_VERMILION, (*ED_VERMILION, 200)),
    ]
    _draw_tag_pills(draw, m + 22, 1142, uw - 200, data["tags"], tag_palette, font_size=19, pill_h=44, radius=0, gap_x=10, gap_y=12, max_rows=2)

    _ed_footer(draw, "下一页 → 02 阵营兵器")
    return canvas


def _ed_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 2, "阵营兵器")
    m = 36
    uw = W - 2 * m
    loc = data["locale"]
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    top_tok = _fmt(agents[0]["tokens"], loc) if agents else "0"

    # Dark Top-Agent Hero + Live Bauhaus Orbital Constellation (y=80..326)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle((_s(m), _s(80), _s(W - m), _s(326)), fill=(*ED_OBSIDIAN, 255))
    draw.rectangle((_s(m), _s(80), _s(m + 8), _s(326)), fill=(*ED_VERMILION, 255))

    dcx, dcy = m + 116, 203
    cols = [ED_VERMILION, ED_OCHRE, ED_COBALT, ED_FOREST, (148, 142, 132)]
    slices = [(a["sessions"], cols[i % len(cols)]) for i, a in enumerate(agents[:5])] or [(1, ED_VERMILION)]
    base._draw_donut(draw, dcx, dcy, 82, 52, slices, ED_OBSIDIAN, gap_deg=3.0)
    _text(draw, dcx, dcy - 10, f"{data['top_agent_pct']}%", 32, ED_CREAM, style="display", bold=True, anchor="mm")
    _text(draw, dcx, dcy + 20, "主力占比", 15, (194, 188, 178), style="sans", bold=True, anchor="mm")

    _text(draw, m + 224, 102, "年度王牌搭档", 19, ED_OCHRE, style="sans", bold=True)
    _text(draw, m + 224, 136, _fit(data["top_agent"], 52, 500, bold=True), 52, ED_CREAM, style="sans", bold=True)
    _text(draw, m + 224, 212, f"{agents[0]['sessions']:,} 次会话 · {top_tok} Token" if agents else "暂无记录", 22, (234, 158, 132), style="sans", bold=True)
    _text(draw, m + 224, 258, f"接入 {data['agent_count']} 个智能体 · {_fmt(data['tool_calls'], loc)} 次工具", 19, (190, 184, 174), style="sans")

    draw.rectangle((_s(W - m - 238), _s(94), _s(W - m - 14), _s(312)), fill=(*ED_PAPER, 255))
    art.draw_ed_orbital_constellation(canvas, W - m - 126, 203, 82, agents)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Top 5 Platforms Leaderboard (y=340..730)
    _text(draw, m, 344, "全平台协作排行榜", 26, ED_INK, style="sans", bold=True)
    _text(draw, W - m, 350, "会话占比  /  Token 总量", 18, ED_MUTED, style="sans", bold=True, anchor="ra")
    draw.line((_s(m), _s(384), _s(W - m), _s(384)), fill=(*ED_INK, 255), width=_s(2.5))

    max_s = max((a["sessions"] for a in agents), default=1) or 1
    bar_cols = [ED_VERMILION, ED_INK, ED_COBALT, ED_FOREST, ED_OCHRE]
    for i, item in enumerate(agents[:5]):
        y = 398 + i * 68
        col = bar_cols[i % len(bar_cols)]
        pct = int(round(100 * item["sessions"] / tot_s))
        draw.rectangle((_s(m), _s(y + 6), _s(m + 34), _s(y + 40)), fill=(*col, 255))
        _text(draw, m + 17, y + 23, f"{i + 1}", 19, ED_CREAM, style="mono", bold=True, anchor="mm")
        _text(draw, m + 46, y + 4, _fit(item["agent"], 25, 236, bold=True), 25, ED_INK, style="sans", bold=True)
        _text(draw, m + 46, y + 36, f"{item['sessions']:,}次 ({pct}%) · {_fmt(item['tools'], loc)}工具", 17, ED_MUTED, style="sans")

        bx1, bx2 = 430, 846
        bw = max(14, int((bx2 - bx1) * item["sessions"] / max_s))
        draw.rectangle((_s(bx1), _s(y + 16), _s(bx2), _s(y + 34)), fill=(224, 218, 208, 240))
        draw.rectangle((_s(bx1), _s(y + 16), _s(bx1 + bw), _s(y + 34)), fill=(*col, 255))
        _text(draw, W - m, y + 10, _fmt(item["tokens"], loc), 24, col, style="mono", bold=True, anchor="ra")
        if i < len(agents[:5]) - 1:
            draw.line((_s(m), _s(y + 62), _s(W - m), _s(y + 62)), fill=(*ED_RULE, 200), width=_s(1))

    # Bottom Split: Left Top 4 Models + Topic DNA | Right Top 6 Tools (y=750..1278)
    lw = 496
    rx = m + lw + 16
    rw = uw - lw - 16

    draw.rectangle((_s(m), _s(750), _s(m + lw), _s(1026)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    _text(draw, m + 20, 766, "高频模型底座", 24, ED_INK, style="sans", bold=True)
    for i, mod in enumerate(data["top_models"][:4]):
        r, c = divmod(i, 2)
        mx = m + 20 + c * 232
        my = 816 + r * 92
        bcol = ED_VERMILION if i == 0 else ED_INK
        bg_c = (248, 229, 222, 255) if i == 0 else (250, 247, 241, 255)
        draw.rectangle((_s(mx), _s(my), _s(mx + 220), _s(my + 76)), fill=bg_c, outline=(*bcol, 215), width=_s(1.5))
        _text(draw, mx + 12, my + 10, f"TOP 0{i + 1}", 14, bcol, style="mono", bold=True)
        _text(draw, mx + 12, my + 36, _fit(mod, 19, 196, style="mono", bold=True), 19, ED_INK if i != 0 else ED_VERMILION, style="mono", bold=True)

    draw.rectangle((_s(m), _s(1040), _s(m + lw), _s(1278)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    _text(draw, m + 20, 1054, "协作场景 DNA", 24, ED_INK, style="sans", bold=True)
    topics = data["topics"][:4]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    tp_cols = [ED_COBALT, ED_VERMILION, ED_FOREST, ED_OCHRE]
    for i, (t_lbl, t_cnt) in enumerate(topics):
        ty = 1102 + i * 42
        col = tp_cols[i % len(tp_cols)]
        pct = int(round(100 * t_cnt / tot_tp))
        _text(draw, m + 20, ty, _fit(t_lbl, 20, 110, bold=True), 20, ED_INK, style="sans", bold=True)
        bx1, bx2 = m + 132, m + lw - 96
        bw = max(10, int((bx2 - bx1) * t_cnt / max_tp))
        draw.rectangle((_s(bx1), _s(ty + 6), _s(bx2), _s(ty + 22)), fill=(224, 218, 208, 240))
        draw.rectangle((_s(bx1), _s(ty + 6), _s(bx1 + bw), _s(ty + 22)), fill=(*col, 255))
        _text(draw, m + lw - 20, ty + 2, f"{pct}%", 19, col, style="mono", bold=True, anchor="ra")

    # Right: Top 6 Tools Armory Card (y=750..1278)
    draw.rectangle((_s(rx), _s(750), _s(W - m), _s(1278)), fill=(248, 245, 238, 245), outline=(*ED_INK, 235), width=_s(1.6))
    _text(draw, rx + 22, 766, "高频工具前六", 24, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 22, 772, f"场均 {data['tools_per_session']:.1f} 次", 18, ED_FOREST, style="sans", bold=True, anchor="ra")
    draw.line((_s(rx + 22), _s(808), _s(W - m - 22), _s(808)), fill=(*ED_RULE, 220), width=_s(1.2))
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    tool_cols = [ED_VERMILION, ED_COBALT, ED_FOREST, ED_OCHRE, ED_INK, ED_COBALT]
    for i, (tname, tcnt) in enumerate(tools):
        ty = 824 + i * 74
        col = tool_cols[i % len(tool_cols)]
        _text(draw, rx + 22, ty, _fit(tname, 22, 270, style="mono", bold=True), 22, ED_INK, style="mono", bold=True)
        _text(draw, W - m - 22, ty + 2, f"{tcnt:,} 次", 20, col, style="mono", bold=True, anchor="ra")
        bw = max(12, int((rw - 44) * tcnt / max_t))
        draw.rectangle((_s(rx + 22), _s(ty + 36), _s(W - m - 22), _s(ty + 50)), fill=(224, 218, 208, 240))
        draw.rectangle((_s(rx + 22), _s(ty + 36), _s(rx + 22 + bw), _s(ty + 50)), fill=(*col, 255))

    _ed_footer(draw, "下一页 → 03 节奏效率")
    return canvas


def _ed_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 3, "节奏效率")
    m = 36
    uw = W - 2 * m
    loc = data["locale"]

    # Top Dark Astronomical Bauhaus Hero (y=80..308)
    _paste_cover_panel(canvas, "scene_editorial_rhythm.jpg", (m, 80, W - m, 308), radius=0, fallback_rgb=ED_OBSIDIAN, left_scrim_rgb=ED_OBSIDIAN, left_scrim_alpha=195, shadow=True, border_rgba=(*ED_INK, 255))
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle((_s(m), _s(80), _s(m + 8), _s(308)), fill=(*ED_COBALT, 255))

    _text(draw, m + 26, 98, "个人专注高峰时区", 19, ED_OCHRE, style="sans", bold=True)
    _text(draw, m + 24, 128, f"{data['peak_hour']:02d}:00", 96, ED_CREAM, style="display", bold=True)
    _text(draw, m + 26, 246, f"{data['peak_weekday_zh']}最忙 · 最忙日 {data['busiest_date'][5:] if len(data['busiest_date'])>=10 else (data['busiest_date'] or '—')}（{data['max_daily']}次）", 19, (234, 158, 132), style="sans", bold=True)

    cx_mid = m + 420
    draw.rectangle((_s(cx_mid - 14), _s(96), _s(cx_mid + 346), _s(292)), fill=(20, 20, 18, 220), outline=(92, 86, 76, 190), width=_s(1.2))
    _text(draw, cx_mid, 108, "昼夜精力分布", 20, ED_CREAM, style="sans", bold=True)
    circ_cols = [ED_OCHRE, ED_VERMILION, ED_COBALT]
    for i, (clbl, ccnt, cpct) in enumerate(data["circadian"]):
        cy = 148 + i * 46
        col = circ_cols[i]
        _text(draw, cx_mid, cy, clbl, 19, (214, 208, 198), style="sans", bold=True)
        _text(draw, cx_mid + 332, cy, f"{cpct}% ({ccnt:,})", 19, col, style="mono", bold=True, anchor="ra")
        bw = max(8, int(332 * cpct / 100)) if cpct > 0 else 4
        draw.rectangle((_s(cx_mid), _s(cy + 26), _s(cx_mid + 332), _s(cy + 35)), fill=(52, 50, 46, 255))
        draw.rectangle((_s(cx_mid), _s(cy + 26), _s(cx_mid + bw), _s(cy + 35)), fill=(*col, 255))

    # Chunky 24-Week Mobile Heatmap (y=322..606)
    draw.rectangle((_s(m), _s(322), _s(W - m), _s(606)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    _text(draw, m + 20, 336, "年度每日协作热力图", 24, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 20, 342, f"连击 {data['longest_streak'] or data['active_days']} 天 · 日均 {data['sessions_per_day']:.1f} 次", 19, ED_VERMILION, style="sans", bold=True, anchor="ra")
    ed_heat = [(224, 218, 208), (242, 188, 166), (232, 136, 102), (217, 74, 39), (146, 36, 18)]
    _draw_annual_heatmap(draw, m + 16, 376, uw - 32, 218, data["daily_counts"], data["year"], ed_heat, ED_MUTED, cell_radius=3.0)

    # Mid Split: 12-Month Trend | Mon-Sun Weekday Bars (y=620..920)
    lw = 612
    rx = m + lw + 16
    rw = uw - lw - 16
    draw.rectangle((_s(m), _s(620), _s(m + lw), _s(920)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, m + 20, 636, "月度走势", 24, ED_INK, style="sans", bold=True)
    _text(draw, m + lw - 20, 642, f"{peak_m}月最高 {mpeak}次", 19, ED_VERMILION, style="sans", bold=True, anchor="ra")
    mx1, mx2 = m + 18, m + lw - 18
    mtop, mbot = 708, 868
    mstep = (mx2 - mx1) / 12
    pts: list[tuple[float, float]] = []
    for i, v in enumerate(mvals):
        cx1 = mx1 + i * mstep + 5
        cx2 = mx1 + (i + 1) * mstep - 5
        bh = max(7, int((mbot - mtop) * (v / mpeak))) if v > 0 else 4
        is_pk = v == mpeak and v > 0
        col = ED_VERMILION if is_pk else (ED_INK if v > 0 else ED_RULE)
        draw.rectangle((_s(cx1), _s(mbot - bh), _s(cx2), _s(mbot)), fill=(*col, 240))
        pts.append(((cx1 + cx2) / 2, mbot - bh - 8))
        if is_pk:
            _text(draw, (cx1 + cx2) / 2, mbot - bh - 30, str(v), 17, ED_VERMILION, style="mono", bold=True, anchor="ma")
        if (i + 1) in (1, 3, 5, 7, 9, 11, 12) or is_pk:
            _text(draw, (cx1 + cx2) / 2, mbot + 12, f"{i + 1}月", 16, ED_INK if is_pk else ED_MUTED, style="sans", bold=True, anchor="ma")
    _draw_trend_overlay(draw, pts, ED_COBALT, ED_PAPER, ED_COBALT)

    draw.rectangle((_s(rx), _s(620), _s(W - m), _s(920)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    _text(draw, rx + 18, 636, "星期偏好", 24, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 18, 642, data["peak_weekday_zh"], 19, ED_COBALT, style="sans", bold=True, anchor="ra")
    _draw_weekday_bars(draw, rx + 14, 682, rw - 28, 222, data["weekdays"], peak_rgb=ED_COBALT, bar_rgb=ED_INK, empty_rgb=ED_RULE, label_rgb=ED_MUTED, radius=0)

    # Bottom Split: Left 24H Polar Rose Clock | Right Token Breakdown & Cache Savings (y=934..1278)
    blw = 434
    brx = m + blw + 16
    draw.rectangle((_s(m), _s(934), _s(m + blw), _s(1278)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    _text(draw, m + 20, 950, "24 小时玫瑰钟盘", 24, ED_INK, style="sans", bold=True)
    art.draw_ed_polar_clock_rose(canvas, m + blw / 2, 1132, 108, data["hourly"], data["peak_hour"])
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rectangle((_s(brx), _s(934), _s(W - m), _s(1278)), fill=(248, 245, 238, 245), outline=(*ED_INK, 235), width=_s(1.6))
    _text(draw, brx + 22, 950, "Token 构成与缓存", 24, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 22, 954, f"命中 {data['cache_pct']}%", 21, ED_VERMILION, style="sans", bold=True, anchor="ra")
    parts = [
        ("缓存命中", data["cached_tokens"], ED_VERMILION),
        ("原始输入", data["input_tokens"], ED_INK),
        ("模型输出", data["output_tokens"], ED_COBALT),
        ("深度推理", data["reasoning_tokens"], ED_FOREST),
    ]
    for i, (lbl, val, col) in enumerate(parts):
        ly = 1004 + i * 64
        pct = int(round(100 * val / data["tok_sum"]))
        draw.rectangle((_s(brx + 22), _s(ly + 6), _s(brx + 38), _s(ly + 22)), fill=(*col, 255))
        _text(draw, brx + 50, ly, f"{lbl} ({pct}%)", 21, ED_INK, style="sans", bold=True)
        _text(draw, W - m - 22, ly, _fmt(val, loc), 23, col, style="mono", bold=True, anchor="ra")
        bw = max(10, int((W - m - brx - 44) * max(0.03, val / data["tok_sum"])))
        draw.rectangle((_s(brx + 22), _s(ly + 34), _s(W - m - 22), _s(ly + 46)), fill=(224, 218, 208, 240))
        draw.rectangle((_s(brx + 22), _s(ly + 34), _s(brx + 22 + bw), _s(ly + 46)), fill=(*col, 255))

    _ed_footer(draw, "下一页 → 04 年度收官")
    return canvas


def _ed_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 4, "年度收官")
    m = 36
    uw = W - 2 * m
    loc = data["locale"]

    # Top Dark Finale Hero + SSS Rank Box (y=80..346)
    _paste_cover_panel(canvas, "scene_editorial_finale.jpg", (m, 80, W - m, 346), radius=0, fallback_rgb=ED_OBSIDIAN, left_scrim_rgb=ED_OBSIDIAN, left_scrim_alpha=195, shadow=True, border_rgba=(*ED_INK, 255))
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle((_s(m + 24), _s(102), _s(m + 216), _s(138)), fill=(*ED_VERMILION, 255))
    _text(draw, m + 120, 120, f"{data['year']} 年度人格封签", 17, ED_CREAM, style="sans", bold=True, anchor="mm")
    _text(draw, m + 24, 152, _fit(data["personality"], 54, 660, style="serif", bold=True), 54, ED_CREAM, style="serif", bold=True)
    _text(draw, m + 24, 228, _fit(data["analogy_line"], 21, 660, bold=True), 21, ED_OCHRE, style="sans", bold=True)
    _text(draw, m + 24, 272, f"{data['sessions']:,} 会话 · {data['active_days']} 活跃日 · {data['agent_count']} 平台", 20, (206, 200, 190), style="sans", bold=True)

    rx_box = W - m - 236
    draw.rectangle((_s(rx_box), _s(98), _s(W - m - 18), _s(328)), fill=(18, 18, 16, 238), outline=(*ED_OCHRE, 240), width=_s(2.2))
    _text(draw, rx_box + 109, 114, "综合战力评级", 16, ED_OCHRE, style="sans", bold=True, anchor="ma")
    _text(draw, rx_box + 109, 198, data["rank_code"], 82, ED_VERMILION, style="display", bold=True, anchor="mm")
    _text(draw, rx_box + 109, 260, data["rank_title"], 18, ED_CREAM, style="sans", bold=True, anchor="ma")
    _text(draw, rx_box + 109, 292, f"五维 {data['radar_avg']} 分", 17, (194, 188, 178), style="mono", bold=True, anchor="ma")

    # Mid Split: Left 5-Axis Radar | Right 2x3 6-Badge Wall (y=360..966)
    lw = 444
    rx = m + lw + 16
    rw = uw - lw - 16

    draw.rectangle((_s(m), _s(360), _s(m + lw), _s(966)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    _text(draw, m + 20, 378, "五维能力雷达", 25, ED_INK, style="sans", bold=True)
    _text(draw, m + lw - 20, 384, f"均分 {data['radar_avg']}", 19, ED_VERMILION, style="mono", bold=True, anchor="ra")
    _draw_radar_chart(canvas, m + lw / 2, 668, 112, data["radar_axes"], stroke_rgb=ED_VERMILION, fill_rgba=(*ED_VERMILION, 58), grid_rgb=ED_FAINT, label_rgb=ED_INK, score_rgb=ED_COBALT, dot_fill_rgb=ED_PAPER)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rectangle((_s(rx), _s(360), _s(W - m), _s(966)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1.2))
    _text(draw, rx + 20, 378, "年度六枚成就徽章", 25, ED_INK, style="sans", bold=True)
    badge_cols = [ED_VERMILION, ED_COBALT, ED_OCHRE, ED_FOREST, ED_VERMILION, ED_INK]
    bw = (rw - 52) / 2
    bh = 160
    for i, (kind, btitle, bsub) in enumerate(data["badges"]):
        r, c = divmod(i, 2)
        bx = rx + 20 + c * (bw + 12)
        by = 432 + r * (bh + 14)
        col = badge_cols[i % len(badge_cols)]
        draw.rectangle((_s(bx), _s(by), _s(bx + bw), _s(by + bh)), fill=(250, 247, 241, 255), outline=(*ED_RULE, 255), width=_s(1.2))
        draw.rectangle((_s(bx), _s(by), _s(bx + 5), _s(by + bh)), fill=(*col, 255))
        _draw_badge_icon(draw, kind, bx + 36, by + 44, 22, col, (240, 235, 226, 255), rounded=False)
        _text(draw, bx + 68, by + 26, _fit(btitle, 22, bw - 78, bold=True), 22, ED_INK, style="sans", bold=True)
        draw.line((_s(bx + 16), _s(by + 96), _s(bx + bw - 16), _s(by + 96)), fill=(*ED_RULE, 190), width=_s(1))
        _text(draw, bx + 16, by + 112, _fit(bsub, 18, bw - 32, bold=True), 18, col, style="sans", bold=True)

    # Bottom Archival Colophon + Serrated Vermilion Wax Rank Crest (y=980..1278)
    box_top, box_bot = 980, 1278
    draw.rectangle((_s(m), _s(box_top), _s(W - m), _s(box_bot)), fill=(248, 245, 238, 245), outline=(*ED_INK, 255), width=_s(2))
    _paste_asset(canvas, "gflow_ed_closing_art.jpg", W - m - 224, box_top + 36, 206, 206, multiply=True)
    art.draw_ed_wax_seal_crest(canvas, W - m - 314, box_top + 148, 76, data["rank_code"], data["year"])
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, m + 26, box_top + 22, "本地离线归档 · 0 字节云端上传", 19, ED_FOREST, style="sans", bold=True)
    _text(draw, m + 26, box_top + 56, _fmt(data["tokens"], loc), 72, ED_INK, style="display", bold=True)
    _text(draw, m + 26, box_top + 152, "■ 原始日志只读访问   ■ 自动跳过密钥凭证", 19, ED_INK, style="sans", bold=True)
    _text(draw, m + 26, box_top + 190, "■ 默认完全离线运行   ■ 仅保留本机聚合数据", 19, ED_MUTED, style="sans", bold=True)
    _text(draw, m + 26, box_bot - 38, f"档案编号 {data['year']}-{data['sessions']:05d}-{data['agent_count']:02d}平台 · 永久留存于本机", 17, ED_MUTED, style="sans", bold=True)

    _ed_footer(draw, "完 · 四联典藏全套")
    return canvas


# ======================================================================
# STYLE 2: Receipt — 复古热敏分段票据（移动端宽幅大字版）
# ======================================================================
RC_DESK = (224, 219, 209)
RC_PAPER = (252, 250, 245)
RC_INK = (25, 25, 23)
RC_MUTED = (92, 88, 80)
RC_FAINT = (140, 134, 124)
RC_RED = (186, 50, 42)
RC_BLUE = (34, 76, 134)
RC_GREEN = (32, 108, 74)


def _rc_slip(page: int) -> tuple[Image.Image, float, float]:
    canvas = _load_bg("gflow_rc_desk_bg.jpg", RC_DESK, veil_rgba=(240, 235, 226, 22))
    rx1, rx2 = 34, W - 34
    ry1, ry2 = 24, H - 24
    tooth_w, tooth_h = 18, 9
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

    sh_soft = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(sh_soft, "RGBA").polygon([(px + _s(8), py + _s(12)) for px, py in poly], fill=(28, 22, 16, 56))
    canvas.alpha_composite(sh_soft.filter(ImageFilter.GaussianBlur(_s(16))))

    paper_mask = Image.new("L", (SW, SH), 0)
    ImageDraw.Draw(paper_mask).polygon(poly, fill=255)
    paper_base = Image.new("RGB", (SW, SH), RC_PAPER)
    paper_tex = ASSET_DIR / "gflow_ed_paper_bg.jpg"
    if paper_tex.exists():
        try:
            tex = ImageOps.fit(Image.open(paper_tex).convert("RGB"), (SW, SH), method=Image.Resampling.LANCZOS)
            paper_base = Image.blend(paper_base, tex, 0.25)
        except OSError:
            pass
    paper_rgba = paper_base.convert("RGBA")
    paper_rgba.putalpha(paper_mask)
    canvas.alpha_composite(paper_rgba)
    return canvas, rx1 + 34, rx2 - 34


def _rc_dashed(draw: ImageDraw.ImageDraw, y_pos: float, char: str = "-") -> None:
    _text(draw, W / 2, y_pos, ((char + " ") * 40).strip(), 14, RC_FAINT, style="mono", anchor="ma")


def _rc_footer(draw: ImageDraw.ImageDraw, pad_l: float, pad_r: float, page: int, label: str) -> None:
    _rc_dashed(draw, 1262, "-")
    _text(draw, pad_l, 1284, f"第 {page:02d}/04 联 · {label}", 17, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 1284, "纯本地解析 · 零上传", 17, RC_INK, style="sans", bold=True, anchor="ra")


def _rc_stamp_circle(canvas: Image.Image, x: float, y: float, top_t: str, mid_t: str, bot_t: str, color: tuple[int, int, int]) -> None:
    st = Image.new("RGBA", (_s(132), _s(132)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st, "RGBA")
    sd.ellipse((_s(6), _s(6), _s(126), _s(126)), outline=(*color, 195), width=_s(3))
    sd.ellipse((_s(13), _s(13), _s(119), _s(119)), outline=(*color, 130), width=_s(1))
    _text(sd, 66, 38, top_t, 15, (*color, 210), style="sans", bold=True, anchor="mm")
    _text(sd, 66, 66, mid_t, 24, (*color, 215), style="mono", bold=True, anchor="mm")
    _text(sd, 66, 95, bot_t, 14, (*color, 190), style="sans", bold=True, anchor="mm")
    canvas.alpha_composite(st.rotate(-12, resample=Image.Resampling.BICUBIC, expand=True), (_s(x), _s(y)))


def _rc_stamp_rect(canvas: Image.Image, x: float, y: float, title: str, sub: str, color: tuple[int, int, int], angle: float = 7) -> None:
    st = Image.new("RGBA", (_s(246), _s(90)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st, "RGBA")
    sd.rounded_rectangle((_s(5), _s(5), _s(241), _s(85)), radius=_s(8), outline=(*color, 200), width=_s(3.5))
    sd.rounded_rectangle((_s(11), _s(11), _s(235), _s(79)), radius=_s(4), outline=(*color, 130), width=_s(1))
    _text(sd, 123, 33, title, 22, (*color, 215), style="sans", bold=True, anchor="mm")
    _text(sd, 123, 64, sub, 15, (*color, 195), style="sans", bold=True, anchor="mm")
    canvas.alpha_composite(st.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True), (_s(x), _s(y)))


def _rc_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(1)
    uw = pad_r - pad_l
    mid = W / 2
    loc = data["locale"]

    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 48, uw, 44)
    _paste_cropped_woodcut(canvas, "gflow_rc_typewriter_cut.jpg", pad_l + 60, 108, 92, 92)
    _paste_cropped_woodcut(canvas, "motif_receipt_emblem.jpg", mid, 102, 86, 80)
    _rc_stamp_circle(canvas, pad_r - 134, 96, "战力评级", data["rank_code"], "本地核验", RC_RED)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, mid, 192, "··· 智能体年度总单 ···", 32, RC_INK, style="serif", bold=True, anchor="ma")
    _text(draw, mid, 236, f"{data['year']} 年度协作凭证 · 第 01/04 联", 18, RC_MUTED, style="sans", bold=True, anchor="ma")

    # Inverted High-Contrast Thermal Total Banner (y=270..452)
    draw.rectangle((_s(pad_l), _s(270), _s(pad_r), _s(452)), fill=(*RC_INK, 255))
    _text(draw, mid, 286, "全年累计处理 Token 总量", 18, (200, 194, 184), style="sans", bold=True, anchor="ma")
    rc_tok = _fmt(data["tokens"], loc)
    _text(draw, mid, 316, rc_tok, 96 if len(rc_tok) >= 6 else 110, RC_PAPER, style="mono", bold=True, anchor="ma")
    _text(draw, mid, 422, f"精确 {data['tokens']:,} Token · 缓存节流 {data['cache_pct']}%", 18, (246, 158, 144), style="sans", bold=True, anchor="ma")

    draw.rectangle((_s(pad_l), _s(462), _s(pad_r), _s(512)), fill=(242, 237, 228, 255), outline=(210, 204, 192, 255), width=_s(1.2))
    _text(draw, mid, 487, _fit(data["analogy_line"], 21, uw - 24, bold=True), 21, RC_INK, style="sans", bold=True, anchor="mm")

    art.draw_rc_guilloche_band(canvas, pad_l, 522, uw, 28, ink_rgb=RC_INK, accent_rgb=RC_RED)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # 2x3 Dense Large-Font Ledger Grid (y=566..1040)
    items = [
        ("01 总会话数", f"{data['sessions']:,} 次", f"日均 {data['sessions_per_day']:.1f} 次 · {data['agent_count']} 平台", RC_INK),
        ("02 消息轮次", f"{data['messages']:,} 条", f"场均 {data['messages_per_session']:.1f} 条往返", RC_INK),
        ("03 工具调用", f"{data['tool_calls']:,} 次", f"场均 {data['tools_per_session']:.1f} 次执行", RC_BLUE),
        ("04 活跃天数", f"{data['active_days']:,} 天", f"最长连击 {data['longest_streak'] or data['active_days']} 天", RC_GREEN),
        ("05 单日峰值", f"{data['max_daily']:,} 次", f"最忙日 {data['busiest_date'] or '—'}", RC_RED),
        ("06 主力搭档", _fit(data["top_agent"], 30, 380, bold=True), f"占比 {data['top_agent_pct']}% · 高峰 {data['peak_hour']:02d}:00", RC_RED),
    ]
    cw = (uw - 28) / 2
    for idx, (lbl, val, note, col) in enumerate(items):
        r, c = divmod(idx, 2)
        gx = pad_l + c * (cw + 28)
        gy = 568 + r * 156
        if c == 1:
            draw.line((_s(pad_l + cw + 14), _s(gy + 4), _s(pad_l + cw + 14), _s(gy + 132)), fill=(220, 214, 204, 255), width=_s(1.2))
        _text(draw, gx, gy, lbl, 20, RC_MUTED, style="sans", bold=True)
        _text(draw, gx, gy + 34, val, 46 if idx != 5 else 38, col, style="mono" if idx != 5 else "sans", bold=True)
        _text(draw, gx, gy + 100, _fit(note, 18, cw), 18, RC_FAINT, style="sans", bold=True)
        if r < 2:
            draw.line((_s(gx), _s(gy + 140), _s(gx + cw), _s(gy + 140)), fill=(226, 220, 210, 255), width=_s(1.2))

    _rc_dashed(draw, 1044, "=")

    # Annual Persona Tag Strip (y=1070..1208)
    _text(draw, pad_l, 1070, f"年度标签 · {data['personality']}", 21, RC_INK, style="sans", bold=True)
    rc_tag_pal = [
        ((247, 232, 230, 255), RC_RED, (*RC_RED, 185)),
        ((232, 239, 248, 255), RC_BLUE, (*RC_BLUE, 185)),
        ((230, 243, 236, 255), RC_GREEN, (*RC_GREEN, 185)),
        ((240, 236, 228, 255), RC_INK, (*RC_INK, 165)),
    ]
    _draw_tag_pills(draw, pad_l, 1110, uw, data["tags"], rc_tag_pal, font_size=19, pill_h=44, radius=4, gap_x=10, gap_y=12, max_rows=2)

    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 1218, uw, 36)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _rc_footer(draw, pad_l, pad_r, 1, "开票总览")
    return canvas


def _rc_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(2)
    uw = pad_r - pad_l
    loc = data["locale"]
    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 48, uw, 36)
    _paste_cropped_woodcut(canvas, "gflow_rc_toolkit_stamp.jpg", pad_r - 58, 96, 98, 98)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l, 98, "分平台账单 · 第 02/04 联", 18, RC_RED, style="sans", bold=True)
    _text(draw, pad_l, 130, "平台与兵器明细清单", 36, RC_INK, style="sans", bold=True)
    _text(draw, pad_l, 180, f"共 {data['agent_count']} 平台 · 主力 {data['top_agent']} ({data['top_agent_pct']}%)", 19, RC_MUTED, style="sans", bold=True)
    _rc_dashed(draw, 214, "=")

    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    y = 244
    for i, item in enumerate(agents[:5]):
        pct = int(round(100 * item["sessions"] / tot_s))
        _text(draw, pad_l, y, f"0{i + 1}  {_fit(item['agent'], 25, 290, bold=True)}", 25, RC_INK, style="sans", bold=True)
        _text(draw, pad_r - 172, y + 4, f"{item['sessions']:,}次 ({pct}%)", 20, RC_MUTED, style="mono", bold=True, anchor="ra")
        _text(draw, pad_r, y + 1, _fmt(item["tokens"], loc), 24, RC_RED if i == 0 else RC_INK, style="mono", bold=True, anchor="ra")
        bx1, bx2 = pad_l + 44, pad_r - 170
        bw = max(12, int((bx2 - bx1) * item["sessions"] / max_s))
        draw.rectangle((_s(bx1), _s(y + 42), _s(bx2), _s(y + 54)), fill=(232, 227, 218, 255))
        draw.rectangle((_s(bx1), _s(y + 42), _s(bx1 + bw), _s(y + 54)), fill=(*(RC_RED if i == 0 else RC_INK), 230))
        _text(draw, pad_r, y + 36, f"{_fmt(item['tools'], loc)} 工具", 17, RC_BLUE, style="sans", bold=True, anchor="ra")
        y += 84

    _rc_dashed(draw, 672, "=")

    # Bottom Split: Left Models + Topic DNA | Right Top 6 Tools (y=702..1244)
    mid_x = W / 2 + 10
    lw = mid_x - 26 - pad_l
    _text(draw, pad_l, 700, "常用模型前四", 24, RC_INK, style="sans", bold=True)
    for i, mod in enumerate(data["top_models"][:4]):
        my = 744 + i * 48
        _text(draw, pad_l, my, f"0{i + 1}", 19, RC_RED if i == 0 else RC_FAINT, style="mono", bold=True)
        _text(draw, pad_l + 42, my, _fit(mod, 20, lw - 46, style="mono", bold=True), 20, RC_INK, style="mono", bold=True)

    _text(draw, pad_l, 956, "任务场景 DNA", 24, RC_INK, style="sans", bold=True)
    topics = data["topics"][:4]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    for i, (tlbl, tcnt) in enumerate(topics):
        ty = 1002 + i * 54
        pct = int(round(100 * tcnt / tot_tp))
        _text(draw, pad_l, ty, _fit(tlbl, 20, 108, bold=True), 20, RC_INK, style="sans", bold=True)
        bx1, bx2 = pad_l + 114, pad_l + lw - 68
        bw = max(8, int((bx2 - bx1) * tcnt / max_tp))
        draw.rectangle((_s(bx1), _s(ty + 6), _s(bx2), _s(ty + 22)), fill=(232, 227, 218, 255))
        draw.rectangle((_s(bx1), _s(ty + 6), _s(bx1 + bw), _s(ty + 22)), fill=(*(RC_BLUE if i == 0 else RC_INK), 225))
        _text(draw, pad_l + lw, ty + 2, f"{pct}%", 19, RC_BLUE if i == 0 else RC_MUTED, style="mono", bold=True, anchor="ra")

    draw.line((_s(mid_x - 14), _s(704), _s(mid_x - 14), _s(1230)), fill=(218, 212, 202, 255), width=_s(1.4))
    rw = pad_r - mid_x
    _text(draw, mid_x, 700, "高频工具前六", 24, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 706, f"{_fmt(data['tool_calls'], loc)}次", 19, RC_BLUE, style="mono", bold=True, anchor="ra")
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    for i, (tname, tcnt) in enumerate(tools):
        ty = 750 + i * 78
        _text(draw, mid_x, ty, _fit(tname, 21, rw - 134, style="mono", bold=True), 21, RC_INK, style="mono", bold=True)
        _text(draw, pad_r, ty + 2, f"{tcnt:,}次", 19, RC_RED if i == 0 else RC_BLUE, style="mono", bold=True, anchor="ra")
        bw = max(10, int(rw * tcnt / max_t))
        draw.rectangle((_s(mid_x), _s(ty + 36), _s(pad_r), _s(ty + 50)), fill=(232, 227, 218, 255))
        draw.rectangle((_s(mid_x), _s(ty + 36), _s(mid_x + bw), _s(ty + 50)), fill=(*(RC_RED if i == 0 else RC_BLUE), 230))

    _rc_footer(draw, pad_l, pad_r, 2, "平台明细账")
    return canvas


def _rc_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(3)
    uw = pad_r - pad_l
    loc = data["locale"]
    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 48, uw, 34)
    _paste_cropped_woodcut(canvas, "motif_receipt_clock.jpg", pad_r - 54, 92, 96, 96)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l, 94, "时段与缓存账单 · 第 03/04 联", 18, RC_BLUE, style="sans", bold=True)
    _text(draw, pad_l, 126, f"高峰 {data['peak_hour']:02d}:00 · {data['peak_weekday_zh']}最忙", 34, RC_INK, style="sans", bold=True)
    circ_s = " | ".join(f"{lbl}{pct}%" for lbl, _, pct in data["circadian"])
    _text(draw, pad_l, 174, f"最忙日 {data['busiest_date'][5:] if len(data['busiest_date'])>=10 else (data['busiest_date'] or '—')}({data['max_daily']}次) · {circ_s}", 18, RC_MUTED, style="sans", bold=True)
    _rc_dashed(draw, 208, "=")

    # Chunky Thermal Heatmap (y=232..498)
    _text(draw, pad_l, 232, "每日热敏打卡矩阵", 23, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 236, f"活跃 {data['active_days']} 天 · 连击 {data['longest_streak'] or data['active_days']} 天", 19, RC_RED, style="sans", bold=True, anchor="ra")
    rc_heat = [(234, 229, 220), (192, 186, 176), (122, 118, 112), (48, 46, 44), RC_RED]
    _draw_annual_heatmap(draw, pad_l, 270, uw, 218, data["daily_counts"], data["year"], rc_heat, RC_MUTED, cell_radius=1.5)

    _rc_dashed(draw, 500, "-")

    # Mid Split: 12-Month Bar | Mon-Sun Weekday Bar (y=524..814)
    lw = 576
    rx = pad_l + lw + 22
    rw = uw - lw - 22
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, pad_l, 524, "月度走势", 23, RC_INK, style="sans", bold=True)
    _text(draw, pad_l + lw, 528, f"{peak_m}月峰值 {mpeak}次", 19, RC_RED, style="sans", bold=True, anchor="ra")
    gx1, gx2 = pad_l, pad_l + lw
    gtop, gbot = 594, 760
    gstep = (gx2 - gx1) / 12
    pts: list[tuple[float, float]] = []
    for i, mv in enumerate(mvals):
        bx1 = gx1 + i * gstep + 4
        bx2 = gx1 + (i + 1) * gstep - 4
        bh = max(6, int((gbot - gtop) * (mv / mpeak))) if mv > 0 else 4
        is_pk = mv == mpeak and mv > 0
        draw.rectangle((_s(bx1), _s(gbot - bh), _s(bx2), _s(gbot)), fill=(*(RC_RED if is_pk else RC_INK), 230))
        pts.append(((bx1 + bx2) / 2, gbot - bh - 7))
        if is_pk:
            _text(draw, (bx1 + bx2) / 2, gbot - bh - 28, str(mv), 17, RC_RED, style="mono", bold=True, anchor="ma")
        if (i + 1) in (1, 3, 5, 7, 9, 11, 12) or is_pk:
            _text(draw, (bx1 + bx2) / 2, gbot + 12, f"{i + 1}月", 16, RC_INK if is_pk else RC_MUTED, style="sans", bold=True, anchor="ma")
    _draw_trend_overlay(draw, pts, RC_BLUE, RC_PAPER, RC_BLUE)

    draw.line((_s(rx - 12), _s(528), _s(rx - 12), _s(796)), fill=(220, 214, 204, 255), width=_s(1.2))
    _text(draw, rx, 524, "星期偏好", 23, RC_INK, style="sans", bold=True)
    _draw_weekday_bars(draw, rx, 574, rw, 224, data["weekdays"], peak_rgb=RC_BLUE, bar_rgb=RC_INK, empty_rgb=(232, 227, 218), label_rgb=RC_MUTED, radius=0)

    _rc_dashed(draw, 818, "=")

    # Bottom Split: Left Copperplate 24H Astrolabe Dial | Right Cache Discount Ledger (y=846..1246)
    blw = 340
    brx = pad_l + blw + 22
    _text(draw, pad_l, 848, "24H 铜版星盘", 23, RC_INK, style="sans", bold=True)
    art.draw_rc_astrolabe_dial(canvas, pad_l + blw / 2, 1054, 106, data["hourly"], data["peak_hour"])
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.line((_s(brx - 12), _s(852), _s(brx - 12), _s(1240)), fill=(220, 214, 204, 255), width=_s(1.2))
    _text(draw, brx, 848, "Token 与缓存减免", 23, RC_INK, style="sans", bold=True)
    rows = [
        ("原始输入", _fmt(data["input_tokens"], loc), RC_INK),
        ("模型输出", _fmt(data["output_tokens"], loc), RC_INK),
        (f"缓存省({data['cache_pct']}%)", f"-{_fmt(data['cached_tokens'], loc)}", RC_RED),
        ("深度推理", _fmt(data["reasoning_tokens"], loc), RC_BLUE),
    ]
    y = 898
    for lbl, val, col in rows:
        _text(draw, brx, y, lbl, 21, RC_MUTED, style="sans", bold=True)
        _text(draw, pad_r, y, val, 23, col, style="mono", bold=True, anchor="ra")
        y += 54

    draw.line((_s(brx), _s(1124), _s(pad_r), _s(1124)), fill=(*RC_INK, 220), width=_s(2))
    _text(draw, brx, 1146, "净计总 Token", 24, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 1138, _fmt(data["tokens"], loc), 42, RC_INK, style="mono", bold=True, anchor="ra")
    _text(draw, brx, 1204, _fit(data["analogy_line"], 17, pad_r - brx, bold=True), 17, RC_BLUE, style="sans", bold=True)

    _rc_footer(draw, pad_l, pad_r, 3, "时段与缓存账单")
    return canvas


def _rc_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(4)
    uw = pad_r - pad_l
    loc = data["locale"]

    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 48, uw, 34)
    if not _paste_cropped_woodcut(canvas, "gflow_rc_laurel_badge.jpg", pad_l + 60, 94, 108, 108):
        _paste_cropped_woodcut(canvas, "motif_receipt_seal.jpg", pad_l + 60, 94, 108, 108)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l + 130, 96, f"{data['year']} 年度核验封单", 18, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_l + 130, 128, _fit(data["personality"], 40, 560, bold=True), 40, RC_INK, style="serif", bold=True)
    _text(draw, pad_l + 130, 184, f"{data['sessions']:,} 会话 · {data['active_days']} 活跃日 · {data['agent_count']} 平台", 18, RC_MUTED, style="sans", bold=True)

    draw.rectangle((_s(pad_r - 178), _s(94), _s(pad_r), _s(210)), fill=(*RC_INK, 255))
    _text(draw, pad_r - 89, 106, "战力评级", 15, (206, 200, 190), style="sans", bold=True, anchor="ma")
    _text(draw, pad_r - 89, 158, data["rank_code"], 52, (246, 136, 120), style="mono", bold=True, anchor="mm")
    _text(draw, pad_r - 89, 190, f"均分 {data['radar_avg']}", 15, RC_PAPER, style="mono", bold=True, anchor="ma")

    _rc_dashed(draw, 224, "=")

    # Mid Split: Left Radar | Right 6 Achievement Badges (y=250..774)
    lw = 428
    rx = pad_l + lw + 20
    rw = uw - lw - 20
    _text(draw, pad_l, 252, "五维战力雷达", 23, RC_INK, style="sans", bold=True)
    _draw_radar_chart(canvas, pad_l + lw / 2, 514, 106, data["radar_axes"], stroke_rgb=RC_RED, fill_rgba=(*RC_RED, 54), grid_rgb=RC_FAINT, label_rgb=RC_INK, score_rgb=RC_BLUE, dot_fill_rgb=RC_PAPER)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.line((_s(rx - 10), _s(254), _s(rx - 10), _s(758)), fill=(220, 214, 204, 255), width=_s(1.2))
    _text(draw, rx, 252, "六枚成就核验", 23, RC_INK, style="sans", bold=True)
    for i, (kind, btitle, bsub) in enumerate(data["badges"]):
        by = 296 + i * 78
        col = RC_RED if i in (0, 2) else (RC_BLUE if i in (1, 4) else RC_GREEN)
        _draw_badge_icon(draw, kind, rx + 24, by + 28, 20, col, (240, 235, 226, 255), rounded=False)
        _text(draw, rx + 58, by + 4, _fit(btitle, 22, rw - 66, bold=True), 22, RC_INK, style="sans", bold=True)
        _text(draw, rx + 58, by + 36, _fit(bsub, 18, rw - 66, bold=True), 18, col, style="sans", bold=True)
        if i < 5:
            draw.line((_s(rx), _s(by + 68), _s(pad_r), _s(by + 68)), fill=(232, 226, 216, 255), width=_s(1))

    _rc_dashed(draw, 774, "-")

    # Summary Totals + Red Stamp + Postmark (y=802..1054)
    _text(draw, pad_l, 808, "年度总计 Token", 24, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 796, _fmt(data["tokens"], loc), 54, RC_INK, style="mono", bold=True, anchor="ra")
    _text(draw, pad_l, 872, "云端上传字节", 20, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 872, "0 字节（严格只读离线）", 21, RC_RED, style="sans", bold=True, anchor="ra")

    _rc_stamp_rect(canvas, pad_l + 30, 922, "纯本地解析", "0 字节云端上传", RC_RED, angle=6)
    art.draw_rc_postmark_stamp(canvas, pad_r - 278, 916, data["year"], data["agent_count"], RC_BLUE)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Perforated Commemorative Data-Matrix Stub + Mini Barcode (y=1058..1250)
    art.draw_rc_archival_qr_stub(draw, pad_l, 1058, uw, 114, data["tokens"] + data["sessions"], f"ARC-{data['year']}-{data['sessions']:05d}-{data['agent_count']:02d}P", data["rank_code"])
    bx1, bx2 = pad_l + 40, pad_r - 40
    by1, by2 = 1188, 1244
    rnd = random.Random(data["tokens"] + data["sessions"] + 2026)
    cx = bx1
    while cx < bx2 - 6:
        bw = rnd.choice([2, 3, 4, 6, 7])
        gap = rnd.choice([2, 3, 5, 6])
        if cx + bw <= bx2:
            draw.rectangle((_s(cx), _s(by1), _s(cx + bw), _s(by2)), fill=(*RC_INK, 235))
        cx += bw + gap

    _rc_footer(draw, pad_l, pad_r, 4, "核验封单")
    return canvas


# ======================================================================
# STYLE 3: BentoLight — 极简瓷光工作台（移动端大字高密版）
# ======================================================================
BT_BG = (240, 243, 248)
BT_CARD = (255, 255, 255, 250)
BT_CARD_SOLID = (255, 255, 255, 255)
BT_BORDER = (220, 228, 240, 245)
BT_DARK_FALLBACK = (15, 23, 42)
BT_WHITE = (255, 255, 255)
BT_INK = (17, 24, 39)
BT_MUTED = (82, 98, 120)
BT_FAINT = (132, 146, 166)
BT_BLUE = (37, 99, 235)
BT_INDIGO = (79, 70, 229)
BT_CYAN = (14, 165, 233)
BT_EMERALD = (5, 150, 105)
BT_CORAL = (234, 88, 12)
BT_AMBER = (217, 119, 6)
BT_SLATE = (100, 116, 139)


def _bt_base(data: Mapping[str, Any], page: int, label: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    canvas = _load_bg("gflow_bt_studio_bg.jpg", BT_BG, veil_rgba=(240, 244, 250, 140))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 32
    _text(draw, m, 24, "智能体年鉴", 27, BT_INK, style="sans", bold=True)
    _text(draw, m + 162, 30, f"{data['year']} · {label}", 19, BT_MUTED, style="sans", bold=True)

    draw.rounded_rectangle((_s(W - m - 156), _s(22), _s(W - m), _s(60)), radius=_s(19), fill=BT_CARD_SOLID, outline=BT_BORDER, width=_s(1.2))
    for i in range(4):
        dx = W - m - 134 + i * 16
        active = (i + 1) == page
        draw.ellipse((_s(dx), _s(37), _s(dx + 8), _s(45)), fill=(*(BT_BLUE if active else (203, 213, 225)), 255))
    _text(draw, W - m - 16, 41, f"{page:02d}/04", 17, BT_INK, style="mono", bold=True, anchor="rm")
    return canvas, draw


def _bt_footer(draw: ImageDraw.ImageDraw, page: int, hint: str) -> None:
    m = 32
    _text(draw, m, 1304, "仅含本地聚合统计 · 0 字节云端上传", 17, BT_MUTED, style="sans", bold=True)
    _text(draw, W - m, 1304, hint, 17, BT_BLUE if page < 4 else BT_EMERALD, style="sans", bold=True, anchor="ra")


def _bt_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 1, "封面总览")
    m = 32
    gap = 14
    uw = W - 2 * m
    loc = data["locale"]

    # Dark Keynote Aurora Hero Card (y=72..468)
    _paste_cover_panel(canvas, "scene_bento_aurora_mesh.jpg", (m, 72, W - m, 468), radius=28, fallback_rgb=BT_DARK_FALLBACK, left_scrim_rgb=(10, 15, 34), left_scrim_alpha=145, shadow=True, border_rgba=(148, 163, 184, 75))
    _alpha_overlay(
        canvas,
        lambda od: (
            od.rounded_rectangle((_s(m + 26), _s(98), _s(m + 226), _s(138)), radius=_s(20), fill=(255, 255, 255, 38), outline=(255, 255, 255, 80), width=_s(1)),
            od.rounded_rectangle((_s(m + 240), _s(98), _s(m + 422), _s(138)), radius=_s(20), fill=(16, 185, 129, 65), outline=(52, 211, 153, 135), width=_s(1)),
            od.rounded_rectangle((_s(m + 436), _s(98), _s(m + 610), _s(138)), radius=_s(20), fill=(99, 102, 241, 75), outline=(165, 180, 252, 135), width=_s(1)),
            od.rounded_rectangle((_s(m + 26), _s(384), _s(W - m - 26), _s(446)), radius=_s(18), fill=(15, 23, 42, 155), outline=(255, 255, 255, 55), width=_s(1)),
        ),
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 126, 118, f"{data['agent_count']} 个活跃智能体", 18, BT_WHITE, style="sans", bold=True, anchor="mm")
    _text(draw, m + 331, 118, f"缓存命中 {data['cache_pct']}%", 18, (167, 243, 208), style="sans", bold=True, anchor="mm")
    _text(draw, m + 523, 118, f"{data['rank_code']} · {data['radar_avg']}分", 18, (199, 210, 254), style="sans", bold=True, anchor="mm")

    _text(draw, m + 28, 158, "全年累计处理 Token", 23, (203, 213, 225), style="sans", bold=True)
    bt_tok = _fmt(data["tokens"], loc)
    _text(draw, m + 26, 194, bt_tok, 118 if len(bt_tok) >= 6 else 134, BT_WHITE, style="display", bold=True)
    _text(draw, m + 28, 340, f"精确 {data['tokens']:,} Token", 20, (125, 211, 252), style="sans", bold=True)

    _text(draw, m + 46, 415, _fit(data["analogy_line"], 22, uw - 290, bold=True), 22, BT_WHITE, style="sans", bold=True, anchor="lm")
    _text(draw, W - m - 46, 415, f"主力：{data['top_agent']}", 19, (167, 243, 208), style="sans", bold=True, anchor="rm")

    # 2x3 Giant Mobile Porcelain KPI Grid (y=482..1052)
    tw = (uw - gap) / 2
    th = 180
    tiles = [
        ("会话总数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次对话", BT_BLUE, (239, 246, 255, 255), "crown", min(1.0, data["sessions"] / max(1, data["monthly_total"]))),
        ("消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条往返", BT_EMERALD, (236, 253, 245, 255), "bolt", min(1.0, data["messages_per_session"] / 45.0)),
        ("工具调用", f"{data['tool_calls']:,}", f"场均 {data['tools_per_session']:.1f} 次执行", BT_CORAL, (255, 247, 237, 255), "gear", min(1.0, data["tools_per_session"] / 70.0)),
        ("最长连击", f"{data['longest_streak'] or data['active_days']} 天", f"累计活跃 {data['active_days']} 天", BT_INDIGO, (238, 242, 255, 255), "flame", min(1.0, (data["longest_streak"] or 1) / max(1, data["active_days"]))),
        ("单日峰值", f"{data['max_daily']:,} 次", f"最忙日 {data['busiest_date'] or '—'}", BT_AMBER, (254, 243, 199, 255), "clock", min(1.0, data["max_daily"] / 120.0)),
        ("高峰时区", f"{data['peak_hour']:02d}:00", f"{data['peak_weekday_zh']}最常协作", BT_CYAN, (224, 242, 254, 255), "shield", 0.88 if data["sessions"] > 0 else 0.1),
    ]
    for i, (cn, val, desc, col, pill_bg, icon_k, ratio) in enumerate(tiles):
        r, c = divmod(i, 2)
        x1 = m + c * (tw + gap)
        y1 = 482 + r * (th + gap)
        base._rounded_card_with_shadow(canvas, (x1, y1, x1 + tw, y1 + th), 24, BT_CARD, BT_BORDER, shadow_alpha=12, shadow_offset=5, shadow_blur=14)
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.rounded_rectangle((_s(x1 + 22), _s(y1 + 18), _s(x1 + 144), _s(y1 + 54)), radius=_s(18), fill=pill_bg)
        _text(draw, x1 + 83, y1 + 36, cn, 19, col, style="sans", bold=True, anchor="mm")
        _draw_badge_icon(draw, icon_k, x1 + tw - 42, y1 + 38, 22, col, pill_bg, rounded=True)
        _text(draw, x1 + 22, y1 + 64, val, 58 if len(val) >= 7 else 66, BT_INK, style="display", bold=True)
        draw.rounded_rectangle((_s(x1 + 22), _s(y1 + 142), _s(x1 + tw - 22), _s(y1 + 150)), radius=_s(4), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(x1 + 22), _s(y1 + 142), _s(x1 + 22 + (tw - 44) * max(0.08, min(1.0, ratio))), _s(y1 + 150)), radius=_s(4), fill=(*col, 230))
        _text(draw, x1 + tw - 22, y1 + 110, _fit(desc, 17, 230), 17, BT_MUTED, style="sans", bold=True, anchor="ra")

    # Bottom Tag Card + Apple Watch Triple Activity Rings (y=1066..1286)
    base._rounded_card_with_shadow(canvas, (m, 1066, W - m, 1286), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    s_rat = (data["longest_streak"] or data["active_days"]) / max(1, data["active_days"])
    b_rat = min(1.0, data["agent_count"] / 7.0)
    art.draw_bt_activity_rings(canvas, W - m - 104, 1176, 74, data["cache_pct"], s_rat, b_rat)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 26, 1084, f"年度标签 · {data['personality']}", 22, BT_INK, style="sans", bold=True)
    bt_tag_pal = [
        ((239, 246, 255, 255), BT_BLUE, None),
        ((236, 253, 245, 255), BT_EMERALD, None),
        ((238, 242, 255, 255), BT_INDIGO, None),
        ((255, 247, 237, 255), BT_CORAL, None),
        ((224, 242, 254, 255), BT_CYAN, None),
        ((241, 245, 249, 255), BT_INK, None),
    ]
    _draw_tag_pills(draw, m + 26, 1126, uw - 224, data["tags"], bt_tag_pal, font_size=19, pill_h=46, radius=23, gap_x=10, gap_y=12, max_rows=2)

    _bt_footer(draw, 1, "右滑查看 02 阵营兵器 →")
    return canvas


def _bt_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 2, "阵营兵器")
    m = 32
    gap = 14
    uw = W - 2 * m
    loc = data["locale"]

    # Top Multi-Agent Bubble Cluster + Top 5 Leaderboard Card (y=72..576)
    base._rounded_card_with_shadow(canvas, (m, 72, W - m, 576), 28, BT_CARD_SOLID, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 26, 94, "智能体阵营占比", 28, BT_INK, style="sans", bold=True)
    _text(draw, W - m - 26, 102, f"{data['agent_count']} 平台 · 主力 {data['top_agent']} ({data['top_agent_pct']}%)", 19, BT_BLUE, style="sans", bold=True, anchor="ra")

    agents = data["agents"]
    cols = [BT_BLUE, BT_INDIGO, BT_EMERALD, BT_CORAL, BT_SLATE]
    tot_s = sum(a["sessions"] for a in agents) or 1
    art.draw_bt_bubble_cluster(canvas, m + 196, 350, 160, agents)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 196, 534, f"总计 {data['sessions']:,} 次会话", 18, BT_MUTED, style="sans", bold=True, anchor="ma")

    lx = m + 384
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    for i, item in enumerate(agents[:5]):
        ly = 160 + i * 80
        col = cols[i % len(cols)]
        pct = int(round(100 * item["sessions"] / tot_s))
        draw.rounded_rectangle((_s(lx), _s(ly + 6), _s(lx + 14), _s(ly + 20)), radius=_s(4), fill=(*col, 255))
        _text(draw, lx + 24, ly, _fit(item["agent"], 23, 250, bold=True), 23, BT_INK, style="sans", bold=True)
        _text(draw, W - m - 26, ly + 1, f"{pct}% · {_fmt(item['tokens'], loc)}", 21, col, style="mono", bold=True, anchor="ra")
        bar_w = (W - m - 26) - (lx + 24) - 148
        bw = max(12, int(bar_w * item["sessions"] / max_s))
        draw.rounded_rectangle((_s(lx + 24), _s(ly + 38), _s(lx + 24 + bar_w), _s(ly + 50)), radius=_s(6), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(lx + 24), _s(ly + 38), _s(lx + 24 + bw), _s(ly + 50)), radius=_s(6), fill=(*col, 240))
        _text(draw, W - m - 26, ly + 34, f"{item['sessions']:,}次", 18, BT_MUTED, style="mono", bold=True, anchor="ra")

    # Bottom Split: Left Top 4 Models + Topic DNA | Right Top 6 Tools (y=592..1286)
    half_w = (uw - gap) / 2
    rx = m + half_w + gap

    base._rounded_card_with_shadow(canvas, (m, 592, m + half_w, 932), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 24, 612, "高频模型底座", 25, BT_INK, style="sans", bold=True)
    pill_styles = [((239, 246, 255, 255), BT_BLUE), ((238, 242, 255, 255), BT_INDIGO), ((236, 253, 245, 255), BT_EMERALD), ((255, 247, 237, 255), BT_CORAL)]
    for i, mod in enumerate(data["top_models"][:4]):
        pbg, pfg = pill_styles[i % len(pill_styles)]
        py = 664 + i * 62
        draw.rounded_rectangle((_s(m + 24), _s(py), _s(m + half_w - 24), _s(py + 50)), radius=_s(15), fill=pbg)
        _text(draw, m + 42, py + 25, _fit(mod, 20, half_w - 110, style="mono", bold=True), 20, pfg, style="mono", bold=True, anchor="lm")
        _text(draw, m + half_w - 42, py + 25, f"#0{i + 1}", 17, pfg, style="mono", bold=True, anchor="rm")

    base._rounded_card_with_shadow(canvas, (m, 946, m + half_w, 1286), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 24, 966, "协作场景 DNA", 25, BT_INK, style="sans", bold=True)
    topics = data["topics"][:4]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    for i, (tlbl, tcnt) in enumerate(topics):
        ty = 1022 + i * 62
        col = cols[i % len(cols)]
        pct = int(round(100 * tcnt / tot_tp))
        _text(draw, m + 24, ty, _fit(tlbl, 21, 110, bold=True), 21, BT_INK, style="sans", bold=True)
        bx1, bx2 = m + 136, m + half_w - 94
        bw = max(12, int((bx2 - bx1) * tcnt / max_tp))
        draw.rounded_rectangle((_s(bx1), _s(ty + 6), _s(bx2), _s(ty + 24)), radius=_s(8), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(bx1), _s(ty + 6), _s(bx1 + bw), _s(ty + 24)), radius=_s(8), fill=(*col, 245))
        _text(draw, m + half_w - 24, ty + 2, f"{pct}%", 20, col, style="mono", bold=True, anchor="ra")

    base._rounded_card_with_shadow(canvas, (rx, 592, W - m, 1286), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 24, 612, "高频工具前六", 25, BT_INK, style="sans", bold=True)
    _text(draw, W - m - 24, 618, f"场均 {data['tools_per_session']:.1f} 次", 18, BT_EMERALD, style="sans", bold=True, anchor="ra")
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    for i, (tname, tcnt) in enumerate(tools):
        ty = 668 + i * 100
        col = cols[i % len(cols)]
        draw.rounded_rectangle((_s(rx + 22), _s(ty), _s(W - m - 22), _s(ty + 86)), radius=_s(16), fill=(248, 250, 252, 255), outline=(226, 232, 240, 255), width=_s(1))
        _text(draw, rx + 38, ty + 14, _fit(tname, 22, half_w - 190, style="mono", bold=True), 22, BT_INK, style="mono", bold=True)
        _text(draw, W - m - 38, ty + 15, f"{tcnt:,} 次", 20, col, style="mono", bold=True, anchor="ra")
        bw = max(14, int((half_w - 76) * tcnt / max_t))
        draw.rounded_rectangle((_s(rx + 38), _s(ty + 54), _s(W - m - 38), _s(ty + 68)), radius=_s(7), fill=(226, 232, 240, 255))
        draw.rounded_rectangle((_s(rx + 38), _s(ty + 54), _s(rx + 38 + bw), _s(ty + 68)), radius=_s(7), fill=(*col, 245))

    _bt_footer(draw, 2, "右滑查看 03 节奏效率 →")
    return canvas


def _bt_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 3, "节奏效率")
    m = 32
    gap = 14
    uw = W - 2 * m
    loc = data["locale"]

    # Top DARK Chronometer Aurora Hero (y=72..302)
    art.draw_bt_aurora_panel(canvas, (m, 72, W - m, 302), variant="chronometer", radius=26, shadow=True)
    _alpha_overlay(
        canvas,
        lambda od: (
            od.rounded_rectangle((_s(m + 336), _s(92), _s(m + 716), _s(282)), radius=_s(20), fill=(15, 23, 42, 138), outline=(255, 255, 255, 55), width=_s(1)),
            od.rounded_rectangle((_s(W - m - 270), _s(92), _s(W - m - 20), _s(282)), radius=_s(20), fill=(15, 23, 42, 158), outline=(255, 255, 255, 65), width=_s(1)),
        ),
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 26, 94, "个人专注高峰", 19, (165, 180, 252), style="sans", bold=True)
    _text(draw, m + 24, 124, f"{data['peak_hour']:02d}:00", 96, BT_WHITE, style="display", bold=True)
    _text(draw, m + 26, 240, f"连击 {data['longest_streak'] or data['active_days']} 天 · {data['peak_weekday_zh']}最忙", 19, (167, 243, 208), style="sans", bold=True)

    cx_m = m + 356
    _text(draw, cx_m, 106, "昼夜精力分布", 20, BT_WHITE, style="sans", bold=True)
    c_cols = [(56, 189, 248), (129, 140, 248), (52, 211, 153)]
    for i, (clbl, ccnt, cpct) in enumerate(data["circadian"]):
        cy = 144 + i * 44
        col = c_cols[i]
        _text(draw, cx_m, cy, clbl, 19, (214, 224, 238), style="sans", bold=True)
        _text(draw, cx_m + 340, cy, f"{cpct}% ({ccnt:,})", 18, col, style="mono", bold=True, anchor="ra")
        bw = max(8, int(340 * cpct / 100)) if cpct > 0 else 4
        draw.rounded_rectangle((_s(cx_m), _s(cy + 25), _s(cx_m + 340), _s(cy + 33)), radius=_s(4), fill=(30, 41, 59, 220))
        draw.rounded_rectangle((_s(cx_m), _s(cy + 25), _s(cx_m + bw), _s(cy + 33)), radius=_s(4), fill=(*col, 255))

    bx_s = W - m - 270
    _text(draw, bx_s + 22, 110, "全年最忙一日", 19, (125, 211, 252), style="sans", bold=True)
    _text(draw, bx_s + 22, 144, f"{data['max_daily']:,}", 62, BT_WHITE, style="display", bold=True)
    _text(draw, bx_s + 148, 178, "次对话", 19, (203, 213, 225), style="sans", bold=True)
    _text(draw, bx_s + 22, 232, data["busiest_date"] or "—", 21, (167, 243, 208), style="mono", bold=True)

    # Chunky Emerald Mobile Heatmap Card (y=316..598)
    base._rounded_card_with_shadow(canvas, (m, 316, W - m, 598), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 24, 334, "年度每日协作热力图", 24, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(W - m - 276), _s(330), _s(W - m - 24), _s(368)), radius=_s(19), fill=(236, 253, 245, 255))
    _text(draw, W - m - 150, 349, f"活跃 {data['active_days']} 天 · 日均 {data['sessions_per_day']:.1f} 次", 17, BT_EMERALD, style="sans", bold=True, anchor="mm")
    bt_heat = [(238, 242, 248), (167, 243, 208), (52, 211, 153), (16, 185, 129), (4, 120, 87)]
    _draw_annual_heatmap(draw, m + 20, 376, uw - 40, 210, data["daily_counts"], data["year"], bt_heat, BT_MUTED, cell_radius=4.5)

    # Mid Split: 12-Month Rhythm | Mon-Sun Weekday Bars (y=612..916)
    lw = 618
    rx = m + lw + gap
    rw = uw - lw - gap
    base._rounded_card_with_shadow(canvas, (m, 612, m + lw, 916), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, m + 24, 632, "月度活跃节奏", 24, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(m + lw - 208), _s(628), _s(m + lw - 22), _s(664)), radius=_s(18), fill=(239, 246, 255, 255))
    _text(draw, m + lw - 115, 646, f"{peak_m}月峰值 {mpeak}次", 18, BT_BLUE, style="sans", bold=True, anchor="mm")
    cx1_all, cx2_all = m + 22, m + lw - 22
    ctop, cbot = 708, 864
    step = (cx2_all - cx1_all) / 12
    pts: list[tuple[float, float]] = []
    for i, v in enumerate(mvals):
        x1 = cx1_all + i * step + 5
        x2 = cx1_all + (i + 1) * step - 5
        bh = max(8, int((cbot - ctop) * (v / mpeak))) if v > 0 else 6
        is_pk = v == mpeak and v > 0
        col = BT_BLUE if is_pk else ((191, 219, 254) if v > 0 else (241, 245, 249))
        draw.rounded_rectangle((_s(x1), _s(cbot - bh), _s(x2), _s(cbot)), radius=_s(6), fill=(*col, 255))
        pts.append(((x1 + x2) / 2, cbot - bh - 8))
        if is_pk:
            _text(draw, (x1 + x2) / 2, cbot - bh - 30, str(v), 17, BT_BLUE, style="mono", bold=True, anchor="ma")
        if (i + 1) in (1, 3, 5, 7, 9, 11, 12) or is_pk:
            _text(draw, (x1 + x2) / 2, cbot + 12, f"{i + 1}月", 16, BT_INK if is_pk else BT_MUTED, style="sans", bold=True, anchor="ma")
    _draw_trend_overlay(draw, pts, BT_INDIGO, BT_WHITE, BT_INDIGO)

    base._rounded_card_with_shadow(canvas, (rx, 612, W - m, 916), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 22, 632, "星期偏好", 24, BT_INK, style="sans", bold=True)
    _text(draw, W - m - 22, 638, data["peak_weekday_zh"], 19, BT_INDIGO, style="sans", bold=True, anchor="ra")
    _draw_weekday_bars(draw, rx + 16, 680, rw - 32, 222, data["weekdays"], peak_rgb=BT_INDIGO, bar_rgb=(199, 210, 254), empty_rgb=(241, 245, 249), label_rgb=BT_MUTED, radius=6)

    # Bottom Split: Left 24H Radial Halo Clock | Right Cubic-Bezier Token Flow Sankey (y=930..1286)
    blw = 436
    rx2 = m + blw + gap
    brw = uw - blw - gap
    base._rounded_card_with_shadow(canvas, (m, 930, m + blw, 1286), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 24, 948, "24 小时极光光环钟", 24, BT_INK, style="sans", bold=True)
    art.draw_bt_radial_halo_clock(canvas, m + blw / 2, 1134, 110, data["hourly"], data["peak_hour"])
    draw = ImageDraw.Draw(canvas, "RGBA")

    base._rounded_card_with_shadow(canvas, (rx2, 930, W - m, 1286), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx2 + 24, 948, "Token 流向与缓存", 24, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(W - m - 246), _s(944), _s(W - m - 22), _s(980)), radius=_s(18), fill=(236, 253, 245, 255))
    _text(draw, W - m - 134, 962, f"省 {_fmt(data['cached_tokens'], loc)} ({data['cache_pct']}%)", 17, BT_EMERALD, style="sans", bold=True, anchor="mm")
    art.draw_bt_token_flow_ribbon(canvas, rx2 + 16, 1004, brw - 32, 260, data["input_tokens"], data["cached_tokens"], data["output_tokens"], data["reasoning_tokens"])
    draw = ImageDraw.Draw(canvas, "RGBA")

    _bt_footer(draw, 3, "右滑查看 04 年度收官 →")
    return canvas


def _bt_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 4, "年度收官")
    m = 32
    gap = 14
    uw = W - 2 * m
    loc = data["locale"]

    # Top DARK Nebula Aurora Persona Hero + Holographic SSS Medallion (y=72..346)
    art.draw_bt_aurora_panel(canvas, (m, 72, W - m, 346), variant="nebula", radius=28, shadow=True)
    _alpha_overlay(canvas, lambda od: od.rounded_rectangle((_s(m + 26), _s(96), _s(m + 224), _s(134)), radius=_s(19), fill=(16, 185, 129, 60), outline=(52, 211, 153, 130), width=_s(1)))
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 125, 115, f"{data['year']} 年度工作签名", 18, (167, 243, 208), style="sans", bold=True, anchor="mm")
    _text(draw, m + 26, 150, _fit(data["personality"], 54, 680, bold=True), 54, BT_WHITE, style="sans", bold=True)
    _text(draw, m + 26, 224, _fit(data["analogy_line"], 21, 680, bold=True), 21, (199, 210, 254), style="sans", bold=True)

    chips = [
        (f"Token {_fmt(data['tokens'], loc)}", (37, 99, 235, 120), (219, 234, 254)),
        (f"{data['sessions']:,} 会话", (79, 70, 229, 120), (224, 231, 255)),
        (f"{data['active_days']} 活跃日", (5, 150, 105, 120), (209, 250, 229)),
    ]
    cx = float(m + 26)
    for label, bg_rgba, fg_c in chips:
        cw = _text_w(label, 19, style="sans", bold=True) + 32
        _alpha_overlay(canvas, lambda od, x0=cx, w0=cw, b0=bg_rgba: od.rounded_rectangle((_s(x0), _s(276), _s(x0 + w0), _s(318)), radius=_s(21), fill=b0))
        draw = ImageDraw.Draw(canvas, "RGBA")
        _text(draw, cx + cw / 2, 297, label, 19, fg_c, style="sans", bold=True, anchor="mm")
        cx += cw + 12

    art.draw_bt_holo_rank_badge(canvas, W - m - 246, 94, 224, 230, data["rank_code"], data["rank_title"], data["radar_avg"])
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Mid Split: Left 5-Axis Radar | Right 2x3 6-Badge Wall (y=362..972)
    lw = 448
    rx = m + lw + gap
    rw = uw - lw - gap
    base._rounded_card_with_shadow(canvas, (m, 362, m + lw, 972), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=15, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 24, 382, "五维能力雷达", 25, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(m + lw - 128), _s(380), _s(m + lw - 22), _s(416)), radius=_s(18), fill=(239, 246, 255, 255))
    _text(draw, m + lw - 75, 398, f"均分 {data['radar_avg']}", 18, BT_BLUE, style="mono", bold=True, anchor="mm")
    _draw_radar_chart(canvas, m + lw / 2, 676, 114, data["radar_axes"], stroke_rgb=BT_BLUE, fill_rgba=(*BT_INDIGO, 62), grid_rgb=(196, 206, 222), label_rgb=BT_INK, score_rgb=BT_BLUE, dot_fill_rgb=BT_WHITE)
    draw = ImageDraw.Draw(canvas, "RGBA")

    base._rounded_card_with_shadow(canvas, (rx, 362, W - m, 972), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=15, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 24, 382, "年度成就徽章墙", 25, BT_INK, style="sans", bold=True)
    _text(draw, W - m - 24, 388, "解锁 6/6", 19, BT_EMERALD, style="sans", bold=True, anchor="ra")

    b_styles = [(BT_BLUE, (239, 246, 255, 255)), (BT_EMERALD, (236, 253, 245, 255)), (BT_CORAL, (255, 247, 237, 255)), (BT_INDIGO, (238, 242, 255, 255)), (BT_AMBER, (254, 243, 199, 255)), (BT_CYAN, (224, 242, 254, 255))]
    bw = (rw - 48 - 12) / 2
    bh = 160
    for i, (kind, btitle, bsub) in enumerate(data["badges"]):
        r, c = divmod(i, 2)
        bx = rx + 24 + c * (bw + 12)
        by = 438 + r * (bh + 14)
        col, bg_t = b_styles[i % len(b_styles)]
        draw.rounded_rectangle((_s(bx), _s(by), _s(bx + bw), _s(by + bh)), radius=_s(18), fill=(248, 250, 252, 255), outline=(226, 232, 240, 255), width=_s(1.2))
        _draw_badge_icon(draw, kind, bx + 36, by + 44, 22, col, bg_t, rounded=True)
        _text(draw, bx + 68, by + 26, _fit(btitle, 22, bw - 78, bold=True), 22, BT_INK, style="sans", bold=True)
        draw.line((_s(bx + 16), _s(by + 96), _s(bx + bw - 16), _s(by + 96)), fill=(226, 232, 240, 255), width=_s(1))
        _text(draw, bx + 16, by + 114, _fit(bsub, 18, bw - 32, bold=True), 18, col, style="sans", bold=True)

    # Bottom Privacy Vault & Local-First Verification Card (y=986..1286)
    base._rounded_card_with_shadow(canvas, (m, 986, W - m, 1286), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    _paste_asset(canvas, "motif_bento_vault.jpg", W - m - 224, 1026, 204, 204, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.ellipse((_s(m + 26), _s(1020), _s(m + 42), _s(1036)), fill=(*BT_EMERALD, 255))
    _text(draw, m + 54, 1012, "隐私与本地优先验证", 25, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(m + 318), _s(1010), _s(m + 516), _s(1048)), radius=_s(19), fill=(236, 253, 245, 255))
    _text(draw, m + 417, 1029, "0 字节云端上传", 18, BT_EMERALD, style="sans", bold=True, anchor="mm")

    draw.line((_s(m + 26), _s(1070), _s(W - m - 246), _s(1070)), fill=BT_BORDER, width=_s(1.2))
    checks = [
        ("原始文件", "严格只读访问"),
        ("网络状态", "默认完全离线"),
        ("敏感过滤", "自动跳过密钥凭证"),
        ("输出范围", "仅聚合统计无正文"),
    ]
    for i, (k, v) in enumerate(checks):
        r, c = divmod(i, 2)
        cx = m + 26 + c * 366
        cy = 1094 + r * 66
        _text(draw, cx, cy, k, 16, BT_FAINT, style="sans", bold=True)
        _text(draw, cx, cy + 24, v, 21, BT_INK, style="sans", bold=True)
    _text(draw, m + 26, 1236, f"智能体年鉴 · {data['year']} 永久留存于你的本机", 18, BT_MUTED, style="sans", bold=True)

    _bt_footer(draw, 4, "完 · 四联全套年报")
    return canvas


# ======================================================================
# STYLE 4: Terminal — 极客终端命令行（Pillow 零依赖离线兜底版）
# ======================================================================
TM_BG = (10, 15, 22)
TM_PANEL = (16, 23, 34, 245)
TM_BORDER = (38, 53, 73, 255)
TM_GREEN = (57, 255, 20)
TM_CYAN = (56, 189, 248)
TM_AMBER = (251, 191, 36)
TM_MAGENTA = (192, 132, 252)
TM_TEXT = (230, 237, 243)
TM_MUTED = (139, 148, 158)


def _tm_base(data: Mapping[str, Any], page: int, cmd: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    canvas = Image.new("RGBA", (SW, SH), (*TM_BG, 255))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 26
    draw.rounded_rectangle((_s(m), _s(m), _s(W - m), _s(H - m)), radius=_s(14), fill=(13, 18, 26, 255), outline=TM_BORDER, width=_s(2))
    draw.rectangle((_s(m + 2), _s(m + 2), _s(W - m - 2), _s(m + 46)), fill=(18, 26, 38, 255))
    for i, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        draw.ellipse((_s(m + 18 + i * 22), _s(m + 17), _s(m + 31 + i * 22), _s(m + 30)), fill=(*c, 255))
    _text(draw, m + 94, m + 14, f"root@local:~/agent-wrapped — zsh (0{page}/04)", 17, TM_TEXT, style="mono", bold=True)
    _text(draw, W - m - 18, m + 14, f"OFFLINE · CACHE {data['cache_pct']}%", 16, TM_GREEN, style="mono", bold=True, anchor="ra")
    draw.rounded_rectangle((_s(m + 18), _s(m + 58), _s(W - m - 18), _s(m + 98)), radius=_s(8), fill=(20, 29, 43, 255), outline=TM_BORDER, width=_s(1))
    _text(draw, m + 32, m + 68, f"❯ agent-wrapped {cmd}", 18, TM_CYAN, style="mono", bold=True)
    draw.rectangle((_s(m + 2), _s(H - m - 40), _s(W - m - 2), _s(H - m - 2)), fill=(11, 17, 26, 255))
    _text(draw, m + 18, H - m - 29, f"[NORMAL] 0{page}/04 · 极客终端命令行", 16, TM_GREEN, style="mono", bold=True)
    _text(draw, W - m - 18, H - m - 29, f"0B UPLOAD · {data['year']}", 16, TM_AMBER, style="mono", bold=True, anchor="ra")
    return canvas, draw


def _tm_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, draw = _tm_base(data, 1, f"--year {data['year']} --offline --tui")
    loc = data["locale"]
    m = 44
    uw = W - 2 * m
    draw.rounded_rectangle((_s(m), _s(140), _s(W - m), _s(450)), radius=_s(12), fill=TM_PANEL, outline=(*TM_GREEN, 160), width=_s(1.5))
    _text(draw, m + 22, 160, "TOTAL_TOKENS // 全年累计 Token", 19, TM_MUTED, style="mono", bold=True)
    tok = _fmt(data["tokens"], loc)
    _text(draw, m + 20, 198, tok, 114 if len(tok) >= 6 else 128, TM_GREEN, style="mono", bold=True)
    _text(draw, m + 22, 344, f"EXACT: {data['tokens']:,} · TOP: {data['top_agent']} ({data['top_agent_pct']}%)", 19, TM_CYAN, style="mono", bold=True)
    _text(draw, m + 22, 392, _fit(data["analogy_line"], 21, uw - 44, bold=True), 21, TM_AMBER, style="sans", bold=True)

    kpis = [
        ("01 会话总数", f"{data['sessions']:,}", TM_GREEN),
        ("02 消息轮次", f"{data['messages']:,}", TM_CYAN),
        ("03 工具调用", f"{data['tool_calls']:,}", TM_AMBER),
        ("04 活跃天数", f"{data['active_days']} 天", TM_MAGENTA),
        ("05 单日峰值", f"{data['max_daily']} 次", TM_CYAN),
        ("06 战力评级", f"{data['rank_code']} ({data['radar_avg']}分)", TM_GREEN),
    ]
    cw = (uw - 16) / 2
    for i, (lbl, val, col) in enumerate(kpis):
        r, c = divmod(i, 2)
        x1 = m + c * (cw + 16)
        y1 = 468 + r * 184
        draw.rounded_rectangle((_s(x1), _s(y1), _s(x1 + cw), _s(y1 + 168)), radius=_s(10), fill=TM_PANEL, outline=TM_BORDER, width=_s(1.5))
        _text(draw, x1 + 20, y1 + 20, lbl, 19, TM_MUTED, style="sans", bold=True)
        _text(draw, x1 + 20, y1 + 66, val, 54, col, style="mono", bold=True)
    _text(draw, m, 1054, f'export PERSONA="{data["personality"]}"', 22, TM_CYAN, style="mono", bold=True)
    tm_pal = [((18, 36, 28, 255), TM_GREEN, (*TM_GREEN, 180)), ((16, 32, 48, 255), TM_CYAN, (*TM_CYAN, 180)), ((40, 32, 16, 255), TM_AMBER, (*TM_AMBER, 180))]
    _draw_tag_pills(draw, m, 1100, uw, data["tags"], tm_pal, font_size=19, pill_h=44, radius=6, gap_x=10, gap_y=12, max_rows=2)
    return canvas


def _tm_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, draw = _tm_base(data, 2, "top --agents --tools")
    loc = data["locale"]
    m = 44
    uw = W - 2 * m
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    cols = [TM_GREEN, TM_CYAN, TM_AMBER, TM_MAGENTA, TM_CYAN]
    draw.rounded_rectangle((_s(m), _s(140), _s(W - m), _s(660)), radius=_s(10), fill=TM_PANEL, outline=TM_BORDER, width=_s(1.5))
    _text(draw, m + 20, 158, "PID   AGENT                SESSIONS        TOKENS", 18, TM_GREEN, style="mono", bold=True)
    for i, a in enumerate(agents[:5]):
        y = 208 + i * 86
        col = cols[i % 5]
        pct = int(round(100 * a["sessions"] / tot_s))
        _text(draw, m + 20, y, f"100{i + 1}  {_fit(a['agent'], 23, 280, bold=True)}", 23, col, style="mono", bold=True)
        _text(draw, W - m - 20, y, f"{a['sessions']:,} ({pct}%)  {_fmt(a['tokens'], loc)}", 21, TM_TEXT, style="mono", bold=True, anchor="ra")
        bw = max(12, int((uw - 40) * a["sessions"] / max_s))
        draw.rectangle((_s(m + 20), _s(y + 40), _s(W - m - 20), _s(y + 52)), fill=(24, 35, 50, 255))
        draw.rectangle((_s(m + 20), _s(y + 40), _s(m + 20 + bw), _s(y + 52)), fill=(*col, 240))
    draw.rounded_rectangle((_s(m), _s(680), _s(W - m), _s(1260)), radius=_s(10), fill=TM_PANEL, outline=TM_BORDER, width=_s(1.5))
    _text(draw, m + 20, 700, "$ history | top 6 tools", 22, TM_AMBER, style="mono", bold=True)
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    for i, (tn, tc) in enumerate(tools):
        y = 752 + i * 80
        col = cols[i % 5]
        _text(draw, m + 20, y, f"$ {_fit(tn, 22, 420, style='mono', bold=True)}", 22, TM_TEXT, style="mono", bold=True)
        _text(draw, W - m - 20, y, f"{tc:,} 次", 20, col, style="mono", bold=True, anchor="ra")
        bw = max(12, int((uw - 40) * tc / max_t))
        draw.rectangle((_s(m + 20), _s(y + 38), _s(W - m - 20), _s(y + 50)), fill=(24, 35, 50, 255))
        draw.rectangle((_s(m + 20), _s(y + 38), _s(m + 20 + bw), _s(y + 50)), fill=(*col, 240))
    return canvas


def _tm_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, draw = _tm_base(data, 3, "rhythm --heatmap --df")
    loc = data["locale"]
    m = 44
    uw = W - 2 * m
    draw.rounded_rectangle((_s(m), _s(140), _s(W - m), _s(320)), radius=_s(10), fill=TM_PANEL, outline=(*TM_CYAN, 160), width=_s(1.5))
    _text(draw, m + 22, 158, "PEAK_HOUR (LOCAL)", 18, TM_CYAN, style="mono", bold=True)
    _text(draw, m + 22, 190, f"{data['peak_hour']:02d}:00", 86, TM_GREEN, style="mono", bold=True)
    _text(draw, W - m - 22, 198, f"MAX_BURST: {data['max_daily']} 次 ({data['busiest_date'] or '—'})", 21, TM_AMBER, style="mono", bold=True, anchor="ra")
    _text(draw, W - m - 22, 244, f"STREAK: {data['longest_streak'] or data['active_days']} 天 · {data['peak_weekday_zh']}最忙", 20, TM_TEXT, style="sans", bold=True, anchor="ra")

    draw.rounded_rectangle((_s(m), _s(338), _s(W - m), _s(614)), radius=_s(10), fill=TM_PANEL, outline=(*TM_GREEN, 150), width=_s(1.5))
    _text(draw, m + 20, 354, "DAILY HEATMAP", 21, TM_GREEN, style="mono", bold=True)
    tm_heat = [(20, 29, 40), (14, 68, 41), (0, 109, 50), (38, 166, 65), (57, 211, 83)]
    _draw_annual_heatmap(draw, m + 16, 390, uw - 32, 210, data["daily_counts"], data["year"], tm_heat, TM_MUTED, cell_radius=3.0)

    draw.rounded_rectangle((_s(m), _s(632), _s(W - m), _s(930)), radius=_s(10), fill=TM_PANEL, outline=TM_BORDER, width=_s(1.5))
    _text(draw, m + 20, 648, "WEEKDAY DISTRIBUTION", 21, TM_MAGENTA, style="mono", bold=True)
    _draw_weekday_bars(draw, m + 24, 690, uw - 48, 220, data["weekdays"], peak_rgb=TM_MAGENTA, bar_rgb=(36, 53, 75), empty_rgb=(24, 35, 50), label_rgb=TM_MUTED, radius=4)

    draw.rounded_rectangle((_s(m), _s(948), _s(W - m), _s(1260)), radius=_s(10), fill=TM_PANEL, outline=TM_BORDER, width=_s(1.5))
    _text(draw, m + 20, 966, f"$ df -h /tokens (CACHE {data['cache_pct']}%)", 21, TM_AMBER, style="mono", bold=True)
    for i, (lbl, val, col) in enumerate((("/cache 缓存", data["cached_tokens"], TM_GREEN), ("/input 输入", data["input_tokens"], TM_CYAN), ("/output 输出", data["output_tokens"], TM_MAGENTA), ("/reason 推理", data["reasoning_tokens"], TM_AMBER))):
        y = 1018 + i * 56
        _text(draw, m + 20, y, lbl, 20, col, style="mono", bold=True)
        _text(draw, W - m - 20, y, _fmt(val, loc), 22, TM_TEXT, style="mono", bold=True, anchor="ra")
    return canvas


def _tm_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, draw = _tm_base(data, 4, "verify --signature --export")
    loc = data["locale"]
    m = 44
    uw = W - 2 * m
    draw.rounded_rectangle((_s(m), _s(140), _s(W - m), _s(370)), radius=_s(10), fill=TM_PANEL, outline=(*TM_GREEN, 180), width=_s(1.8))
    _text(draw, m + 22, 160, f"PERSONA :: {data['year']}", 18, TM_CYAN, style="mono", bold=True)
    _text(draw, m + 22, 198, _fit(data["personality"], 52, 680, bold=True), 52, TM_TEXT, style="sans", bold=True)
    _text(draw, m + 22, 276, _fit(data["analogy_line"], 21, 680, bold=True), 21, TM_GREEN, style="sans", bold=True)
    _text(draw, W - m - 36, 224, data["rank_code"], 76, TM_GREEN, style="mono", bold=True, anchor="rm")
    _text(draw, W - m - 36, 294, f"AVG {data['radar_avg']}/100", 19, TM_CYAN, style="mono", bold=True, anchor="rm")

    draw.rounded_rectangle((_s(m), _s(388), _s(W - m), _s(940)), radius=_s(10), fill=TM_PANEL, outline=TM_BORDER, width=_s(1.5))
    _draw_radar_chart(canvas, W / 2, 668, 136, data["radar_axes"], stroke_rgb=TM_GREEN, fill_rgba=(*TM_GREEN, 56), grid_rgb=(48, 66, 88), label_rgb=TM_TEXT, score_rgb=TM_CYAN, dot_fill_rgb=TM_BG)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rounded_rectangle((_s(m), _s(958), _s(W - m), _s(1260)), radius=_s(10), fill=TM_PANEL, outline=(*TM_CYAN, 160), width=_s(1.5))
    _text(draw, m + 22, 980, "$ sha256sum --check privacy.manifest", 20, TM_CYAN, style="mono", bold=True)
    _text(draw, m + 22, 1030, "[PASS] READ_ONLY_FS=true · 原始日志严格只读", 20, TM_GREEN, style="mono", bold=True)
    _text(draw, m + 22, 1076, "[PASS] NETWORK_OFFLINE=true · 云端上传 0 字节", 20, TM_GREEN, style="mono", bold=True)
    _text(draw, m + 22, 1122, "[PASS] SECRET_FILTER=active · 自动跳过密钥凭证", 20, TM_GREEN, style="mono", bold=True)
    _text(draw, m + 22, 1184, f"TOTAL_TOKENS = {_fmt(data['tokens'], loc)} ({data['tokens']:,})", 24, TM_AMBER, style="mono", bold=True)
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
    if theme_key == "Terminal":
        return [_tm_page_01(data), _tm_page_02(data), _tm_page_03(data), _tm_page_04(data)]
    return [_bt_page_01(data), _bt_page_02(data), _bt_page_03(data), _bt_page_04(data)]


def export_theme_strip(paths: list[Path], theme: str, output_path: Path) -> Path:
    sw, sh = W, H
    if paths and Path(paths[0]).exists():
        with Image.open(paths[0]) as probe:
            sw, sh = probe.size
    tw = 420
    th = max(300, int(round(tw * sh / max(1, sw))))
    ratio_lbl = "9:16" if sh >= int(sw * 1.6) else "4:5"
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
    draw.text((pad_x, pad_y), f"{title_str}  ·  手机全屏四联版", font=font_title, fill=(242, 245, 248))
    draw.text((cw - pad_x, pad_y + 8), f"四联 · {sw}×{sh} ({ratio_lbl})", font=font_sub, fill=(148, 163, 184), anchor="ra")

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
    active_themes = [t for t in THEMES if t in paths_by_theme]
    sw, sh = W, H
    for t in active_themes:
        if paths_by_theme[t] and Path(paths_by_theme[t][0]).exists():
            with Image.open(paths_by_theme[t][0]) as probe:
                sw, sh = probe.size
            break
    tw = 300
    th = max(240, int(round(tw * sh / max(1, sw))))
    ratio_lbl = "9:16" if sh >= int(sw * 1.6) else "4:5"
    margin_x, margin_y = 36, 30
    gap_x, gap_y = 18, 30
    label_h = 34
    col_hdr_h = 32
    header_h = 56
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

    draw.text((margin_x, margin_y), f"智能体年鉴 · {len(active_themes)} 套风格四联全览", font=font_title, fill=(242, 245, 248))
    draw.text((width - margin_x, margin_y + 8), f"{len(active_themes)} 套风格 × 四页 · {sw}×{sh} ({ratio_lbl})", font=font_page, fill=(148, 163, 184), anchor="ra")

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
