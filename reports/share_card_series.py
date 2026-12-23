"""Flagship high-density 4-card narrative deck renderer for Agent Wrapped (3 themes x 4 pages).

Designed with app-grade annual report information density (inspired by NetEase Cloud Music,
Bilibili, GitHub Unwrapped, and Apple Keynote), combining bold high-contrast dark Hero
anchors, tactile paper/desk/studio backdrops, custom risograph/woodcut/3D artworks,
GitHub-style activity heatmaps, 5-axis capability radar charts, 2x3 visual achievement
badge walls, weekday & circadian breakdowns, topic DNA, and human-readable analogies —
rendered at 2x supersampling (2160x2700 -> LANCZOS -> 1080x1350).

Pages per theme:
  01 overview  — 封面总览 · 总量揭晓、趣味换算、六维指标与身份标签
  02 agents    — 阵营兵器 · 平台榜单、模型矩阵、领域 DNA 与高频工具
  03 rhythm    — 节奏效率 · 活跃热力图、月度走势、星期偏好、昼夜分布与缓存
  04 workbench — 年度收官 · 战力评级、五维雷达、六枚成就徽章与本地核验
"""
from __future__ import annotations

from datetime import date, timedelta
import math
import random
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageDraw, ImageFilter, ImageOps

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
    "Editorial": "瑞士印艺典藏画报",
    "Receipt": "复古热敏分段票据",
    "BentoLight": "极简瓷光工作台",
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


def _fmt(val: int | float) -> str:
    return base._fmt_compact(val)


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
        or f"在 {data['active_days']} 个活跃日里，与 {data['agent_count']} 个本地智能体协作完成 {data['sessions']:,} 次深度会话。"
    ).replace("Agent", "智能体")

    # Keep up to 6 models and 6 tools directly from report (share_card_new slices to 4)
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

    # Daily counts for GitHub-style heatmap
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
    data["max_daily"] = int(
        report.get("max_daily_conversations") or max(daily_counts.values(), default=0)
    )

    # Weekdays Mon..Sun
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

    # Circadian 3-bucket split: Day (06-17), Evening (18-23), Night (00-05)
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
        ("日间 06-17", day_c, day_p),
        ("晚间 18-23", eve_c, eve_p),
        ("深夜 00-05", night_c, night_p),
    ]

    # Top agent share & derived rates
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    data["top_agent_pct"] = int(round(100 * agents[0]["sessions"] / tot_s)) if agents else 0
    data["sessions_per_day"] = data["sessions"] / max(1, data["active_days"])
    data["messages_per_session"] = data["messages"] / max(1, data["sessions"])
    data["tools_per_session"] = data["tool_calls"] / max(1, data["sessions"])
    data["monthly_total"] = sum(data["monthly"])
    data["peak_month"] = (
        (data["monthly"].index(max(data["monthly"])) + 1) if any(data["monthly"]) else 0
    )

    # Human-readable fun analogies (strictly derived from real numbers)
    books_equiv = total // 500_000
    if books_equiv >= 100_000:
        books_str = f"≈ 精读 {_fmt(books_equiv)} 本《三体》"
    elif books_equiv >= 1:
        books_str = f"≈ 精读 {books_equiv:,} 本《三体》"
    elif total > 0:
        books_str = f"≈ 精读 {max(1, total // 1_500):,} 篇技术长文"
    else:
        books_str = "等待首次本地扫描"

    code_lines = out_tok // 15
    if code_lines >= 1:
        code_str = f"生成约 {_fmt(code_lines)} 行代码"
    elif data["messages"] > 0:
        code_str = f"沉淀 {data['messages']:,} 轮对话"
    else:
        code_str = "纯本地离线分析"
    data["analogy_line"] = f"{books_str}  ·  {code_str}"
    data["books_str"] = books_str
    data["code_str"] = code_str

    # 5-Axis Capability Radar (0..100) + Overall Rank
    if data["sessions"] <= 0:
        scores = [0, 0, 0, 0, 0]
    else:
        s_breadth = min(100, int(round(min(data["agent_count"], 7) / 7 * 90 + (10 if data["agent_count"] >= 5 else 0))))
        s_cache = min(100, max(18, data["cache_pct"]))
        s_auto = min(
            100,
            int(
                round(
                    min(data["tools_per_session"], 55.0) / 55.0 * 65
                    + min(data["tool_calls"], 80_000) / 80_000 * 35
                )
            ),
        )
        s_auto = max(12, s_auto) if data["tool_calls"] > 0 else 8
        streak_val = data["longest_streak"] or data["active_days"]
        s_grit = min(
            100,
            int(round(min(streak_val, 60) / 60 * 55 + min(data["active_days"], 150) / 150 * 45)),
        )
        s_grit = max(15, s_grit)
        s_depth = min(
            100,
            int(
                round(
                    min(data["messages_per_session"], 35.0) / 35.0 * 50
                    + min(total, 5_000_000_000) / 5_000_000_000 * 50
                )
            ),
        )
        s_depth = max(18, s_depth)
        scores = [s_breadth, s_cache, s_auto, s_grit, s_depth]

    radar_labels = ("多平台广度", "缓存效率", "工具自动化", "持续毅力", "深度协作")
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

    # 6 Persona Tags
    streak_n = data["longest_streak"] or data["active_days"]
    tags = [
        f"#{data['personality'][:7]}",
        f"#缓存大师 {data['cache_pct']}%" if data["cache_pct"] >= 30 else "#轻量直连派",
        f"#{data['peak_hour']:02d}点巅峰发力",
        f"#{streak_n}天不断档" if streak_n > 0 else "#全新启程",
        f"#{_fmt(data['tool_calls'])}次工具调用" if data["tool_calls"] > 0 else "#纯思辨对话",
        f"#{data['peak_month']}月冲刺王" if data["peak_month"] > 0 else "#本地零上传",
    ]
    data["tags"] = tags

    # 6 Visual Achievement Badges (icon_kind, title, real metric)
    bdate_short = data["busiest_date"][5:] if len(data["busiest_date"]) >= 10 else (data["busiest_date"] or "—")
    data["badges"] = [
        ("crown", "主力王牌搭档", f"{_fit(data['top_agent'], 12, 140)} · {data['top_agent_pct']}%"),
        ("bolt", "缓存节流大师", f"命中 {data['cache_pct']}% · 省 {_fmt(cached)}"),
        ("flame", "持续连击徽章", f"连续 {streak_n} 天不间断"),
        ("gear", "自动化狂飙", f"场均 {data['tools_per_session']:.1f} 次工具"),
        ("clock", "单日最高爆发", f"{bdate_short} · {data['max_daily']} 次会话"),
        ("shield", "本地零上传", f"{data['agent_count']} 平台只读归档"),
    ]

    raw_ach = list(report.get("achievements") or [])
    if not raw_ach:
        raw_ach = [
            f"主力搭档 {data['top_agent']} 承担了 {data['top_agent_pct']}% 的协作",
            f"缓存命中率达到 {data['cache_pct']}%，节省 {_fmt(cached)} 词元",
            f"最长连续活跃 {streak_n} 天，高峰集中在 {data['peak_hour']:02d}:00",
        ]
    data["milestones"] = raw_ach[:3]
    return data


# ======================================================================
# Shared Vector & Compositing Helpers (2x Supersampled, Alpha-Safe)
# ======================================================================
def _load_bg(
    filename: str,
    fallback_rgb: tuple[int, int, int],
    veil_rgba: tuple[int, int, int, int] | None = None,
) -> Image.Image:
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
    """Paste a wide scene artwork clipped cleanly into a crisp or rounded Hero panel."""
    x1, y1, x2, y2 = box
    pw, ph = max(2, _s(x2 - x1)), max(2, _s(y2 - y1))
    sx1, sy1 = _s(x1), _s(y1)

    if shadow:
        sh = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh, "RGBA")
        if radius > 0:
            sd.rounded_rectangle((sx1, sy1 + _s(10), sx1 + pw, sy1 + ph + _s(10)), radius=_s(radius), fill=(15, 23, 42, 42))
        else:
            sd.rectangle((sx1, sy1 + _s(8), sx1 + pw, sy1 + ph + _s(8)), fill=(15, 23, 42, 36))
        sh = sh.filter(ImageFilter.GaussianBlur(_s(18)))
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
        # Smooth horizontal gradient scrim on left 68% for rock-solid text legibility
        grad = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
        strip = Image.new("L", (pw, 1), 0)
        for ix in range(pw):
            frac = ix / max(1, pw - 1)
            if frac <= 0.42:
                a = left_scrim_alpha
            elif frac <= 0.78:
                t = (frac - 0.42) / 0.36
                a = int(left_scrim_alpha * (1.0 - t) ** 1.4)
            else:
                a = 0
            strip.putpixel((ix, 0), max(0, min(255, a)))
        alpha_mask = strip.resize((pw, ph))
        scrim = Image.new("RGBA", (pw, ph), (*left_scrim_rgb, 255))
        scrim.putalpha(alpha_mask)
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
            pad_px = max(10, int(max(bbox[2] - bbox[0], bbox[3] - bbox[1]) * 0.10))
            im = im.crop(
                (
                    max(0, bbox[0] - pad_px),
                    max(0, bbox[1] - pad_px),
                    min(im.width, bbox[2] + pad_px),
                    min(im.height, bbox[3] + pad_px),
                )
            )
        ratio = min(box_w / max(1, im.width), box_h / max(1, im.height))
        rw, rh = max(18, int(im.width * ratio)), max(18, int(im.height * ratio))
        dx = int(round(center_x - rw / 2))
        dy = int(round(top_y + (box_h - rh) / 2))
        base._paste_soft_vignette(canvas, im, (_s(dx), _s(dy)), (_s(rw), _s(rh)), multiply=True)
        return True
    except OSError:
        return False


def _paste_frieze_band(
    canvas: Image.Image,
    filename: str,
    x: float,
    y: float,
    w: float,
    h: float,
) -> bool:
    """Crop the dense middle ornamental woodcut strip and multiply-blend it across the receipt."""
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
        # Crisp multiply blend without fading out left/right edges of ornamental frieze
        sx, sy = _s(x), _s(y)
        fw, fh = fitted.size
        base_crop = canvas.crop((sx, sy, sx + fw, sy + fh)).convert("RGB")
        from PIL import ImageChops
        blended = ImageChops.multiply(base_crop, fitted)
        # Keep vintage ink gentle (72% strength) so it feels letterpress-printed on thermal paper
        soft = Image.blend(base_crop, blended, 0.72)
        canvas.paste(soft, (sx, sy))
        return True
    except OSError:
        return False


def _alpha_overlay(canvas: Image.Image, draw_fn) -> None:
    """Execute translucent RGBA vector drawing safely on a separate overlay layer."""
    layer = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer, "RGBA"))
    canvas.alpha_composite(layer)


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
    draw.line(s_pts, fill=(*line_color, 210), width=_s(2.4), joint="curve")
    for x, y in pts:
        draw.ellipse((_s(x - 4), _s(y - 4), _s(x + 4), _s(y + 4)), fill=(*dot_fill, 255), outline=(*dot_ring, 255), width=_s(2))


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
    cell_radius: float = 3.0,
) -> None:
    """Render an authentic GitHub-style 7-row contribution heatmap covering active span or full year."""
    parsed_dates: list[date] = []
    for ds in daily_counts:
        try:
            parsed_dates.append(date.fromisoformat(ds))
        except ValueError:
            continue

    if parsed_dates:
        min_d, max_d = min(parsed_dates), max(parsed_dates)
        # Smart windowing: if >= 85% of active days fall within the latest 28 weeks,
        # zoom to a dense 30-week window so historical single-day outliers don't leave
        # the left half of the heatmap pale grey.
        recent_cutoff = max_d - timedelta(days=28 * 7)
        recent_days = [d for d in parsed_dates if d >= recent_cutoff]
        if len(recent_days) >= max(5, int(len(parsed_dates) * 0.85)):
            n_weeks = 30
        else:
            span_days = (max_d - min_d).days
            n_weeks = 52 if span_days > 245 else 36
        # Align end to the Sunday of max_d's week so grid stays rectangular
        end_d = max_d + timedelta(days=(6 - max_d.weekday()))
        start_d = end_d - timedelta(days=n_weeks * 7 - 1)
    else:
        n_weeks = 30
        end_d = date(year, 12, 31)
        end_d = end_d + timedelta(days=(6 - end_d.weekday()))
        start_d = end_d - timedelta(days=n_weeks * 7 - 1)

    left_lbl_w = 24.0
    top_lbl_h = 22.0
    bot_leg_h = 22.0
    grid_x = x + left_lbl_w
    grid_y = y + top_lbl_h
    grid_w = max(80.0, w - left_lbl_w)
    grid_h = max(60.0, h - top_lbl_h - bot_leg_h)

    gap = 3.5 if n_weeks <= 36 else 2.5
    cell = min((grid_w - gap * (n_weeks - 1)) / n_weeks, (grid_h - gap * 6) / 7)
    cell = max(4.0, cell)
    actual_grid_w = n_weeks * cell + (n_weeks - 1) * gap
    actual_grid_h = 7 * cell + 6 * gap
    gx0 = grid_x + (grid_w - actual_grid_w) / 2
    gy0 = grid_y + (grid_h - actual_grid_h) / 2

    # Thresholds for 4 non-zero intensity buckets
    nz_vals = sorted(v for v in daily_counts.values() if v > 0)
    if nz_vals:
        q1 = nz_vals[max(0, int(len(nz_vals) * 0.25) - 1)]
        q2 = nz_vals[max(0, int(len(nz_vals) * 0.55) - 1)]
        q3 = nz_vals[max(0, int(len(nz_vals) * 0.82) - 1)]
    else:
        q1, q2, q3 = 1, 3, 6

    # Weekday row labels (Mon, Wed, Fri)
    for row_idx, lbl in ((0, "一"), (2, "三"), (4, "五"), (6, "日")):
        ly = gy0 + row_idx * (cell + gap) + cell / 2
        _text(draw, gx0 - 8, ly, lbl, 10, label_color, style="sans", anchor="rm")

    last_month = -1
    last_label_x = -999.0
    for wk in range(n_weeks):
        wk_start = start_d + timedelta(days=wk * 7)
        cx = gx0 + wk * (cell + gap)
        if wk_start.month != last_month and (cx - last_label_x) >= 44:
            _text(draw, cx, gy0 - 15, f"{wk_start.month}月", 11, label_color, style="sans", bold=True)
            last_month = wk_start.month
            last_label_x = cx

        for dow in range(7):
            cur_d = wk_start + timedelta(days=dow)
            cnt = int(daily_counts.get(cur_d.isoformat(), 0) or 0)
            if cnt <= 0:
                lv = 0
            elif cnt <= q1:
                lv = 1
            elif cnt <= q2:
                lv = 2
            elif cnt <= q3:
                lv = 3
            else:
                lv = 4
            cy = gy0 + dow * (cell + gap)
            col = levels[min(lv, len(levels) - 1)]
            if cell_radius > 0:
                draw.rounded_rectangle(
                    (_s(cx), _s(cy), _s(cx + cell), _s(cy + cell)),
                    radius=_s(min(cell_radius, cell / 3)),
                    fill=(*col, 255),
                )
            else:
                draw.rectangle((_s(cx), _s(cy), _s(cx + cell), _s(cy + cell)), fill=(*col, 255))

    # Legend at bottom-right
    leg_y = gy0 + actual_grid_h + 9
    leg_cell = 11.0
    leg_x = gx0 + actual_grid_w - (len(levels) * (leg_cell + 4) + 22)
    _text(draw, leg_x - 8, leg_y + leg_cell / 2, "低", 11, label_color, style="sans", anchor="rm")
    for idx, col in enumerate(levels):
        lx = leg_x + idx * (leg_cell + 4)
        if cell_radius > 0:
            draw.rounded_rectangle((_s(lx), _s(leg_y), _s(lx + leg_cell), _s(leg_y + leg_cell)), radius=_s(2.5), fill=(*col, 255))
        else:
            draw.rectangle((_s(lx), _s(leg_y), _s(lx + leg_cell), _s(leg_y + leg_cell)), fill=(*col, 255))
    _text(draw, leg_x + len(levels) * (leg_cell + 4) + 6, leg_y + leg_cell / 2, "高", 11, label_color, style="sans", anchor="lm")

    # Left footer summary of date span
    if parsed_dates:
        span_txt = f"{min_d.isoformat()}  至  {max_d.isoformat()}  ·  活跃 {len(parsed_dates)} 天"
    else:
        span_txt = "等待本地活跃日期记录"
    _text(draw, gx0, leg_y + leg_cell / 2, span_txt, 11, label_color, style="sans", anchor="lm")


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
    """Draw a razor-sharp 5-axis capability radar chart using proper alpha compositing."""
    n = len(axes) or 5
    angles = [-math.pi / 2 + i * (2 * math.pi / n) for i in range(n)]

    def _pt(ang: float, r: float) -> tuple[float, float]:
        return cx + math.cos(ang) * r, cy + math.sin(ang) * r

    draw = ImageDraw.Draw(canvas, "RGBA")
    # 4 concentric pentagon rings
    for ring in (0.25, 0.5, 0.75, 1.0):
        ring_pts = [(_s(px), _s(py)) for px, py in (_pt(a, radius * ring) for a in angles)]
        draw.polygon(ring_pts, outline=(*grid_rgb, 180 if ring == 1.0 else 115), width=_s(1.4 if ring == 1.0 else 1.0))

    # Radial spokes
    for a in angles:
        ex, ey = _pt(a, radius)
        draw.line((_s(cx), _s(cy), _s(ex), _s(ey)), fill=(*grid_rgb, 130), width=_s(1))

    # Translucent filled data polygon via dedicated overlay layer (avoids Pillow alpha bug)
    val_pts = [_pt(a, radius * max(0.06, min(1.0, sc / 100.0))) for a, (_, sc) in zip(angles, axes)]
    s_val_pts = [(_s(px), _s(py)) for px, py in val_pts]
    _alpha_overlay(canvas, lambda d: d.polygon(s_val_pts, fill=fill_rgba))

    draw = ImageDraw.Draw(canvas, "RGBA")
    if len(s_val_pts) >= 3:
        draw.line([*s_val_pts, s_val_pts[0]], fill=(*stroke_rgb, 255), width=_s(2.8), joint="curve")
    for px, py in val_pts:
        draw.ellipse((_s(px - 4.5), _s(py - 4.5), _s(px + 4.5), _s(py + 4.5)), fill=(*dot_fill_rgb, 255), outline=(*stroke_rgb, 255), width=_s(2.2))

    # Axis labels + numeric score positioned cleanly outside vertices
    for i, (a, (lbl, sc)) in enumerate(zip(angles, axes)):
        lx, ly = _pt(a, radius + 24)
        if i == 0:
            anchor = "mb"
            ly -= 2
        elif i in (1, 2):
            anchor = "lm"
            lx += 4
        else:
            anchor = "rm"
            lx -= 4
        _text(draw, lx, ly - 8, lbl, 13, label_rgb, style="sans", bold=True, anchor=anchor)
        _text(draw, lx, ly + 10, f"{sc}分", 12, score_rgb, style="mono", bold=True, anchor=anchor)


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
    radius: float = 4.0,
) -> None:
    peak = max(weekdays) if any(weekdays) else 1
    top_y = y + 22
    bot_y = y + h - 22
    step = w / 7
    for i, val in enumerate(weekdays):
        bx1 = x + i * step + 6
        bx2 = x + (i + 1) * step - 6
        bh = max(6, int((bot_y - top_y) * (val / peak))) if val > 0 else 4
        is_pk = val == peak and val > 0
        col = peak_rgb if is_pk else (bar_rgb if val > 0 else empty_rgb)
        if radius > 0:
            draw.rounded_rectangle((_s(bx1), _s(bot_y - bh), _s(bx2), _s(bot_y)), radius=_s(radius), fill=(*col, 255))
        else:
            draw.rectangle((_s(bx1), _s(bot_y - bh), _s(bx2), _s(bot_y)), fill=(*col, 255))
        cx = (bx1 + bx2) / 2
        if is_pk:
            _text(draw, cx, bot_y - bh - 18, str(val), 11, peak_rgb, style="mono", bold=True, anchor="ma")
        _text(draw, cx, bot_y + 8, WEEKDAY_SHORT_ZH[i], 12, peak_rgb if is_pk else label_rgb, style="sans", bold=is_pk, anchor="ma")


def _draw_badge_icon(
    draw: ImageDraw.ImageDraw,
    kind: str,
    cx: float,
    cy: float,
    r: float,
    fg_rgb: tuple[int, int, int],
    bg_rgba: tuple[int, int, int, int],
    *,
    rounded: bool = True,
) -> None:
    if rounded:
        draw.rounded_rectangle((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), radius=_s(r * 0.55), fill=bg_rgba)
    else:
        draw.rectangle((_s(cx - r), _s(cy - r), _s(cx + r), _s(cy + r)), fill=bg_rgba)
    c = (*fg_rgb, 255)
    w = _s(2.1)
    u = r * 0.48
    if kind == "crown":
        pts = [
            (_s(cx - u), _s(cy + u * 0.65)),
            (_s(cx - u), _s(cy - u * 0.45)),
            (_s(cx - u * 0.35), _s(cy + u * 0.1)),
            (_s(cx), _s(cy - u * 0.75)),
            (_s(cx + u * 0.35), _s(cy + u * 0.1)),
            (_s(cx + u), _s(cy - u * 0.45)),
            (_s(cx + u), _s(cy + u * 0.65)),
        ]
        draw.line([*pts, pts[0]], fill=c, width=w, joint="curve")
    elif kind == "bolt":
        pts = [
            (_s(cx + u * 0.15), _s(cy - u)),
            (_s(cx - u * 0.65), _s(cy + u * 0.1)),
            (_s(cx + u * 0.05), _s(cy + u * 0.1)),
            (_s(cx - u * 0.2), _s(cy + u)),
            (_s(cx + u * 0.65), _s(cy - u * 0.15)),
            (_s(cx - u * 0.05), _s(cy - u * 0.15)),
        ]
        draw.polygon(pts, fill=c)
    elif kind == "flame":
        pts = [
            (_s(cx), _s(cy - u)),
            (_s(cx + u * 0.75), _s(cy + u * 0.15)),
            (_s(cx + u * 0.35), _s(cy + u * 0.9)),
            (_s(cx - u * 0.35), _s(cy + u * 0.9)),
            (_s(cx - u * 0.75), _s(cy + u * 0.15)),
        ]
        draw.polygon(pts, outline=c, width=w)
        draw.ellipse((_s(cx - u * 0.28), _s(cy + u * 0.08), _s(cx + u * 0.28), _s(cy + u * 0.68)), fill=c)
    elif kind == "gear":
        draw.ellipse((_s(cx - u * 0.75), _s(cy - u * 0.75), _s(cx + u * 0.75), _s(cy + u * 0.75)), outline=c, width=w)
        draw.ellipse((_s(cx - u * 0.28), _s(cy - u * 0.28), _s(cx + u * 0.28), _s(cy + u * 0.28)), fill=c)
        for deg in range(0, 360, 60):
            rad = math.radians(deg)
            draw.line(
                (_s(cx + math.cos(rad) * u * 0.72), _s(cy + math.sin(rad) * u * 0.72), _s(cx + math.cos(rad) * u * 1.05), _s(cy + math.sin(rad) * u * 1.05)),
                fill=c,
                width=w,
            )
    elif kind == "clock":
        draw.ellipse((_s(cx - u * 0.85), _s(cy - u * 0.85), _s(cx + u * 0.85), _s(cy + u * 0.85)), outline=c, width=w)
        draw.line((_s(cx), _s(cy), _s(cx), _s(cy - u * 0.5)), fill=c, width=w)
        draw.line((_s(cx), _s(cy), _s(cx + u * 0.45), _s(cy + u * 0.2)), fill=c, width=w)
    else:  # shield
        pts = [
            (_s(cx), _s(cy - u * 0.9)),
            (_s(cx + u * 0.8), _s(cy - u * 0.5)),
            (_s(cx + u * 0.65), _s(cy + u * 0.35)),
            (_s(cx), _s(cy + u * 0.95)),
            (_s(cx - u * 0.65), _s(cy + u * 0.35)),
            (_s(cx - u * 0.8), _s(cy - u * 0.5)),
        ]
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
    font_size: int = 13,
    pill_h: float = 32.0,
    radius: float = 16.0,
    gap_x: float = 10.0,
    gap_y: float = 10.0,
    max_rows: int = 2,
) -> float:
    """Draw auto-wrapping tag pills cleanly inside max_w, returning the bottom Y."""
    cx, cy = float(x), float(y)
    row = 0
    for idx, tag in enumerate(tags):
        pw = min(max_w, _text_w(tag, font_size, style="sans", bold=True) + 26.0)
        if cx > x and cx + pw > x + max_w:
            row += 1
            if row >= max_rows:
                break
            cx = float(x)
            cy += pill_h + gap_y
        bg_rgba, fg_rgb, border_rgba = palette[idx % len(palette)]
        if radius > 0:
            draw.rounded_rectangle(
                (_s(cx), _s(cy), _s(cx + pw), _s(cy + pill_h)),
                radius=_s(radius),
                fill=bg_rgba,
                outline=border_rgba,
                width=_s(1) if border_rgba else 0,
            )
        else:
            draw.rectangle(
                (_s(cx), _s(cy), _s(cx + pw), _s(cy + pill_h)),
                fill=bg_rgba,
                outline=border_rgba,
                width=_s(1) if border_rgba else 0,
            )
        _text(draw, cx + pw / 2, cy + pill_h / 2, _fit(tag, font_size, pw - 14, bold=True), font_size, fg_rgb, style="sans", bold=True, anchor="mm")
        cx += pw + gap_x
    return cy + pill_h


# ======================================================================
# STYLE 1: Editorial — 瑞士印艺典藏画报（黑金包豪斯主视觉 + 高密度印艺网格）
# ======================================================================
ED_PAPER = (244, 240, 232)
ED_PANEL = (238, 233, 223, 235)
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


def _ed_base(data: Mapping[str, Any], page: int, section_tag: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    canvas = _load_bg("gflow_ed_paper_bg.jpg", ED_PAPER, veil_rgba=(244, 240, 232, 72))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 62
    base._draw_crop_marks(draw, ED_FAINT)

    for ry in range(126, 1244, 48):
        tick_len = 10 if (ry - 126) % 192 == 0 else 5
        draw.line((_s(22), _s(ry), _s(22 + tick_len), _s(ry)), fill=(*ED_FAINT, 130), width=_s(1))

    draw.line((_s(m), _s(50), _s(W - m), _s(50)), fill=(*ED_INK, 255), width=_s(3))
    _text(draw, m, 62, "智能体年鉴", 17, ED_INK, style="serif", bold=True)
    _text(draw, W / 2 - 26, 62, f"{data['year']} 年度档案 · {section_tag}", 14, ED_MUTED, style="sans", bold=True, anchor="ma")
    for i, col in enumerate((ED_INK, ED_VERMILION, ED_COBALT, ED_FOREST, ED_OCHRE)):
        sx = W - m - 172 + i * 14
        draw.rectangle((_s(sx), _s(66), _s(sx + 9), _s(75)), fill=(*col, 255))
    _text(draw, W - m, 62, f"第 {page:02d}/04 联", 14, ED_VERMILION, style="sans", bold=True, anchor="ra")
    draw.line((_s(m), _s(92), _s(W - m), _s(92)), fill=(*ED_RULE, 255), width=_s(1))
    return canvas, draw


def _ed_footer(draw: ImageDraw.ImageDraw, next_hint: str) -> None:
    m = 62
    draw.line((_s(m), _s(1268), _s(W - m), _s(1268)), fill=(*ED_INK, 255), width=_s(2))
    _text(draw, m, 1286, "本地只读解析 · 零云端上传 · 瑞士印艺典藏版", 13, ED_MUTED, style="sans")
    _text(draw, W - m, 1286, next_hint, 13, ED_INK, style="sans", bold=True, anchor="ra")


def _ed_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 1, "封面总览")
    m = 62
    uw = W - 2 * m

    # Bold Full-Width Obsidian Bauhaus Hero Panel (y=108..542)
    _paste_cover_panel(
        canvas,
        "scene_editorial_hero.jpg",
        (m, 108, W - m, 542),
        radius=0,
        fallback_rgb=ED_OBSIDIAN,
        left_scrim_rgb=ED_OBSIDIAN,
        left_scrim_alpha=155,
        shadow=True,
        border_rgba=(*ED_INK, 255),
    )
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Hero Left Content (high contrast cream/vermilion on obsidian)
    draw.rectangle((_s(m + 34), _s(138), _s(m + 204), _s(168)), fill=(*ED_VERMILION, 255))
    _text(draw, m + 119, 153, f"卷一 · {data['year']} 年度封面", 13, ED_CREAM, style="sans", bold=True, anchor="mm")
    draw.rectangle((_s(m + 216), _s(138), _s(m + 344), _s(168)), fill=(44, 44, 40, 240), outline=(*ED_OCHRE, 210), width=_s(1))
    _text(draw, m + 280, 153, f"评级 {data['rank_code']} · 缓存 {data['cache_pct']}%", 12, ED_OCHRE, style="sans", bold=True, anchor="mm")

    _text(draw, m + 34, 186, "多智能体年度档案。", 46, ED_CREAM, style="serif", bold=True)
    _text(draw, m + 34, 246, "全年累计处理词元（Token）", 14, (194, 188, 178), style="sans", bold=True)
    _text(draw, m + 32, 268, _fmt(data["tokens"]), 116, ED_CREAM, style="display", bold=True)
    _text(draw, m + 34, 400, f"精确记录 {data['tokens']:,} 词元  ·  覆盖 {data['agent_count']} 个本地智能体", 15, (230, 146, 118), style="sans", bold=True)

    # Bottom Analogy Strip inside Hero
    draw.rectangle((_s(m), _s(472), _s(W - m), _s(542)), fill=(16, 16, 14, 235))
    draw.line((_s(m), _s(472), _s(W - m), _s(472)), fill=(*ED_VERMILION, 200), width=_s(2))
    _text(draw, m + 34, 496, "年度规模换算", 12, ED_OCHRE, style="sans", bold=True)
    _text(draw, m + 144, 494, _fit(data["analogy_line"], 16, uw - 180, bold=True), 16, ED_CREAM, style="sans", bold=True)

    # 3x2 High-Density Swiss Editorial Metric Grid (y=560..956)
    cells = [
        ("总会话数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次深度对话", ED_VERMILION),
        ("消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条问答往返", ED_INK),
        ("工具调用", f"{data['tool_calls']:,}", f"场均 {data['tools_per_session']:.1f} 次自动执行", ED_COBALT),
        ("活跃天数", f"{data['active_days']:,} 天", f"最长连续协作 {data['longest_streak'] or data['active_days']} 天", ED_FOREST),
        ("单日峰值", f"{data['max_daily']:,} 次", f"爆发日期 {data['busiest_date'] or '—'}", ED_OCHRE),
        ("主力搭档", _fit(data["top_agent"], 30, 265, bold=True), f"承担 {data['top_agent_pct']}% 会话 · 高峰 {data['peak_hour']:02d}:00", ED_VERMILION),
    ]
    cw = (uw - 24) / 3
    ch = 186
    for idx, (lbl, val, sub, col) in enumerate(cells):
        r, c = divmod(idx, 3)
        x1 = m + c * (cw + 12)
        y1 = 562 + r * (ch + 14)
        draw.rectangle((_s(x1), _s(y1), _s(x1 + cw), _s(y1 + ch)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
        draw.rectangle((_s(x1), _s(y1), _s(x1 + cw), _s(y1 + 5)), fill=(*col, 255))
        _text(draw, x1 + 20, y1 + 20, f"0{idx + 1}  {lbl}", 13, ED_MUTED, style="sans", bold=True)
        vsz = 34 if idx == 5 else (44 if len(val) >= 7 else 50)
        _text(draw, x1 + 20, y1 + 56, val, vsz, ED_INK if idx in (0, 1) else col, style="display" if idx != 5 else "sans", bold=True)
        draw.line((_s(x1 + 20), _s(y1 + 138), _s(x1 + cw - 20), _s(y1 + 138)), fill=(*ED_RULE, 200), width=_s(1))
        _text(draw, x1 + 20, y1 + 150, _fit(sub, 13, cw - 40), 13, ED_MUTED, style="sans")

    # Persona Tag Ribbon + Swiss Risograph Stamp (y=976..1112)
    draw.rectangle((_s(m), _s(976), _s(W - m), _s(1112)), fill=(248, 245, 238, 235), outline=(*ED_INK, 220), width=_s(1.5))
    _paste_asset(canvas, "motif_swiss_editorial.jpg", W - m - 126, 984, 114, 114, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 22, 992, "年度画像关键词", 13, ED_VERMILION, style="sans", bold=True)
    _text(draw, m + 154, 992, f"·  {data['personality']}", 13, ED_INK, style="sans", bold=True)
    tag_palette = [
        ((246, 226, 219, 255), ED_VERMILION, (*ED_VERMILION, 200)),
        ((224, 234, 248, 255), ED_COBALT, (*ED_COBALT, 200)),
        ((222, 239, 231, 255), ED_FOREST, (*ED_FOREST, 200)),
        ((244, 236, 218, 255), ED_OCHRE, (*ED_OCHRE, 200)),
        ((236, 232, 224, 255), ED_INK, (*ED_INK, 180)),
        ((246, 226, 219, 255), ED_VERMILION, (*ED_VERMILION, 200)),
    ]
    _draw_tag_pills(draw, m + 22, 1022, uw - 164, data["tags"], tag_palette, font_size=13, pill_h=30, radius=0, gap_x=8, gap_y=8, max_rows=2)
    _text(draw, m + 22, 1072, _fit(data["headline"], 13, uw - 164), 13, ED_MUTED, style="sans")

    # 4-Chapter Story Index Strip (y=1132..1250)
    draw.line((_s(m), _s(1134), _s(W - m), _s(1134)), fill=(*ED_INK, 255), width=_s(2))
    _text(draw, m, 1148, "本期四联目录索引", 13, ED_MUTED, style="sans", bold=True)
    chapters = [
        ("01", "封面总览", f"{_fmt(data['tokens'])} 词元", True),
        ("02", "阵营兵器", f"{data['agent_count']} 平台 / 6 工具", False),
        ("03", "节奏效率", f"热力图 / {data['peak_hour']:02d}时", False),
        ("04", "年度收官", f"{data['rank_code']} 雷达 / 6 徽章", False),
    ]
    idx_w = uw / 4
    for i, (num, title, desc, active) in enumerate(chapters):
        cx = m + i * idx_w
        cy = 1184
        bg_c = ED_VERMILION if active else ED_RULE
        fg_c = ED_CREAM if active else ED_INK
        draw.rectangle((_s(cx), _s(cy), _s(cx + 34), _s(cy + 28)), fill=(*bg_c, 255))
        _text(draw, cx + 17, cy + 14, num, 13, fg_c, style="mono", bold=True, anchor="mm")
        _text(draw, cx + 44, cy + 1, title, 15, ED_INK if active else ED_MUTED, style="sans", bold=True)
        _text(draw, cx + 44, cy + 25, desc, 12, ED_FAINT, style="sans")

    _ed_footer(draw, "下一页 → 02 阵营与兵器")
    return canvas


def _ed_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 2, "阵营与兵器")
    m = 62
    uw = W - 2 * m
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    top_tok = _fmt(agents[0]["tokens"]) if agents else "0"

    # Dark Top-Agent Hero Spotlight Banner (y=108..326)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle((_s(m), _s(108), _s(W - m), _s(326)), fill=(*ED_OBSIDIAN, 255))
    draw.rectangle((_s(m), _s(108), _s(m + 8), _s(326)), fill=(*ED_VERMILION, 255))
    # Crisp circular share ring on left inside Hero
    dcx, dcy = m + 114, 217
    cols = [ED_VERMILION, ED_OCHRE, ED_COBALT, ED_FOREST, (148, 142, 132)]
    slices = [(a["sessions"], cols[i % len(cols)]) for i, a in enumerate(agents[:5])] or [(1, ED_VERMILION)]
    base._draw_donut(draw, dcx, dcy, 74, 48, slices, ED_OBSIDIAN, gap_deg=3.0)
    _text(draw, dcx, dcy - 8, f"{data['top_agent_pct']}%", 26, ED_CREAM, style="display", bold=True, anchor="mm")
    _text(draw, dcx, dcy + 18, "主力占比", 11, (180, 174, 164), style="sans", anchor="mm")

    _text(draw, m + 216, 132, "卷二 · 年度王牌搭档与工具矩阵", 13, ED_OCHRE, style="sans", bold=True)
    _text(draw, m + 216, 160, _fit(data["top_agent"], 44, 470, bold=True), 44, ED_CREAM, style="sans", bold=True)
    _text(draw, m + 216, 224, f"累计协作 {agents[0]['sessions']:,} 次会话 · 消耗 {top_tok} 词元" if agents else "等待首次扫描记录", 16, (226, 152, 128), style="sans", bold=True)
    _text(draw, m + 216, 260, f"共接入 {data['agent_count']} 个本地智能体  ·  总计 {data['tool_calls']:,} 次工具执行", 14, (176, 170, 160), style="sans")

    # Small framed risograph motif on right of banner
    draw.rectangle((_s(W - m - 202), _s(124), _s(W - m - 18), _s(310)), fill=(*ED_PAPER, 255))
    _paste_asset(canvas, "motif_swiss_agents.jpg", W - m - 196, 130, 172, 172, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # 5-Platform Distribution Table (y=344..720)
    _text(draw, m, 344, "全平台协作排行榜", 16, ED_INK, style="sans", bold=True)
    _text(draw, W - m, 346, "会话占比  /  消息数  /  工具调用  /  词元总量", 12, ED_MUTED, style="sans", anchor="ra")
    draw.line((_s(m), _s(374), _s(W - m), _s(374)), fill=(*ED_INK, 255), width=_s(2))

    max_s = max((a["sessions"] for a in agents), default=1) or 1
    bar_cols = [ED_VERMILION, ED_INK, ED_COBALT, ED_FOREST, ED_OCHRE]
    for i, item in enumerate(agents[:5]):
        y = 390 + i * 64
        col = bar_cols[i % len(bar_cols)]
        pct = int(round(100 * item["sessions"] / tot_s))
        draw.rectangle((_s(m), _s(y + 4), _s(m + 26), _s(y + 28)), fill=(*col, 255))
        _text(draw, m + 13, y + 16, f"{i + 1}", 13, ED_CREAM, style="mono", bold=True, anchor="mm")
        _text(draw, m + 36, y + 1, _fit(item["agent"], 19, 196, bold=True), 19, ED_INK, style="sans", bold=True)
        _text(draw, m + 36, y + 28, f"{item['messages']:,} 条消息", 12, ED_FAINT, style="sans")

        bx1, bx2 = 304, 594
        bw = max(12, int((bx2 - bx1) * item["sessions"] / max_s))
        draw.rectangle((_s(bx1), _s(y + 10), _s(bx2), _s(y + 24)), fill=(224, 218, 208, 240))
        draw.rectangle((_s(bx1), _s(y + 10), _s(bx1 + bw), _s(y + 24)), fill=(*col, 255))

        tool_s = _fmt(item["tools"]) if item["tools"] >= 10_000 else f"{item['tools']:,}"
        _text(draw, 756, y + 6, f"{item['sessions']:,}次 ({pct}%)", 14, ED_INK, style="sans", bold=True, anchor="ra")
        _text(draw, 886, y + 6, f"{tool_s} 工具", 13, ED_MUTED, style="sans", anchor="ra")
        _text(draw, W - m, y + 6, _fmt(item["tokens"]), 15, col, style="mono", bold=True, anchor="ra")
        if i < len(agents[:5]) - 1:
            draw.line((_s(m), _s(y + 54), _s(W - m), _s(y + 54)), fill=(*ED_RULE, 200), width=_s(1))
    if not agents:
        _text(draw, W / 2, 520, "暂无平台会话记录", 18, ED_FAINT, style="sans", anchor="mm")

    # Mid Split: Left Top 6 Models Matrix | Right Topic DNA Bars (y=732..978)
    mid_y = 732
    left_w = 468
    rx = m + left_w + 20
    right_w = uw - left_w - 20

    draw.rectangle((_s(m), _s(mid_y), _s(m + left_w), _s(978)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, m + 20, mid_y + 16, "高频模型底座（前 6）", 15, ED_INK, style="sans", bold=True)
    mods = data["top_models"][:6]
    if mods:
        for i, mod in enumerate(mods):
            r, c = divmod(i, 2)
            mx = m + 20 + c * 218
            my = mid_y + 56 + r * 58
            is_top = i == 0
            bcol = ED_VERMILION if is_top else ED_INK
            bg_c = (248, 229, 222, 255) if is_top else (250, 247, 241, 255)
            draw.rectangle((_s(mx), _s(my), _s(mx + 208), _s(my + 44)), fill=bg_c, outline=(*bcol, 210), width=_s(1))
            _text(draw, mx + 10, my + 6, f"#{i + 1}", 11, bcol, style="mono", bold=True)
            _text(draw, mx + 36, my + 12, _fit(mod, 13, 162, style="mono", bold=True), 13, ED_INK if not is_top else ED_VERMILION, style="mono", bold=True)
    else:
        _text(draw, m + 20, mid_y + 90, "暂无模型元数据", 14, ED_FAINT, style="sans")

    draw.rectangle((_s(rx), _s(mid_y), _s(W - m), _s(978)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, rx + 20, mid_y + 16, "协作场景 DNA 分布", 15, ED_INK, style="sans", bold=True)
    topics = data["topics"][:5]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    tp_cols = [ED_COBALT, ED_VERMILION, ED_FOREST, ED_OCHRE, ED_INK]
    for i, (t_lbl, t_cnt) in enumerate(topics):
        ty = mid_y + 56 + i * 36
        col = tp_cols[i % len(tp_cols)]
        pct = int(round(100 * t_cnt / tot_tp))
        _text(draw, rx + 20, ty, _fit(t_lbl, 14, 110, bold=True), 14, ED_INK, style="sans", bold=True)
        bx1, bx2 = rx + 136, W - m - 96
        bw = max(8, int((bx2 - bx1) * t_cnt / max_tp))
        draw.rectangle((_s(bx1), _s(ty + 4), _s(bx2), _s(ty + 17)), fill=(224, 218, 208, 240))
        draw.rectangle((_s(bx1), _s(ty + 4), _s(bx1 + bw), _s(ty + 17)), fill=(*col, 255))
        _text(draw, W - m - 20, ty + 1, f"{pct}% ({t_cnt})", 12, col, style="mono", bold=True, anchor="ra")
    if not topics:
        _text(draw, rx + 20, mid_y + 90, "暂无主题分类记录", 14, ED_FAINT, style="sans")

    # Bottom Full-Width Tool Armory Card (y=996..1250)
    draw.rectangle((_s(m), _s(996), _s(W - m), _s(1250)), fill=(248, 245, 238, 240), outline=(*ED_INK, 235), width=_s(1.5))
    _paste_asset(canvas, "gflow_ed_arsenal_print.jpg", W - m - 210, 1044, 190, 186, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 22, 1012, "高频工具兵器库（前 6）", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 22, 1014, f"累计触发 {data['tool_calls']:,} 次  ·  场均 {data['tools_per_session']:.1f} 次/会话", 13, ED_FOREST, style="sans", bold=True, anchor="ra")
    draw.line((_s(m + 22), _s(1042), _s(W - m - 22), _s(1042)), fill=(*ED_RULE, 220), width=_s(1))

    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    tool_cols = [ED_VERMILION, ED_COBALT, ED_FOREST, ED_OCHRE, ED_INK, ED_COBALT]
    for i, (tname, tcnt) in enumerate(tools):
        r, c = divmod(i, 2)
        tx = m + 22 + c * 362
        ty = 1058 + r * 62
        col = tool_cols[i % len(tool_cols)]
        _text(draw, tx, ty, _fit(tname, 14, 210, style="mono", bold=True), 14, ED_INK, style="mono", bold=True)
        _text(draw, tx + 340, ty + 1, f"{tcnt:,} 次", 13, col, style="sans", bold=True, anchor="ra")
        bw = max(10, int(340 * tcnt / max_t))
        draw.rectangle((_s(tx), _s(ty + 26), _s(tx + 340), _s(ty + 36)), fill=(224, 218, 208, 240))
        draw.rectangle((_s(tx), _s(ty + 26), _s(tx + bw), _s(ty + 36)), fill=(*col, 255))
    if not tools:
        _text(draw, m + 22, 1120, "暂无工具调用记录", 15, ED_FAINT, style="sans")

    _ed_footer(draw, "下一页 → 03 节奏与效率")
    return canvas


def _ed_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 3, "节奏与效率")
    m = 62
    uw = W - 2 * m
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Top Dark Focus Timezone & Circadian Hero Band (y=108..312)
    draw.rectangle((_s(m), _s(108), _s(W - m), _s(312)), fill=(*ED_OBSIDIAN, 255))
    draw.rectangle((_s(m), _s(108), _s(m + 8), _s(312)), fill=(*ED_COBALT, 255))

    _text(draw, m + 30, 128, "卷三 · 个人专注时区与活跃热力", 13, ED_OCHRE, style="sans", bold=True)
    _text(draw, m + 28, 152, f"{data['peak_hour']:02d}:00", 78, ED_CREAM, style="display", bold=True)
    _text(draw, m + 30, 248, f"最常发力：{data['peak_weekday_zh']}  ·  最长连击 {data['longest_streak'] or data['active_days']} 天", 14, (206, 200, 190), style="sans", bold=True)
    _text(draw, m + 30, 276, f"最忙一日：{data['busiest_date'] or '—'}（单日 {data['max_daily']:,} 次对话）", 13, ED_VERMILION, style="sans", bold=True)

    # Middle: Day / Evening / Night 3-segment breakdown
    cx_mid = m + 372
    draw.line((_s(cx_mid - 20), _s(128), _s(cx_mid - 20), _s(292)), fill=(62, 60, 56, 255), width=_s(1))
    _text(draw, cx_mid, 130, "昼夜精力分配", 14, ED_CREAM, style="sans", bold=True)
    circ_cols = [ED_OCHRE, ED_VERMILION, ED_COBALT]
    for i, (clbl, ccnt, cpct) in enumerate(data["circadian"]):
        cy = 166 + i * 42
        col = circ_cols[i]
        _text(draw, cx_mid, cy, clbl, 13, (200, 194, 184), style="sans")
        _text(draw, cx_mid + 340, cy, f"{cpct}% ({ccnt:,})", 13, col, style="mono", bold=True, anchor="ra")
        bw = max(6, int(340 * cpct / 100)) if cpct > 0 else 4
        draw.rectangle((_s(cx_mid), _s(cy + 21), _s(cx_mid + 340), _s(cy + 28)), fill=(52, 50, 46, 255))
        draw.rectangle((_s(cx_mid), _s(cy + 21), _s(cx_mid + bw), _s(cy + 28)), fill=(*col, 255))

    # Right dial art box
    draw.rectangle((_s(W - m - 190), _s(124), _s(W - m - 18), _s(296)), fill=(*ED_PAPER, 255))
    _paste_asset(canvas, "motif_swiss_rhythm.jpg", W - m - 184, 130, 160, 160, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # GitHub-Style Annual Activity Heatmap (y=328..568)
    draw.rectangle((_s(m), _s(328), _s(W - m), _s(568)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, m + 20, 344, "年度每日协作热力图", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 20, 346, f"全年活跃 {data['active_days']} 天 · 日均 {data['sessions_per_day']:.1f} 次会话", 13, ED_VERMILION, style="sans", bold=True, anchor="ra")
    ed_heat = [(224, 218, 208), (242, 188, 166), (232, 136, 102), (217, 74, 39), (146, 36, 18)]
    _draw_annual_heatmap(draw, m + 20, 376, uw - 40, 178, data["daily_counts"], data["year"], ed_heat, ED_MUTED, cell_radius=2.0)

    # Mid Split: Left 12-Month Trend | Right Mon-Sun Weekday Bars (y=584..840)
    lw = 602
    rx = m + lw + 18
    rw = uw - lw - 18
    draw.rectangle((_s(m), _s(584), _s(m + lw), _s(840)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, m + 20, 600, "12 个月活跃走势", 15, ED_INK, style="sans", bold=True)
    _text(draw, m + lw - 20, 602, f"{peak_m}月峰值 {mpeak}次", 13, ED_VERMILION, style="sans", bold=True, anchor="ra")
    mx1, mx2 = m + 20, m + lw - 20
    mtop, mbot = 656, 800
    mstep = (mx2 - mx1) / 12
    pts: list[tuple[float, float]] = []
    for i, v in enumerate(mvals):
        cx1 = mx1 + i * mstep + 6
        cx2 = mx1 + (i + 1) * mstep - 6
        bh = max(6, int((mbot - mtop) * (v / mpeak))) if v > 0 else 3
        is_pk = v == mpeak and v > 0
        col = ED_VERMILION if is_pk else (ED_INK if v > 0 else ED_RULE)
        draw.rectangle((_s(cx1), _s(mbot - bh), _s(cx2), _s(mbot)), fill=(*col, 240))
        pts.append(((cx1 + cx2) / 2, mbot - bh - 7))
        if is_pk:
            _text(draw, (cx1 + cx2) / 2, mbot - bh - 24, str(v), 11, ED_VERMILION, style="mono", bold=True, anchor="ma")
        _text(draw, (cx1 + cx2) / 2, mbot + 10, f"{i + 1}月", 11, ED_INK if is_pk else ED_MUTED, style="sans", bold=is_pk, anchor="ma")
    _draw_trend_overlay(draw, pts, ED_COBALT, ED_PAPER, ED_COBALT)

    draw.rectangle((_s(rx), _s(584), _s(W - m), _s(840)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, rx + 20, 600, "星期偏好分布", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 20, 602, f"最忙：{data['peak_weekday_zh']}", 12, ED_COBALT, style="sans", bold=True, anchor="ra")
    _draw_weekday_bars(draw, rx + 16, 638, rw - 32, 184, data["weekdays"], peak_rgb=ED_COBALT, bar_rgb=ED_INK, empty_rgb=ED_RULE, label_rgb=ED_MUTED, radius=0)

    # 24-Hour Circadian Strip (y=856..1034)
    draw.rectangle((_s(m), _s(856), _s(W - m), _s(1034)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, m + 20, 870, "24 小时昼夜波形", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 20, 872, f"高峰时段 {data['peak_hour']:02d}:00  ·  灰色带为深夜/晚间", 12, ED_MUTED, style="sans", anchor="ra")
    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    hx1, hx2 = m + 20, W - m - 20
    htop, hbot = 906, 998
    hstep = (hx2 - hx1) / 24
    draw.rectangle((_s(hx1), _s(htop), _s(hx1 + 6 * hstep), _s(hbot)), fill=(228, 224, 216, 255))
    draw.rectangle((_s(hx1 + 19 * hstep), _s(htop), _s(hx2), _s(hbot)), fill=(228, 224, 216, 255))
    for hi, hv in enumerate(hvals):
        bx1 = hx1 + hi * hstep + 3
        bx2 = hx1 + (hi + 1) * hstep - 3
        bh = max(4, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 3
        col = ED_COBALT if hi == data["peak_hour"] else (ED_INK if hv > 0 else ED_RULE)
        draw.rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), fill=(*col, 245))
    for mh in (0, 3, 6, 9, 12, 15, 18, 21, 23):
        _text(draw, hx1 + (mh + 0.5) * hstep, hbot + 8, f"{mh:02d}时", 11, ED_MUTED, style="sans", anchor="ma")

    # Token Composition & Cache Savings Card (y=1050..1250)
    draw.rectangle((_s(m), _s(1050), _s(W - m), _s(1250)), fill=(248, 245, 238, 240), outline=(*ED_INK, 235), width=_s(1.5))
    _text(draw, m + 22, 1066, "词元构成与缓存节流", 15, ED_INK, style="sans", bold=True)
    _text(draw, W - m - 22, 1066, f"缓存命中率 {data['cache_pct']}% · 累计节省 {_fmt(data['cached_tokens'])} 词元", 14, ED_VERMILION, style="sans", bold=True, anchor="ra")
    parts = [
        ("原始输入", data["input_tokens"], ED_INK),
        ("缓存命中", data["cached_tokens"], ED_VERMILION),
        ("模型输出", data["output_tokens"], ED_COBALT),
        ("深度推理", data["reasoning_tokens"], ED_FOREST),
    ]
    _draw_segmented_bar(draw, m + 22, 1104, uw - 44, 26, parts, radius=0, gap=2.5)
    seg_w = (uw - 44) / 4
    for i, (lbl, val, col) in enumerate(parts):
        sx = m + 22 + i * seg_w
        pct = int(round(100 * val / data["tok_sum"]))
        draw.rectangle((_s(sx), _s(1152), _s(sx + 10), _s(1162)), fill=(*col, 255))
        _text(draw, sx + 18, 1148, f"{lbl} · {pct}%", 13, ED_MUTED, style="sans", bold=True)
        _text(draw, sx, 1178, _fmt(val), 28, col, style="display", bold=True)

    _ed_footer(draw, "下一页 → 04 典藏封底")
    return canvas


def _ed_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _ed_base(data, 4, "典藏封底")
    m = 62
    uw = W - 2 * m

    # Top Dark Persona & SSS Rank Hero Banner (y=108..366)
    _paste_cover_panel(
        canvas,
        "scene_editorial_hero.jpg",
        (m, 108, W - m, 366),
        radius=0,
        fallback_rgb=ED_OBSIDIAN,
        left_scrim_rgb=ED_OBSIDIAN,
        left_scrim_alpha=185,
        shadow=True,
        border_rgba=(*ED_INK, 255),
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle((_s(m + 30), _s(134), _s(m + 184), _s(162)), fill=(*ED_VERMILION, 255))
    _text(draw, m + 107, 148, f"卷四 · {data['year']} 年度人格", 12, ED_CREAM, style="sans", bold=True, anchor="mm")
    _text(draw, m + 30, 178, _fit(data["personality"], 48, 600, style="serif", bold=True), 48, ED_CREAM, style="serif", bold=True)
    _text(draw, m + 30, 246, _fit(data["headline"], 15, 620), 15, (206, 200, 190), style="sans")
    _text(draw, m + 30, 290, _fit(data["analogy_line"], 14, 620, bold=True), 14, ED_OCHRE, style="sans", bold=True)
    _text(draw, m + 30, 322, f"{data['sessions']:,} 会话 · {data['messages']:,} 消息 · {data['tool_calls']:,} 工具 · {data['active_days']} 活跃日", 13, (176, 170, 160), style="sans")

    # Right Rank Stamp Box inside Hero
    rx_box = W - m - 226
    draw.rectangle((_s(rx_box), _s(132), _s(W - m - 26), _s(342)), fill=(18, 18, 16, 235), outline=(*ED_OCHRE, 240), width=_s(2))
    _text(draw, rx_box + 100, 152, "综合战力评级", 12, ED_OCHRE, style="sans", bold=True, anchor="ma")
    _text(draw, rx_box + 100, 224, data["rank_code"], 76, ED_VERMILION, style="display", bold=True, anchor="mm")
    draw.line((_s(rx_box + 22), _s(272), _s(W - m - 48), _s(272)), fill=(*ED_OCHRE, 140), width=_s(1))
    _text(draw, rx_box + 100, 286, data["rank_title"], 14, ED_CREAM, style="sans", bold=True, anchor="ma")
    _text(draw, rx_box + 100, 314, f"五维均分 {data['radar_avg']}/100", 12, (186, 180, 170), style="mono", anchor="ma")

    # Mid Split: Left 5-Axis Radar Chart | Right 2x3 6-Badge Achievement Wall (y=384..892)
    lw = 420
    rx = m + lw + 18
    rw = uw - lw - 18

    draw.rectangle((_s(m), _s(384), _s(m + lw), _s(892)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, m + 20, 402, "五维能力雷达", 16, ED_INK, style="sans", bold=True)
    _text(draw, m + lw - 20, 404, f"均分 {data['radar_avg']}", 13, ED_VERMILION, style="mono", bold=True, anchor="ra")
    _draw_radar_chart(
        canvas,
        m + lw / 2,
        620,
        118,
        data["radar_axes"],
        stroke_rgb=ED_VERMILION,
        fill_rgba=(*ED_VERMILION, 58),
        grid_rgb=ED_FAINT,
        label_rgb=ED_INK,
        score_rgb=ED_COBALT,
        dot_fill_rgb=ED_PAPER,
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + lw / 2, 856, "基于本机真实会话、缓存与工具密度计算", 11, ED_FAINT, style="sans", anchor="ma")

    # Right: 6 Achievement Badges Wall (2 cols x 3 rows)
    draw.rectangle((_s(rx), _s(384), _s(W - m), _s(892)), fill=ED_PANEL, outline=(*ED_RULE, 255), width=_s(1))
    _text(draw, rx + 20, 402, "年度成就徽章墙（6 枚解锁）", 16, ED_INK, style="sans", bold=True)
    badge_cols = [ED_VERMILION, ED_COBALT, ED_OCHRE, ED_FOREST, ED_VERMILION, ED_INK]
    bw = (rw - 52) / 2
    bh = 132
    for i, (kind, btitle, bsub) in enumerate(data["badges"]):
        r, c = divmod(i, 2)
        bx = rx + 20 + c * (bw + 12)
        by = 444 + r * (bh + 14)
        col = badge_cols[i % len(badge_cols)]
        draw.rectangle((_s(bx), _s(by), _s(bx + bw), _s(by + bh)), fill=(250, 247, 241, 255), outline=(*ED_RULE, 255), width=_s(1))
        draw.rectangle((_s(bx), _s(by), _s(bx + 4), _s(by + bh)), fill=(*col, 255))
        _draw_badge_icon(draw, kind, bx + 34, by + 38, 19, col, (240, 235, 226, 255), rounded=False)
        _text(draw, bx + 64, by + 22, f"0{i + 1}", 11, col, style="mono", bold=True)
        _text(draw, bx + 64, by + 40, _fit(btitle, 15, bw - 76, bold=True), 15, ED_INK, style="sans", bold=True)
        draw.line((_s(bx + 16), _s(by + 84), _s(bx + bw - 16), _s(by + 84)), fill=(*ED_RULE, 180), width=_s(1))
        _text(draw, bx + 16, by + 96, _fit(bsub, 12, bw - 32, bold=True), 12, ED_MUTED, style="sans", bold=True)

    # Closing Archive Colophon Box + Red Seal + Risograph Compass Art (y=910..1250)
    box_top, box_bot = 910, 1250
    draw.rectangle((_s(m), _s(box_top), _s(W - m), _s(box_bot)), fill=(248, 245, 238, 240), outline=(*ED_INK, 255), width=_s(2))
    _paste_asset(canvas, "gflow_ed_closing_art.jpg", W - m - 266, box_top + 22, 244, 244, multiply=True)
    _paste_asset(canvas, "gflow_ed_red_seal.jpg", W - m - 394, box_top + 110, 118, 118, multiply=True)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, m + 30, box_top + 26, "年度归档声明 · 本地离线核验", 13, ED_VERMILION, style="sans", bold=True)
    _text(draw, m + 30, box_top + 56, _fmt(data["tokens"]), 72, ED_INK, style="display", bold=True)
    _text(draw, m + 30, box_top + 142, "全年总计词元 · 云端上传 0 字节", 14, ED_FOREST, style="sans", bold=True)

    checks = [
        ("原始日志", "严格只读访问"),
        ("网络权限", "默认完全关闭"),
        ("敏感目录", "自动跳过凭证"),
        ("隐私边界", "仅本地聚合统计"),
    ]
    for i, (k, v) in enumerate(checks):
        r, c = divmod(i, 2)
        cx = m + 30 + c * 246
        cy = box_top + 186 + r * 42
        _text(draw, cx, cy, f"■  {k}：{v}", 13, ED_INK, style="sans", bold=True)

    draw.line((_s(m + 30), _s(box_bot - 52), _s(W - m - 30), _s(box_bot - 52)), fill=(*ED_RULE, 255), width=_s(1))
    _text(draw, m + 30, box_bot - 36, f"归档编号 ARCHIVE-{data['year']}-{data['sessions']:05d}-{data['agent_count']:02d}P · 把这一年的思考留在本机。", 13, ED_MUTED, style="sans", bold=True)

    _ed_footer(draw, "完 · 四联典藏全套")
    return canvas


# ======================================================================
# STYLE 2: Receipt — 复古热敏分段票据（木刻花边 + 热敏热力图 + 雷达印章）
# ======================================================================
RC_DESK = (224, 219, 209)
RC_PAPER = (252, 250, 245)
RC_INK = (25, 25, 23)
RC_MUTED = (100, 96, 88)
RC_FAINT = (150, 144, 134)
RC_RED = (186, 50, 42)
RC_BLUE = (34, 76, 134)
RC_GREEN = (32, 108, 74)


def _rc_slip(page: int) -> tuple[Image.Image, float, float]:
    canvas = _load_bg("gflow_rc_desk_bg.jpg", RC_DESK, veil_rgba=(240, 235, 226, 22))
    rx1, rx2 = 82, W - 82
    ry1, ry2 = 46, H - 46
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
    ImageDraw.Draw(sh_soft, "RGBA").polygon([(px + _s(10), py + _s(16)) for px, py in poly], fill=(28, 22, 16, 60))
    sh_soft = sh_soft.filter(ImageFilter.GaussianBlur(_s(20)))
    canvas.alpha_composite(sh_soft)

    sh_contact = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(sh_contact, "RGBA").polygon([(px + _s(2), py + _s(4)) for px, py in poly], fill=(24, 20, 15, 38))
    sh_contact = sh_contact.filter(ImageFilter.GaussianBlur(_s(4)))
    canvas.alpha_composite(sh_contact)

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

    pdraw = ImageDraw.Draw(canvas, "RGBA")
    pdraw.ellipse((_s(rx1 + 22), _s(ry1 + 20), _s(rx1 + 34), _s(ry1 + 32)), fill=(215, 208, 196, 180), outline=(185, 178, 166, 200), width=_s(1))
    return canvas, rx1 + 46, rx2 - 46


def _rc_dashed(draw: ImageDraw.ImageDraw, y_pos: float, char: str = "-") -> None:
    _text(draw, W / 2, y_pos, ((char + " ") * 42).strip(), 12, RC_FAINT, style="mono", anchor="ma")


def _rc_footer(draw: ImageDraw.ImageDraw, pad_l: float, pad_r: float, page: int, label: str) -> None:
    _rc_dashed(draw, 1236, "-")
    _text(draw, pad_l, 1258, f"票据第 {page:02d}/04 联 · {label}", 13, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 1258, "纯本地解析 · 零上传", 13, RC_INK, style="sans", bold=True, anchor="ra")


def _rc_stamp_circle(canvas: Image.Image, x: float, y: float, top_t: str, mid_t: str, bot_t: str, color: tuple[int, int, int]) -> None:
    st = Image.new("RGBA", (_s(132), _s(132)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st, "RGBA")
    sd.ellipse((_s(6), _s(6), _s(126), _s(126)), outline=(*color, 185), width=_s(3))
    sd.ellipse((_s(13), _s(13), _s(119), _s(119)), outline=(*color, 125), width=_s(1))
    _text(sd, 66, 40, top_t, 13, (*color, 205), style="sans", bold=True, anchor="mm")
    _text(sd, 66, 66, mid_t, 20, (*color, 210), style="mono", bold=True, anchor="mm")
    _text(sd, 66, 93, bot_t, 12, (*color, 185), style="sans", bold=True, anchor="mm")
    rot = st.rotate(-12, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, (_s(x), _s(y)))


def _rc_stamp_rect(canvas: Image.Image, x: float, y: float, title: str, sub: str, color: tuple[int, int, int], angle: float = 8) -> None:
    st = Image.new("RGBA", (_s(226), _s(84)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st, "RGBA")
    sd.rounded_rectangle((_s(5), _s(5), _s(221), _s(79)), radius=_s(8), outline=(*color, 195), width=_s(3.5))
    sd.rounded_rectangle((_s(11), _s(11), _s(215), _s(73)), radius=_s(4), outline=(*color, 125), width=_s(1))
    _text(sd, 113, 31, title, 19, (*color, 210), style="sans", bold=True, anchor="mm")
    _text(sd, 113, 58, sub, 12, (*color, 190), style="sans", bold=True, anchor="mm")
    rot = st.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, (_s(x), _s(y)))


def _rc_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(1)
    uw = pad_r - pad_l
    mid = W / 2

    # Ornamental Vintage Woodcut Frieze Header Band!
    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 72, uw, 54)
    _paste_cropped_woodcut(canvas, "gflow_rc_typewriter_cut.jpg", pad_l + 60, 144, 98, 98)
    _paste_cropped_woodcut(canvas, "motif_receipt_emblem.jpg", mid, 138, 102, 92)
    _rc_stamp_circle(canvas, pad_r - 134, 132, "战力评级", data["rank_code"], "本地核验", RC_RED)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, mid, 236, "···  智能体年度总单  ···", 26, RC_INK, style="serif", bold=True, anchor="ma")
    _text(draw, mid, 274, f"{data['year']} 年度本地多智能体协作凭证  ·  第 01 / 04 联", 13, RC_MUTED, style="sans", bold=True, anchor="ma")
    _rc_dashed(draw, 304, "=")

    # High-Contrast Inverted Thermal Total Banner
    draw.rectangle((_s(pad_l), _s(332), _s(pad_r), _s(504)), fill=(*RC_INK, 255))
    _text(draw, mid, 350, "全年累计处理词元总量（TOKEN TOTAL）", 13, (190, 186, 178), style="sans", bold=True, anchor="ma")
    _text(draw, mid, 372, _fmt(data["tokens"]), 98, RC_PAPER, style="mono", bold=True, anchor="ma")
    _text(draw, mid, 474, f"精确账面：{data['tokens']:,} 词元  |  缓存节流 {data['cache_pct']}%", 13, (244, 152, 138), style="sans", bold=True, anchor="ma")

    # Fun Human Analogy Receipt Line
    draw.rectangle((_s(pad_l), _s(516), _s(pad_r), _s(558)), fill=(242, 237, 228, 255), outline=(214, 208, 196, 255), width=_s(1))
    _text(draw, mid, 537, f"规模换算：{_fit(data['analogy_line'], 14, uw - 90, bold=True)}", 14, RC_INK, style="sans", bold=True, anchor="mm")

    _rc_dashed(draw, 574, "-")

    # Dense 2-Column 6-Item Ledger Grid (y=600..978)
    items = [
        ("01  总会话数", f"{data['sessions']:,} 次", f"日均 {data['sessions_per_day']:.1f} 次 · {data['agent_count']} 平台", RC_INK),
        ("02  消息轮次", f"{data['messages']:,} 条", f"场均 {data['messages_per_session']:.1f} 条对话", RC_INK),
        ("03  工具调用", f"{data['tool_calls']:,} 次", f"场均 {data['tools_per_session']:.1f} 次动作", RC_BLUE),
        ("04  活跃天数", f"{data['active_days']:,} 天", f"最长连续 {data['longest_streak'] or data['active_days']} 天", RC_GREEN),
        ("05  单日峰值", f"{data['max_daily']:,} 次", f"最忙日期 {data['busiest_date'] or '—'}", RC_RED),
        ("06  主力搭档", _fit(data["top_agent"], 18, 210, bold=True), f"占比 {data['top_agent_pct']}% · 高峰 {data['peak_hour']:02d}:00", RC_RED),
    ]
    cw = (uw - 28) / 2
    for idx, (lbl, val, note, col) in enumerate(items):
        r, c = divmod(idx, 2)
        gx = pad_l + c * (cw + 28)
        gy = 602 + r * 124
        if c == 1:
            draw.line((_s(pad_l + cw + 14), _s(gy), _s(pad_l + cw + 14), _s(gy + 100)), fill=(224, 218, 208, 255), width=_s(1))
        _text(draw, gx, gy, lbl, 14, RC_MUTED, style="sans", bold=True)
        _text(draw, gx, gy + 28, val, 30 if idx != 5 else 24, col, style="mono" if idx != 5 else "sans", bold=True)
        _text(draw, gx, gy + 74, _fit(note, 12, cw), 12, RC_FAINT, style="sans")
        if r < 2:
            draw.line((_s(gx), _s(gy + 106), _s(gx + cw), _s(gy + 106)), fill=(230, 225, 215, 255), width=_s(1))

    _rc_dashed(draw, 982, "=")

    # Annual Persona Tag Stamp Strip (y=1010..1138)
    _text(draw, pad_l, 1008, f"年度标签核发  ·  {data['personality']}", 14, RC_INK, style="sans", bold=True)
    rc_tag_pal = [
        ((247, 232, 230, 255), RC_RED, (*RC_RED, 180)),
        ((232, 239, 248, 255), RC_BLUE, (*RC_BLUE, 180)),
        ((230, 243, 236, 255), RC_GREEN, (*RC_GREEN, 180)),
        ((240, 236, 228, 255), RC_INK, (*RC_INK, 160)),
    ]
    _draw_tag_pills(draw, pad_l, 1040, uw, data["tags"], rc_tag_pal, font_size=13, pill_h=30, radius=4, gap_x=8, gap_y=8, max_rows=2)
    _text(draw, pad_l, 1094, _fit(data["headline"], 13, uw), 13, RC_MUTED, style="sans")

    # Bottom Frieze Accent
    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 1170, uw, 44)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _rc_footer(draw, pad_l, pad_r, 1, "开票总览")
    return canvas


def _rc_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(2)
    uw = pad_r - pad_l
    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 68, uw, 38)
    _paste_cropped_woodcut(canvas, "gflow_rc_toolkit_stamp.jpg", pad_r - 62, 118, 104, 104)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l, 122, "智能体分平台账单  ·  第 02 / 04 联", 13, RC_RED, style="sans", bold=True)
    _text(draw, pad_l, 152, "各平台与兵器明细清单", 30, RC_INK, style="sans", bold=True)
    _text(draw, pad_l, 196, f"共 {data['agent_count']} 个智能体 · 主力 {data['top_agent']} ({data['top_agent_pct']}%)", 14, RC_MUTED, style="sans")
    _rc_dashed(draw, 228, "=")

    _text(draw, pad_l, 252, "次数    智能体平台", 13, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r - 236, 252, "消息", 13, RC_MUTED, style="sans", bold=True, anchor="ra")
    _text(draw, pad_r - 126, 252, "工具", 13, RC_MUTED, style="sans", bold=True, anchor="ra")
    _text(draw, pad_r, 252, "词元总量", 13, RC_MUTED, style="sans", bold=True, anchor="ra")
    _rc_dashed(draw, 278, "-")

    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    y = 304
    for i, item in enumerate(agents[:5]):
        qty = f"{item['sessions']}x" if item["sessions"] >= 1000 else f"{item['sessions']:03d}x"
        pct = int(round(100 * item["sessions"] / tot_s))
        msg_s = _fmt(item["messages"]) if item["messages"] >= 10_000 else f"{item['messages']:,}"
        tool_s = _fmt(item["tools"]) if item["tools"] >= 10_000 else f"{item['tools']:,}"
        _text(draw, pad_l, y, f"{qty}  {_fit(item['agent'], 18, 240, style='mono', bold=True)}", 18, RC_INK, style="mono", bold=True)
        _text(draw, pad_r - 236, y + 2, msg_s, 15, RC_MUTED, style="mono", anchor="ra")
        _text(draw, pad_r - 126, y + 2, tool_s, 15, RC_MUTED, style="mono", anchor="ra")
        _text(draw, pad_r, y, _fmt(item["tokens"]), 18, RC_RED if i == 0 else RC_INK, style="mono", bold=True, anchor="ra")

        bx1, bx2 = pad_l + 64, pad_r - 104
        bw = max(10, int((bx2 - bx1) * item["sessions"] / max_s))
        draw.rectangle((_s(bx1), _s(y + 32), _s(bx2), _s(y + 40)), fill=(232, 227, 218, 255))
        draw.rectangle((_s(bx1), _s(y + 32), _s(bx1 + bw), _s(y + 40)), fill=(*(RC_RED if i == 0 else RC_INK), 225))
        _text(draw, pad_r, y + 27, f"占比 {pct:02d}%", 12, RC_MUTED, style="sans", bold=True, anchor="ra")
        y += 74

    _rc_dashed(draw, 686, "=")

    # Middle Split: Top 5 Models | Topic DNA (y=712..942)
    mid_x = W / 2 + 8
    _text(draw, pad_l, 712, "常用模型底座（前 5）", 15, RC_INK, style="sans", bold=True)
    for i, mod in enumerate(data["top_models"][:5]):
        my = 748 + i * 36
        _text(draw, pad_l, my, f"[{i + 1:02d}]", 13, RC_RED if i == 0 else RC_FAINT, style="mono", bold=True)
        _text(draw, pad_l + 44, my, _fit(mod, 15, 330, style="mono", bold=True), 15, RC_INK, style="mono", bold=True)

    draw.line((_s(mid_x - 18), _s(714), _s(mid_x - 18), _s(926)), fill=(222, 217, 207, 255), width=_s(1))
    _text(draw, mid_x, 712, "任务领域 DNA", 15, RC_INK, style="sans", bold=True)
    topics = data["topics"][:5]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    for i, (tlbl, tcnt) in enumerate(topics):
        ty = 748 + i * 36
        pct = int(round(100 * tcnt / tot_tp))
        _text(draw, mid_x, ty, _fit(tlbl, 14, 108, bold=True), 14, RC_INK, style="sans", bold=True)
        bx1, bx2 = mid_x + 114, pad_r - 62
        bw = max(6, int((bx2 - bx1) * tcnt / max_tp))
        draw.rectangle((_s(bx1), _s(ty + 4), _s(bx2), _s(ty + 15)), fill=(232, 227, 218, 255))
        draw.rectangle((_s(bx1), _s(ty + 4), _s(bx1 + bw), _s(ty + 15)), fill=(*(RC_BLUE if i == 0 else RC_INK), 220))
        _text(draw, pad_r, ty + 1, f"{pct:02d}%", 13, RC_BLUE if i == 0 else RC_MUTED, style="mono", bold=True, anchor="ra")

    _rc_dashed(draw, 944, "-")

    # Bottom: Top 6 Tools in 2 Columns (y=970..1156)
    _text(draw, pad_l, 968, "高频工具调用前六", 15, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 970, f"总计 {data['tool_calls']:,} 次 · 场均 {data['tools_per_session']:.1f} 次", 12, RC_BLUE, style="sans", bold=True, anchor="ra")
    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    tw_col = (uw - 28) / 2
    for i, (tname, tcnt) in enumerate(tools):
        r, c = divmod(i, 2)
        tx = pad_l + c * (tw_col + 28)
        ty = 1006 + r * 48
        _text(draw, tx, ty, _fit(tname, 14, 210, style="mono", bold=True), 14, RC_INK, style="mono", bold=True)
        _text(draw, tx + tw_col, ty, f"{tcnt:,} 次", 13, RC_RED if i == 0 else RC_BLUE, style="mono", bold=True, anchor="ra")
        bw = max(8, int(tw_col * tcnt / max_t))
        draw.rectangle((_s(tx), _s(ty + 24), _s(tx + tw_col), _s(ty + 31)), fill=(232, 227, 218, 255))
        draw.rectangle((_s(tx), _s(ty + 24), _s(tx + bw), _s(ty + 31)), fill=(*(RC_RED if i == 0 else RC_BLUE), 220))

    _rc_dashed(draw, 1166, "=")
    _text(draw, pad_l, 1192, "平台小计", 16, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 1190, f"{data['sessions']:,} 会话 / {data['messages']:,} 消息 / {data['tool_calls']:,} 工具", 16, RC_INK, style="sans", bold=True, anchor="ra")
    _rc_footer(draw, pad_l, pad_r, 2, "平台明细账")
    return canvas


def _rc_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(3)
    uw = pad_r - pad_l
    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 68, uw, 36)
    _paste_cropped_woodcut(canvas, "motif_receipt_clock.jpg", pad_r - 60, 116, 102, 102)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l, 118, "时段与缓存账单  ·  第 03 / 04 联", 13, RC_BLUE, style="sans", bold=True)
    _text(draw, pad_l, 148, f"活跃高峰 {data['peak_hour']:02d}:00 · {data['peak_weekday_zh']}最忙", 28, RC_INK, style="sans", bold=True)
    circ_s = "  |  ".join(f"{lbl[:2]} {pct}%" for lbl, _, pct in data["circadian"])
    _text(draw, pad_l, 192, f"最忙日 {data['busiest_date'] or '—'} ({data['max_daily']}次)  ·  {circ_s}", 13, RC_MUTED, style="sans", bold=True)
    _rc_dashed(draw, 224, "=")

    # Thermal Ink Annual Activity Heatmap (y=248..452)
    _text(draw, pad_l, 248, "年度每日热敏打卡矩阵", 14, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 249, f"活跃 {data['active_days']} 天 · 连击 {data['longest_streak'] or data['active_days']} 天", 12, RC_RED, style="sans", bold=True, anchor="ra")
    rc_heat = [(234, 229, 220), (192, 186, 176), (122, 118, 112), (48, 46, 44), RC_RED]
    _draw_annual_heatmap(draw, pad_l, 276, uw, 172, data["daily_counts"], data["year"], rc_heat, RC_MUTED, cell_radius=1.0)

    _rc_dashed(draw, 460, "-")

    # Mid Split: Left 12-Month Bar | Right Mon-Sun Weekday Bar (y=484..694)
    lw = 514
    rx = pad_l + lw + 22
    rw = uw - lw - 22
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, pad_l, 484, "月度走势（1-12月）", 14, RC_INK, style="sans", bold=True)
    _text(draw, pad_l + lw, 485, f"{peak_m}月最高 {mpeak}次", 12, RC_RED, style="sans", bold=True, anchor="ra")
    gx1, gx2 = pad_l, pad_l + lw
    gtop, gbot = 528, 654
    gstep = (gx2 - gx1) / 12
    pts: list[tuple[float, float]] = []
    for i, mv in enumerate(mvals):
        bx1 = gx1 + i * gstep + 5
        bx2 = gx1 + (i + 1) * gstep - 5
        bh = max(5, int((gbot - gtop) * (mv / mpeak))) if mv > 0 else 3
        is_pk = mv == mpeak and mv > 0
        draw.rectangle((_s(bx1), _s(gbot - bh), _s(bx2), _s(gbot)), fill=(*(RC_RED if is_pk else RC_INK), 225))
        pts.append(((bx1 + bx2) / 2, gbot - bh - 7))
        if is_pk:
            _text(draw, (bx1 + bx2) / 2, gbot - bh - 23, str(mv), 11, RC_RED, style="mono", bold=True, anchor="ma")
        _text(draw, (bx1 + bx2) / 2, gbot + 10, f"{i + 1}月", 11, RC_INK if is_pk else RC_MUTED, style="sans", bold=is_pk, anchor="ma")
    _draw_trend_overlay(draw, pts, RC_BLUE, RC_PAPER, RC_BLUE)

    draw.line((_s(rx - 12), _s(488), _s(rx - 12), _s(680)), fill=(224, 218, 208, 255), width=_s(1))
    _text(draw, rx, 484, "星期偏好", 14, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 485, data["peak_weekday_zh"], 12, RC_BLUE, style="sans", bold=True, anchor="ra")
    _draw_weekday_bars(draw, rx, 514, rw, 166, data["weekdays"], peak_rgb=RC_BLUE, bar_rgb=RC_INK, empty_rgb=(232, 227, 218), label_rgb=RC_MUTED, radius=0)

    _rc_dashed(draw, 704, "-")

    # 24H Circadian Thermal Strip (y=728..860)
    _text(draw, pad_l, 728, "24 小时热敏节律带", 14, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 729, f"高峰时刻 {data['peak_hour']:02d}:00", 12, RC_BLUE, style="sans", bold=True, anchor="ra")
    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    htop, hbot = 762, 834
    hstep = uw / 24
    for hi, hv in enumerate(hvals):
        bx1 = pad_l + hi * hstep + 3
        bx2 = pad_l + (hi + 1) * hstep - 3
        bh = max(4, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 3
        col = RC_BLUE if hi == data["peak_hour"] else RC_INK
        draw.rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), fill=(*col, 225))
    for mh in (0, 6, 12, 18, 23):
        _text(draw, pad_l + (mh + 0.5) * hstep, hbot + 8, f"{mh:02d}时", 11, RC_MUTED, style="sans", anchor="ma")

    _rc_dashed(draw, 872, "=")

    # Token Breakdown & Cache Discount Ledger + Indigo Stamp (y=898..1224)
    _text(draw, pad_l, 898, "词元构成与缓存减免明细", 15, RC_INK, style="sans", bold=True)
    rows = [
        ("原始输入词元", _fmt(data["input_tokens"]), RC_INK),
        ("模型输出词元", _fmt(data["output_tokens"]), RC_INK),
        (f"缓存命中节省（命中率 {data['cache_pct']}%）", f"-{_fmt(data['cached_tokens'])}", RC_RED),
        ("深度推理思考词元", _fmt(data["reasoning_tokens"]), RC_BLUE),
    ]
    y = 938
    for lbl, val, col in rows:
        _text(draw, pad_l, y, lbl, 15, RC_MUTED, style="sans")
        _text(draw, pad_r, y, val, 17, col, style="mono", bold=True, anchor="ra")
        y += 40

    _rc_stamp_rect(canvas, W / 2 - 44, 964, f"缓存节流 {data['cache_pct']}%", f"节省 {_fmt(data['cached_tokens'])}", RC_BLUE, angle=-7)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _rc_dashed(draw, 1114, "-")
    _text(draw, pad_l, 1144, "净计总词元", 18, RC_INK, style="sans", bold=True)
    _text(draw, pad_r, 1138, _fmt(data["tokens"]), 34, RC_INK, style="mono", bold=True, anchor="ra")
    _text(draw, pad_l, 1184, f"规模折合：{data['analogy_line']}", 13, RC_MUTED, style="sans")
    _rc_footer(draw, pad_l, pad_r, 3, "时段与缓存账单")
    return canvas


def _rc_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, pad_l, pad_r = _rc_slip(4)
    uw = pad_r - pad_l
    mid = W / 2

    _paste_frieze_band(canvas, "scene_receipt_frieze.jpg", pad_l, 66, uw, 34)
    if not _paste_cropped_woodcut(canvas, "gflow_rc_laurel_badge.jpg", pad_l + 68, 114, 112, 112):
        _paste_cropped_woodcut(canvas, "motif_receipt_seal.jpg", pad_l + 68, 114, 112, 112)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, pad_l + 144, 118, f"{data['year']} 年度核验封单  ·  第 04 / 04 联", 13, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_l + 144, 148, _fit(data["personality"], 32, 460, bold=True), 32, RC_INK, style="serif", bold=True)
    _text(draw, pad_l + 144, 196, _fit(data["headline"], 13, 470), 13, RC_MUTED, style="sans")

    # Right boxed thermal rank stamp
    draw.rectangle((_s(pad_r - 156), _s(114), _s(pad_r), _s(222)), fill=(*RC_INK, 255))
    _text(draw, pad_r - 78, 128, "战力评级", 11, (200, 194, 184), style="sans", bold=True, anchor="ma")
    _text(draw, pad_r - 78, 174, data["rank_code"], 44, (246, 130, 114), style="mono", bold=True, anchor="mm")
    _text(draw, pad_r - 78, 206, f"均分 {data['radar_avg']}", 11, RC_PAPER, style="mono", anchor="ma")

    _rc_dashed(draw, 240, "=")

    # Mid Split: Left 5-Axis Thermal Radar | Right 6 Checkboxed Badges (y=266..684)
    lw = 376
    rx = pad_l + lw + 20
    rw = uw - lw - 20
    _text(draw, pad_l, 266, "五维战力评估", 14, RC_INK, style="sans", bold=True)
    _draw_radar_chart(
        canvas,
        pad_l + lw / 2,
        466,
        104,
        data["radar_axes"],
        stroke_rgb=RC_RED,
        fill_rgba=(*RC_RED, 52),
        grid_rgb=RC_FAINT,
        label_rgb=RC_INK,
        score_rgb=RC_BLUE,
        dot_fill_rgb=RC_PAPER,
    )
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.line((_s(rx - 12), _s(268), _s(rx - 12), _s(666)), fill=(224, 218, 208, 255), width=_s(1))
    _text(draw, rx, 266, "已解锁成就核验（6/6）", 14, RC_INK, style="sans", bold=True)
    for i, (kind, btitle, bsub) in enumerate(data["badges"]):
        by = 306 + i * 62
        col = RC_RED if i in (0, 2) else (RC_BLUE if i in (1, 4) else RC_GREEN)
        _draw_badge_icon(draw, kind, rx + 20, by + 22, 16, col, (240, 235, 226, 255), rounded=False)
        _text(draw, rx + 48, by + 4, _fit(btitle, 15, rw - 60, bold=True), 15, RC_INK, style="sans", bold=True)
        _text(draw, rx + 48, by + 28, _fit(bsub, 12, rw - 60), 12, RC_MUTED, style="sans")
        if i < 5:
            draw.line((_s(rx), _s(by + 53), _s(pad_r), _s(by + 53)), fill=(234, 229, 220, 255), width=_s(1))

    _rc_dashed(draw, 688, "-")

    # Summary Totals & Red Stamp (y=716..976)
    _text(draw, pad_l, 720, "年度总计词元", 17, RC_MUTED, style="sans", bold=True)
    _text(draw, pad_r, 710, _fmt(data["tokens"]), 46, RC_INK, style="mono", bold=True, anchor="ra")
    _text(draw, pad_l, 782, "累计会话 / 消息 / 工具", 14, RC_MUTED, style="sans")
    _text(draw, pad_r, 782, f"{data['sessions']:,} / {data['messages']:,} / {data['tool_calls']:,}", 15, RC_INK, style="mono", bold=True, anchor="ra")
    _text(draw, pad_l, 818, "云端上传字节数", 14, RC_MUTED, style="sans")
    _text(draw, pad_r, 818, "0 字节（严格只读离线）", 15, RC_RED, style="sans", bold=True, anchor="ra")
    _text(draw, pad_l, 850, "年度规模折合", 13, RC_MUTED, style="sans")
    _text(draw, pad_r, 850, _fit(data["analogy_line"], 13, 520, bold=True), 13, RC_BLUE, style="sans", bold=True, anchor="ra")

    _rc_stamp_rect(canvas, mid - 114, 892, "纯本地解析", "0 字节云端上传", RC_RED, angle=6)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Tear Line & Barcode (y=1016..1216)
    tear_y = 1014
    _text(draw, pad_l, tear_y - 2, "沿线裁切", 11, RC_FAINT, style="sans", bold=True)
    for dx in range(int(pad_l + 56), int(pad_r), 14):
        draw.line((_s(dx), _s(tear_y + 6), _s(dx + 7), _s(tear_y + 6)), fill=(*RC_FAINT, 210), width=_s(1))

    bx1, bx2 = pad_l + 44, pad_r - 44
    by1, by2 = 1048, 1140
    rnd = random.Random(data["tokens"] + data["sessions"] + 2026)
    cx = bx1
    while cx < bx2 - 6:
        bw = rnd.choice([2, 3, 4, 6, 7])
        gap = rnd.choice([2, 3, 5, 6])
        if cx + bw <= bx2:
            draw.rectangle((_s(cx), _s(by1), _s(cx + bw), _s(by2)), fill=(*RC_INK, 235))
        cx += bw + gap
    _text(draw, mid, 1156, f"归档编码 · {data['year']}-{data['sessions']:05d}-{data['agent_count']:02d}平台-{data['rank_code']}-纯本地", 13, RC_MUTED, style="sans", anchor="ma")
    _text(draw, mid, 1188, "感谢坚持本地优先开发与创作。", 15, RC_INK, style="sans", bold=True, anchor="ma")
    _rc_footer(draw, pad_l, pad_r, 4, "核验封单")
    return canvas


# ======================================================================
# STYLE 3: BentoLight — 极简瓷光工作台（深空极光主卡 + 瓷白高密 Bento 网格）
# ======================================================================
BT_BG = (240, 243, 248)
BT_CARD = (255, 255, 255, 248)
BT_CARD_SOLID = (255, 255, 255, 255)
BT_BORDER = (222, 229, 240, 240)
BT_DARK_FALLBACK = (15, 23, 42)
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


def _bt_base(data: Mapping[str, Any], page: int, label: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    canvas = _load_bg("gflow_bt_studio_bg.jpg", BT_BG, veil_rgba=(240, 244, 250, 135))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 46
    _text(draw, m, 38, "智能体年鉴", 23, BT_INK, style="sans", bold=True)
    _text(draw, m + 136, 44, f"{data['year']} · {label}", 14, BT_MUTED, style="sans")

    draw.rounded_rectangle((_s(W - m - 140), _s(34), _s(W - m), _s(68)), radius=_s(17), fill=BT_CARD_SOLID, outline=BT_BORDER, width=_s(1))
    for i in range(4):
        dx = W - m - 118 + i * 15
        active = (i + 1) == page
        draw.ellipse((_s(dx), _s(47), _s(dx + 8), _s(55)), fill=(*(BT_BLUE if active else (203, 213, 225)), 255))
    _text(draw, W - m - 16, 51, f"{page:02d}/04", 13, BT_INK, style="mono", bold=True, anchor="rm")
    return canvas, draw


def _bt_footer(draw: ImageDraw.ImageDraw, page: int, hint: str) -> None:
    m = 46
    _text(draw, m, 1294, "仅含本地聚合统计 · 隐藏正文与私有路径 · 极简瓷光版", 13, BT_MUTED, style="sans")
    _text(draw, W - m, 1294, hint, 13, BT_BLUE if page < 4 else BT_EMERALD, style="sans", bold=True, anchor="ra")


def _bt_page_01(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 1, "封面总览")
    m = 46
    gap = 16
    uw = W - 2 * m

    # Dark Apple Keynote Cosmic Aurora Hero Card (y=90..502)
    _paste_cover_panel(
        canvas,
        "scene_bento_aurora_mesh.jpg",
        (m, 90, W - m, 502),
        radius=30,
        fallback_rgb=BT_DARK_FALLBACK,
        left_scrim_rgb=(10, 15, 34),
        left_scrim_alpha=140,
        shadow=True,
        border_rgba=(148, 163, 184, 70),
    )
    # Translucent glass pills via proper alpha_composite overlay
    _alpha_overlay(
        canvas,
        lambda od: (
            od.rounded_rectangle((_s(m + 34), _s(122), _s(m + 194), _s(154)), radius=_s(16), fill=(255, 255, 255, 34), outline=(255, 255, 255, 70), width=_s(1)),
            od.rounded_rectangle((_s(m + 206), _s(122), _s(m + 356), _s(154)), radius=_s(16), fill=(16, 185, 129, 55), outline=(52, 211, 153, 120), width=_s(1)),
            od.rounded_rectangle((_s(m + 368), _s(122), _s(m + 504), _s(154)), radius=_s(16), fill=(99, 102, 241, 65), outline=(165, 180, 252, 120), width=_s(1)),
            od.rounded_rectangle((_s(m + 34), _s(416), _s(W - m - 34), _s(472)), radius=_s(16), fill=(15, 23, 42, 140), outline=(255, 255, 255, 50), width=_s(1)),
        ),
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 114, 138, f"{data['agent_count']} 个活跃智能体", 13, BT_WHITE, style="sans", bold=True, anchor="mm")
    _text(draw, m + 281, 138, f"缓存命中 {data['cache_pct']}%", 13, (167, 243, 208), style="sans", bold=True, anchor="mm")
    _text(draw, m + 436, 138, f"{data['rank_code']} · 战力 {data['radar_avg']}", 13, (199, 210, 254), style="sans", bold=True, anchor="mm")

    _text(draw, m + 34, 182, "这一年，本地智能体共为你处理", 19, (203, 213, 225), style="sans")
    _text(draw, m + 32, 214, _fmt(data["tokens"]), 116, BT_WHITE, style="display", bold=True)
    _text(draw, m + 36, 344, f"全年累计词元（精确 {data['tokens']:,}）", 15, (125, 211, 252), style="sans", bold=True)

    # Bottom Glass Analogy & Spotlight Ribbon inside Hero
    _text(draw, m + 54, 444, _fit(data["analogy_line"], 16, uw - 340, bold=True), 16, BT_WHITE, style="sans", bold=True, anchor="lm")
    _text(draw, W - m - 54, 444, f"主力：{data['top_agent']} ({data['top_agent_pct']}%)", 14, (167, 243, 208), style="sans", bold=True, anchor="rm")

    # 3x2 High-Density Porcelain Bento KPI Grid (y=520..1074)
    tw = (uw - 2 * gap) / 3
    th = 266
    tiles = [
        ("会话总数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次对话", BT_BLUE, (239, 246, 255, 255), "crown", min(1.0, data["sessions"] / max(1, data["monthly_total"]))),
        ("消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条往返", BT_EMERALD, (236, 253, 245, 255), "bolt", min(1.0, data["messages_per_session"] / 45.0)),
        ("工具调用", f"{data['tool_calls']:,}", f"场均 {data['tools_per_session']:.1f} 次执行", BT_CORAL, (255, 247, 237, 255), "gear", min(1.0, data["tools_per_session"] / 70.0)),
        ("最长连击", f"{data['longest_streak'] or data['active_days']} 天", f"累计活跃 {data['active_days']} 天", BT_INDIGO, (238, 242, 255, 255), "flame", min(1.0, (data["longest_streak"] or 1) / max(1, data["active_days"]))),
        ("单日峰值", f"{data['max_daily']:,} 次", f"爆发 {data['busiest_date'] or '—'}", BT_AMBER, (254, 243, 199, 255), "clock", min(1.0, data["max_daily"] / 120.0)),
        ("高峰时区", f"{data['peak_hour']:02d}:00", f"{data['peak_weekday_zh']}最常开启协作", BT_CYAN, (224, 242, 254, 255), "shield", 0.88 if data["sessions"] > 0 else 0.1),
    ]
    for i, (cn, val, desc, col, pill_bg, icon_k, ratio) in enumerate(tiles):
        r, c = divmod(i, 3)
        x1 = m + c * (tw + gap)
        y1 = 520 + r * (th + gap)
        base._rounded_card_with_shadow(canvas, (x1, y1, x1 + tw, y1 + th), 24, BT_CARD, BT_BORDER, shadow_alpha=13, shadow_offset=6, shadow_blur=14)
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.rounded_rectangle((_s(x1 + 22), _s(y1 + 22), _s(x1 + 114), _s(y1 + 52)), radius=_s(15), fill=pill_bg)
        _text(draw, x1 + 68, y1 + 37, cn, 13, col, style="sans", bold=True, anchor="mm")
        _draw_badge_icon(draw, icon_k, x1 + tw - 42, y1 + 40, 19, col, pill_bg, rounded=True)
        vsz = 46 if len(val) >= 7 else 54
        _text(draw, x1 + 22, y1 + 86, val, vsz, BT_INK, style="display", bold=True)
        ratio = max(0.08, min(1.0, ratio))
        draw.rounded_rectangle((_s(x1 + 22), _s(y1 + 178), _s(x1 + tw - 22), _s(y1 + 186)), radius=_s(4), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(x1 + 22), _s(y1 + 178), _s(x1 + 22 + (tw - 44) * ratio), _s(y1 + 186)), radius=_s(4), fill=(*col, 225))
        _text(draw, x1 + 22, y1 + 204, _fit(desc, 13, tw - 44), 13, BT_MUTED, style="sans")

    # Bottom Persona Tag Cloud Card + Mini 3D Ceramic Badge (y=1092..1262)
    base._rounded_card_with_shadow(canvas, (m, 1092, W - m, 1262), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    _paste_asset(canvas, "motif_bento_ceramic.jpg", W - m - 160, 1106, 140, 140, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 28, 1112, "年度画像关键词", 16, BT_INK, style="sans", bold=True)
    _text(draw, m + 164, 1114, f"·  {data['personality']} · {data['rank_title']}", 14, BT_BLUE, style="sans", bold=True)
    bt_tag_pal = [
        ((239, 246, 255, 255), BT_BLUE, None),
        ((236, 253, 245, 255), BT_EMERALD, None),
        ((238, 242, 255, 255), BT_INDIGO, None),
        ((255, 247, 237, 255), BT_CORAL, None),
        ((224, 242, 254, 255), BT_CYAN, None),
        ((241, 245, 249, 255), BT_INK, None),
    ]
    _draw_tag_pills(draw, m + 28, 1148, uw - 208, data["tags"], bt_tag_pal, font_size=13, pill_h=34, radius=17, gap_x=10, gap_y=10, max_rows=2)
    _text(draw, m + 28, 1206, _fit(data["headline"], 13, uw - 208), 13, BT_MUTED, style="sans")

    _bt_footer(draw, 1, "右滑查看 02 阵营与工具 →")
    return canvas


def _bt_page_02(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 2, "阵营与工具")
    m = 46
    gap = 16
    uw = W - 2 * m

    # Top Multi-Agent Constellation Bento Card (y=90..572)
    base._rounded_card_with_shadow(canvas, (m, 90, W - m, 572), 28, BT_CARD_SOLID, BT_BORDER, shadow_alpha=16, shadow_offset=8, shadow_blur=20)
    _paste_asset(canvas, "gflow_bt_network_sculpture.jpg", W - m - 148, 100, 124, 124, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")

    _text(draw, m + 30, 116, "各智能体协作占比", 24, BT_INK, style="sans", bold=True)
    _text(draw, m + 30, 152, f"你的 {data['agent_count']} 支本地智能队伍 · 主力 {data['top_agent']} ({data['top_agent_pct']}%)", 14, BT_MUTED, style="sans")

    agents = data["agents"]
    cols = [BT_BLUE, BT_INDIGO, BT_EMERALD, BT_CORAL, BT_SLATE]
    tot_s = sum(a["sessions"] for a in agents) or 1
    slices = [(a["sessions"], cols[i % len(cols)]) for i, a in enumerate(agents[:5])] or [(1, BT_BLUE)]
    dcx, dcy = m + 180, 368
    base._draw_donut(draw, dcx, dcy, 134, 86, slices, (255, 255, 255), gap_deg=3.0)
    _text(draw, dcx, dcy - 16, f"{data['sessions']:,}", 38, BT_INK, style="display", bold=True, anchor="mm")
    _text(draw, dcx, dcy + 22, "累计会话", 13, BT_MUTED, style="sans", bold=True, anchor="mm")

    lx = m + 356
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    for i, item in enumerate(agents[:5]):
        ly = 236 + i * 62
        col = cols[i % len(cols)]
        pct = int(round(100 * item["sessions"] / tot_s))
        draw.rounded_rectangle((_s(lx), _s(ly + 4), _s(lx + 12), _s(ly + 16)), radius=_s(4), fill=(*col, 255))
        _text(draw, lx + 22, ly - 1, _fit(item["agent"], 17, 220, bold=True), 17, BT_INK, style="sans", bold=True)
        _text(draw, W - m - 28, ly, f"{pct}% · {_fmt(item['tokens'])}", 15, col, style="mono", bold=True, anchor="ra")
        bw = max(10, int(360 * item["sessions"] / max_s))
        draw.rounded_rectangle((_s(lx + 22), _s(ly + 26), _s(lx + 382), _s(ly + 34)), radius=_s(4), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(lx + 22), _s(ly + 26), _s(lx + 22 + bw), _s(ly + 34)), radius=_s(4), fill=(*col, 235))
        _text(draw, W - m - 28, ly + 23, f"{item['sessions']:,}次 · {item['tools']:,}工具", 12, BT_MUTED, style="sans", anchor="ra")

    # Mid Split: Left Top 6 Models | Right Topic DNA (y=590..908)
    half_w = (uw - gap) / 2
    rx = m + half_w + gap
    base._rounded_card_with_shadow(canvas, (m, 590, m + half_w, 908), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    _paste_asset(canvas, "motif_bento_blocks.jpg", m + half_w - 118, 602, 98, 98, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 26, 616, "高频模型底座（前 6）", 19, BT_INK, style="sans", bold=True)
    _text(draw, m + 26, 646, "出镜率最高的本地/云端模型", 13, BT_MUTED, style="sans")

    pill_styles = [
        ((239, 246, 255, 255), BT_BLUE),
        ((238, 242, 255, 255), BT_INDIGO),
        ((236, 253, 245, 255), BT_EMERALD),
        ((255, 247, 237, 255), BT_CORAL),
        ((224, 242, 254, 255), BT_CYAN),
        ((241, 245, 249, 255), BT_SLATE),
    ]
    for i, mod in enumerate(data["top_models"][:6]):
        r, c = divmod(i, 2)
        pbg, pfg = pill_styles[i % len(pill_styles)]
        px = m + 26 + c * 218
        py = 696 + r * 62
        draw.rounded_rectangle((_s(px), _s(py), _s(px + 206), _s(py + 46)), radius=_s(14), fill=pbg)
        _text(draw, px + 14, py + 15, _fit(mod, 13, 180, style="mono", bold=True), 13, pfg, style="mono", bold=True)

    base._rounded_card_with_shadow(canvas, (rx, 590, W - m, 908), 26, BT_CARD, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 26, 616, "协作场景 DNA", 19, BT_INK, style="sans", bold=True)
    _text(draw, rx + 26, 646, "你在这些工作流中与智能体配合最多", 13, BT_MUTED, style="sans")
    topics = data["topics"][:5]
    tot_tp = sum(c for _, c in topics) or 1
    max_tp = max((c for _, c in topics), default=1) or 1
    for i, (tlbl, tcnt) in enumerate(topics):
        ty = 690 + i * 40
        col = cols[i % len(cols)]
        pct = int(round(100 * tcnt / tot_tp))
        _text(draw, rx + 26, ty, _fit(tlbl, 14, 108, bold=True), 14, BT_INK, style="sans", bold=True)
        bx1, bx2 = rx + 138, W - m - 96
        bw = max(10, int((bx2 - bx1) * tcnt / max_tp))
        draw.rounded_rectangle((_s(bx1), _s(ty + 4), _s(bx2), _s(ty + 17)), radius=_s(6), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(bx1), _s(ty + 4), _s(bx1 + bw), _s(ty + 17)), radius=_s(6), fill=(*col, 245))
        _text(draw, W - m - 26, ty + 1, f"{pct}% ({tcnt})", 12, col, style="mono", bold=True, anchor="ra")

    # Bottom Full-Width Tool Arsenal Bento Card (y=926..1262)
    base._rounded_card_with_shadow(canvas, (m, 926, W - m, 1262), 28, BT_CARD_SOLID, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    _paste_asset(canvas, "gflow_bt_tools_sculpture.jpg", W - m - 134, 938, 108, 108, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 30, 952, "高频工具兵器库（前 6）", 21, BT_INK, style="sans", bold=True)
    _text(draw, m + 30, 984, f"累计自动执行 {data['tool_calls']:,} 次  ·  场均 {data['tools_per_session']:.1f} 次工具动作", 14, BT_EMERALD, style="sans", bold=True)

    tools = data["top_tools"][:6]
    max_t = max((c for _, c in tools), default=1) or 1
    tw3 = (uw - 60 - 2 * 16) / 3
    for i, (tname, tcnt) in enumerate(tools):
        r, c = divmod(i, 3)
        tx = m + 30 + c * (tw3 + 16)
        ty = 1034 + r * 106
        col = cols[i % len(cols)]
        draw.rounded_rectangle((_s(tx), _s(ty), _s(tx + tw3), _s(ty + 90)), radius=_s(16), fill=(248, 250, 252, 255), outline=(226, 232, 240, 255), width=_s(1))
        _text(draw, tx + 16, ty + 14, _fit(tname, 15, tw3 - 108, style="mono", bold=True), 15, BT_INK, style="mono", bold=True)
        _text(draw, tx + tw3 - 16, ty + 15, f"{tcnt:,}", 15, col, style="mono", bold=True, anchor="ra")
        bw = max(12, int((tw3 - 32) * tcnt / max_t))
        draw.rounded_rectangle((_s(tx + 16), _s(ty + 52), _s(tx + tw3 - 16), _s(ty + 66)), radius=_s(7), fill=(226, 232, 240, 255))
        draw.rounded_rectangle((_s(tx + 16), _s(ty + 52), _s(tx + 16 + bw), _s(ty + 66)), radius=_s(7), fill=(*col, 245))

    _bt_footer(draw, 2, "右滑查看 03 节奏与效率 →")
    return canvas


def _bt_page_03(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 3, "节奏与效率")
    m = 46
    gap = 16
    uw = W - 2 * m

    # Top DARK Cosmic Focus Timezone Hero Card (y=90..314)
    _paste_cover_panel(
        canvas,
        "scene_bento_aurora_mesh.jpg",
        (m, 90, W - m, 314),
        radius=28,
        fallback_rgb=BT_DARK_FALLBACK,
        left_scrim_rgb=(10, 15, 34),
        left_scrim_alpha=155,
        shadow=True,
        border_rgba=(148, 163, 184, 70),
    )
    _alpha_overlay(
        canvas,
        lambda od: (
            od.rounded_rectangle((_s(m + 332), _s(112), _s(m + 706), _s(292)), radius=_s(20), fill=(15, 23, 42, 130), outline=(255, 255, 255, 48), width=_s(1)),
            od.rounded_rectangle((_s(W - m - 252), _s(112), _s(W - m - 26), _s(292)), radius=_s(20), fill=(15, 23, 42, 150), outline=(255, 255, 255, 60), width=_s(1)),
        ),
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 30, 114, "个人专注时区", 14, (165, 180, 252), style="sans", bold=True)
    _text(draw, m + 28, 140, f"{data['peak_hour']:02d}:00", 84, BT_WHITE, style="display", bold=True)
    _text(draw, m + 30, 242, f"最长连击 {data['longest_streak'] or data['active_days']} 天 · 最忙星期：{data['peak_weekday_zh']}", 14, (167, 243, 208), style="sans", bold=True)

    # Center Circadian Progress Bars inside Dark Hero
    cx_m = m + 350
    _text(draw, cx_m, 118, "昼夜精力分布", 14, BT_WHITE, style="sans", bold=True)
    c_cols = [(56, 189, 248), (129, 140, 248), (52, 211, 153)]
    for i, (clbl, ccnt, cpct) in enumerate(data["circadian"]):
        cy = 152 + i * 44
        col = c_cols[i]
        _text(draw, cx_m, cy, clbl, 13, (203, 213, 225), style="sans")
        _text(draw, cx_m + 332, cy, f"{cpct}% ({ccnt:,})", 13, col, style="mono", bold=True, anchor="ra")
        bw = max(8, int(332 * cpct / 100)) if cpct > 0 else 4
        draw.rounded_rectangle((_s(cx_m), _s(cy + 22), _s(cx_m + 332), _s(cy + 29)), radius=_s(3.5), fill=(30, 41, 59, 220))
        draw.rounded_rectangle((_s(cx_m), _s(cy + 22), _s(cx_m + bw), _s(cy + 29)), radius=_s(3.5), fill=(*col, 255))

    # Right Busiest Day Highlight Subcard
    bx_s = W - m - 252
    _text(draw, bx_s + 22, 138, "全年最忙一日", 13, (125, 211, 252), style="sans", bold=True)
    _text(draw, bx_s + 22, 168, f"{data['max_daily']:,}", 52, BT_WHITE, style="display", bold=True)
    _text(draw, bx_s + 132, 198, "次对话", 14, (203, 213, 225), style="sans", bold=True)
    _text(draw, bx_s + 22, 244, data["busiest_date"] or "—", 16, (167, 243, 208), style="mono", bold=True)

    # GitHub-Style Emerald/Blue Annual Activity Heatmap Card (y=332..578)
    base._rounded_card_with_shadow(canvas, (m, 332, W - m, 578), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 28, 352, "年度每日协作热力图", 19, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(W - m - 246), _s(348), _s(W - m - 28), _s(380)), radius=_s(16), fill=(236, 253, 245, 255))
    _text(draw, W - m - 137, 364, f"全年活跃 {data['active_days']} 天 · 日均 {data['sessions_per_day']:.1f} 次", 12, BT_EMERALD, style="sans", bold=True, anchor="mm")
    bt_heat = [(238, 242, 248), (167, 243, 208), (52, 211, 153), (16, 185, 129), (4, 120, 87)]
    _draw_annual_heatmap(draw, m + 26, 388, uw - 52, 176, data["daily_counts"], data["year"], bt_heat, BT_MUTED, cell_radius=3.5)

    # Mid Split: Left 12-Month Rhythm | Right Mon-Sun Weekday Bars (y=596..882)
    lw = 620
    rx = m + lw + gap
    rw = uw - lw - gap
    base._rounded_card_with_shadow(canvas, (m, 596, m + lw, 882), 26, BT_CARD, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    _text(draw, m + 26, 618, "12 个月活跃节奏", 19, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(m + lw - 178), _s(614), _s(m + lw - 24), _s(644)), radius=_s(15), fill=(239, 246, 255, 255))
    _text(draw, m + lw - 101, 629, f"{peak_m}月最高 · {mpeak}次", 13, BT_BLUE, style="sans", bold=True, anchor="mm")
    cx1_all, cx2_all = m + 26, m + lw - 26
    ctop, cbot = 682, 834
    step = (cx2_all - cx1_all) / 12
    pts: list[tuple[float, float]] = []
    for i, v in enumerate(mvals):
        x1 = cx1_all + i * step + 6
        x2 = cx1_all + (i + 1) * step - 6
        bh = max(8, int((cbot - ctop) * (v / mpeak))) if v > 0 else 6
        is_pk = v == mpeak and v > 0
        col = BT_BLUE if is_pk else ((191, 219, 254) if v > 0 else (241, 245, 249))
        draw.rounded_rectangle((_s(x1), _s(cbot - bh), _s(x2), _s(cbot)), radius=_s(6), fill=(*col, 255))
        pts.append(((x1 + x2) / 2, cbot - bh - 8))
        if is_pk:
            _text(draw, (x1 + x2) / 2, cbot - bh - 26, str(v), 12, BT_BLUE, style="mono", bold=True, anchor="ma")
        _text(draw, (x1 + x2) / 2, cbot + 12, f"{i + 1}月", 12, BT_INK if is_pk else BT_MUTED, style="sans", bold=is_pk, anchor="ma")
    _draw_trend_overlay(draw, pts, BT_INDIGO, BT_WHITE, BT_INDIGO)

    base._rounded_card_with_shadow(canvas, (rx, 596, W - m, 882), 26, BT_CARD, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 24, 618, "星期偏好分布", 19, BT_INK, style="sans", bold=True)
    _text(draw, rx + 24, 648, f"高峰：{data['peak_weekday_zh']}", 13, BT_INDIGO, style="sans", bold=True)
    _draw_weekday_bars(draw, rx + 20, 676, rw - 40, 184, data["weekdays"], peak_rgb=BT_INDIGO, bar_rgb=(199, 210, 254), empty_rgb=(241, 245, 249), label_rgb=BT_MUTED, radius=6)

    # Bottom Split: Left 24H Circadian | Right Token Composition + Prism (y=900..1262)
    half_w = (uw - gap) / 2
    rx2 = m + half_w + gap
    base._rounded_card_with_shadow(canvas, (m, 900, m + half_w, 1262), 26, BT_CARD, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 26, 924, "24 小时活跃分布", 19, BT_INK, style="sans", bold=True)
    _text(draw, m + 26, 954, f"高峰时刻 {data['peak_hour']:02d}:00", 13, BT_INDIGO, style="sans", bold=True)
    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    hx1, hx2 = m + 26, m + half_w - 26
    htop, hbot = 998, 1196
    hstep = (hx2 - hx1) / 24
    for hi, hv in enumerate(hvals):
        bx1 = hx1 + hi * hstep + 2
        bx2 = hx1 + (hi + 1) * hstep - 2
        bh = max(6, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 4
        col = BT_INDIGO if hi == data["peak_hour"] else ((199, 210, 254) if hv > 0 else (241, 245, 249))
        draw.rounded_rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), radius=_s(4), fill=(*col, 255))
    for mh in (0, 6, 12, 18, 23):
        _text(draw, hx1 + (mh + 0.5) * hstep, hbot + 14, f"{mh:02d}时", 12, BT_MUTED, style="sans", anchor="ma")

    base._rounded_card_with_shadow(canvas, (rx2, 900, W - m, 1262), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    _paste_asset(canvas, "gflow_bt_prism_cache.jpg", W - m - 118, 912, 96, 96, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx2 + 26, 924, "词元构成与缓存", 19, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(rx2 + 26), _s(958), _s(rx2 + 206), _s(990)), radius=_s(16), fill=(236, 253, 245, 255))
    _text(draw, rx2 + 116, 974, f"缓存命中 {data['cache_pct']}%", 13, BT_EMERALD, style="sans", bold=True, anchor="mm")
    t_parts = [
        ("原始输入", data["input_tokens"], BT_BLUE),
        ("缓存命中", data["cached_tokens"], BT_EMERALD),
        ("模型输出", data["output_tokens"], BT_INDIGO),
        ("推理思考", data["reasoning_tokens"], BT_CORAL),
    ]
    _draw_segmented_bar(draw, rx2 + 26, 1014, half_w - 52, 22, t_parts, radius=8, gap=4.0)
    for i, (lbl, val, col) in enumerate(t_parts):
        ly = 1060 + i * 44
        pct = int(round(100 * val / data["tok_sum"]))
        draw.ellipse((_s(rx2 + 26), _s(ly + 6), _s(rx2 + 38), _s(ly + 18)), fill=(*col, 255))
        _text(draw, rx2 + 50, ly, lbl, 15, BT_INK, style="sans", bold=True)
        _text(draw, W - m - 26, ly + 1, f"{pct}%  ·  {_fmt(val)}", 14, BT_MUTED, style="mono", bold=True, anchor="ra")

    _bt_footer(draw, 3, "右滑查看 04 年度收官 →")
    return canvas


def _bt_page_04(data: dict[str, Any]) -> Image.Image:
    canvas, _ = _bt_base(data, 4, "年度收官")
    m = 46
    gap = 16
    uw = W - 2 * m

    # Top DARK Cosmic Aurora Persona & SSS Rank Hero Card (y=90..374)
    _paste_cover_panel(
        canvas,
        "scene_bento_aurora_mesh.jpg",
        (m, 90, W - m, 374),
        radius=30,
        fallback_rgb=BT_DARK_FALLBACK,
        left_scrim_rgb=(10, 15, 34),
        left_scrim_alpha=155,
        shadow=True,
        border_rgba=(148, 163, 184, 70),
    )
    _alpha_overlay(
        canvas,
        lambda od: (
            od.rounded_rectangle((_s(m + 32), _s(120), _s(m + 206), _s(152)), radius=_s(16), fill=(16, 185, 129, 55), outline=(52, 211, 153, 120), width=_s(1)),
            od.rounded_rectangle((_s(W - m - 238), _s(118), _s(W - m - 26), _s(346)), radius=_s(22), fill=(15, 23, 42, 160), outline=(125, 211, 252, 110), width=_s(1.5)),
        ),
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 119, 136, f"{data['year']} 年度工作签名", 13, (167, 243, 208), style="sans", bold=True, anchor="mm")
    _text(draw, m + 32, 170, _fit(data["personality"], 48, 630, bold=True), 48, BT_WHITE, style="sans", bold=True)
    _text(draw, m + 32, 240, _fit(data["headline"], 15, 650), 15, (203, 213, 225), style="sans")

    chips = [
        (f"词元 {_fmt(data['tokens'])}", (37, 99, 235, 110), (191, 219, 254)),
        (f"{data['sessions']:,} 会话", (79, 70, 229, 110), (199, 210, 254)),
        (f"{data['active_days']} 活跃日", (5, 150, 105, 110), (167, 243, 208)),
    ]
    cx = float(m + 32)
    for label, bg_rgba, fg_c in chips:
        cw = _text_w(label, 14, style="sans", bold=True) + 28
        _alpha_overlay(canvas, lambda od, x0=cx, w0=cw, b0=bg_rgba: od.rounded_rectangle((_s(x0), _s(298), _s(x0 + w0), _s(334)), radius=_s(18), fill=b0))
        draw = ImageDraw.Draw(canvas, "RGBA")
        _text(draw, cx + cw / 2, 316, label, 14, fg_c, style="sans", bold=True, anchor="mm")
        cx += cw + 10

    # Right Glowing SSS Rank Card inside Dark Hero
    rx_box = W - m - 238
    _text(draw, rx_box + 106, 140, "综合战力评级", 13, (125, 211, 252), style="sans", bold=True, anchor="ma")
    _text(draw, rx_box + 106, 220, data["rank_code"], 76, (167, 243, 208), style="display", bold=True, anchor="mm")
    _text(draw, rx_box + 106, 282, data["rank_title"], 15, BT_WHITE, style="sans", bold=True, anchor="ma")
    _text(draw, rx_box + 106, 312, f"五维均分 {data['radar_avg']} / 100", 12, (148, 163, 184), style="mono", anchor="ma")

    # Mid Split: Left 5-Axis Radar Card | Right 2x3 6-Badge Achievement Wall (y=392..940)
    lw = 434
    rx = m + lw + gap
    rw = uw - lw - gap
    base._rounded_card_with_shadow(canvas, (m, 392, m + lw, 940), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 26, 416, "五维能力雷达", 20, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(m + lw - 114), _s(414), _s(m + lw - 24), _s(444)), radius=_s(15), fill=(239, 246, 255, 255))
    _text(draw, m + lw - 69, 429, f"均分 {data['radar_avg']}", 13, BT_BLUE, style="mono", bold=True, anchor="mm")
    _draw_radar_chart(
        canvas,
        m + lw / 2,
        664,
        122,
        data["radar_axes"],
        stroke_rgb=BT_BLUE,
        fill_rgba=(*BT_INDIGO, 62),
        grid_rgb=(196, 206, 222),
        label_rgb=BT_INK,
        score_rgb=BT_BLUE,
        dot_fill_rgb=BT_WHITE,
    )
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + lw / 2, 902, "由本机真实平台、缓存、工具与连击数据合成", 12, BT_FAINT, style="sans", anchor="ma")

    base._rounded_card_with_shadow(canvas, (rx, 392, W - m, 940), 26, BT_CARD_SOLID, BT_BORDER, shadow_alpha=15, shadow_offset=7, shadow_blur=18)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, rx + 26, 416, "年度成就徽章墙", 20, BT_INK, style="sans", bold=True)
    _text(draw, W - m - 26, 420, "已解锁 6 / 6 枚", 13, BT_EMERALD, style="sans", bold=True, anchor="ra")

    b_styles = [
        (BT_BLUE, (239, 246, 255, 255)),
        (BT_EMERALD, (236, 253, 245, 255)),
        (BT_CORAL, (255, 247, 237, 255)),
        (BT_INDIGO, (238, 242, 255, 255)),
        (BT_AMBER, (254, 243, 199, 255)),
        (BT_CYAN, (224, 242, 254, 255)),
    ]
    bw = (rw - 52 - 14) / 2
    bh = 144
    for i, (kind, btitle, bsub) in enumerate(data["badges"]):
        r, c = divmod(i, 2)
        bx = rx + 26 + c * (bw + 14)
        by = 464 + r * (bh + 14)
        col, bg_t = b_styles[i % len(b_styles)]
        draw.rounded_rectangle((_s(bx), _s(by), _s(bx + bw), _s(by + bh)), radius=_s(18), fill=(248, 250, 252, 255), outline=(226, 232, 240, 255), width=_s(1))
        _draw_badge_icon(draw, kind, bx + 34, by + 38, 20, col, bg_t, rounded=True)
        _text(draw, bx + 64, by + 22, f"徽章 0{i + 1}", 11, col, style="sans", bold=True)
        _text(draw, bx + 64, by + 40, _fit(btitle, 15, bw - 76, bold=True), 15, BT_INK, style="sans", bold=True)
        draw.line((_s(bx + 16), _s(by + 88), _s(bx + bw - 16), _s(by + 88)), fill=(226, 232, 240, 255), width=_s(1))
        _text(draw, bx + 16, by + 104, _fit(bsub, 12, bw - 32, bold=True), 12, BT_MUTED, style="sans", bold=True)

    # Bottom Privacy Vault & Summary Verification Card (y=958..1262)
    base._rounded_card_with_shadow(canvas, (m, 958, W - m, 1262), 28, BT_CARD_SOLID, BT_BORDER, shadow_alpha=14, shadow_offset=6, shadow_blur=16)
    _paste_asset(canvas, "motif_bento_vault.jpg", W - m - 248, 984, 224, 224, multiply=False)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.ellipse((_s(m + 30), _s(994), _s(m + 44), _s(1008)), fill=(*BT_EMERALD, 255))
    _text(draw, m + 56, 988, "隐私与本地优先验证", 20, BT_INK, style="sans", bold=True)
    draw.rounded_rectangle((_s(m + 266), _s(986), _s(m + 422), _s(1018)), radius=_s(16), fill=(236, 253, 245, 255))
    _text(draw, m + 344, 1002, "零字节云端上传", 13, BT_EMERALD, style="sans", bold=True, anchor="mm")

    _text(draw, m + 30, 1038, _fit(f"规模换算：{data['analogy_line']}", 15, 680, bold=True), 15, BT_BLUE, style="sans", bold=True)
    draw.line((_s(m + 30), _s(1078), _s(W - m - 270), _s(1078)), fill=BT_BORDER, width=_s(1))

    checks = [
        ("原始文件", "严格只读访问"),
        ("网络状态", "默认完全关闭"),
        ("敏感过滤", "自动跳过密钥凭证"),
        ("输出范围", "仅聚合统计无正文"),
    ]
    for i, (k, v) in enumerate(checks):
        r, c = divmod(i, 2)
        cx = m + 30 + c * 336
        cy = 1098 + r * 54
        _text(draw, cx, cy, k, 12, BT_FAINT, style="sans", bold=True)
        _text(draw, cx, cy + 20, v, 15, BT_INK, style="sans", bold=True)

    _text(draw, m + 30, 1218, f"智能体年鉴 · {data['year']} 本地多智能体使用分析工具 · 永久保存在本机", 13, BT_MUTED, style="sans")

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
    draw.text((pad_x, pad_y), f"{title_str}  ·  高密度年度报告四联版", font=font_title, fill=(242, 245, 248))
    draw.text((cw - pad_x, pad_y + 8), "四联 · 1080×1350 (4:5)", font=font_sub, fill=(148, 163, 184), anchor="ra")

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

    draw.text((margin_x, margin_y), "智能体年鉴 · 三套风格四联全览（高密度升级版）", font=font_title, fill=(242, 245, 248))
    draw.text((width - margin_x, margin_y + 8), "三套风格 × 四页 · 1080×1350", font=font_page, fill=(148, 163, 184), anchor="ra")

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
