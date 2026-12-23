"""High-craft multi-style 4:5 (1080x1350) Chinese-first share-card renderer for Agent Wrapped.

Flagship styles (Editorial, Receipt, BentoLight, plus MinimalDark) rendered at
2x supersampling (2160x2700 -> LANCZOS -> 1080x1350) with native Chinese
typography (NotoSerifSC / NotoSansSC variable weights), rich data widgets,
and bespoke visual accents.
"""
from __future__ import annotations

from functools import lru_cache
import random
import sys
from pathlib import Path
from typing import Any, Mapping

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from storage.paths import resource_root

W, H = 1080, 1350
SCALE = 2
SW, SH = W * SCALE, H * SCALE

ROOT = resource_root()
ASSET_DIR = ROOT / "assets"
BUNDLED_FONT_DIR = ASSET_DIR / "fonts"

THEMES = ("Editorial", "Receipt", "BentoLight", "MinimalDark")
FEATURED_THEMES = ("Editorial", "Receipt", "BentoLight")
LEGACY_THEME_MAP = {
    "Aurora": "Editorial",
    "Cyber": "MinimalDark",
    "Nebula": "BentoLight",
}


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef" for ch in text)


def _cjk_variable_candidates(style: str) -> list[Path]:
    home = Path.home()
    if style == "serif":
        names = ["NotoSerifSC-VF.ttf", "NotoSerifCJK-VF.ttf"]
    else:
        names = ["NotoSansSC-VF.ttf", "NotoSansCJK-VF.ttf"]
    roots = [
        BUNDLED_FONT_DIR,
        Path("C:/Windows/Fonts"),
        home / "Library" / "Fonts",
        Path("/Library/Fonts"),
        home / ".local" / "share" / "fonts",
        Path("/usr/share/fonts/opentype/noto"),
        Path("/usr/share/fonts/truetype/noto"),
    ]
    return [r / n for r in roots for n in names]


def _font_fallback_paths(style: str, bold: bool, cjk: bool) -> list[Path]:
    home = Path.home()
    bundled: list[Path] = []
    if BUNDLED_FONT_DIR.exists():
        if cjk:
            bundled.extend(
                BUNDLED_FONT_DIR / n
                for n in (
                    ("NotoSerifSC-Bold.otf", "NotoSerifSC-Bold.ttf", "NotoSansSC-Bold.otf", "NotoSansSC-Bold.ttf")
                    if bold
                    else ("NotoSerifSC-Regular.otf", "NotoSerifSC-Regular.ttf", "NotoSansSC-Regular.otf", "NotoSansSC-Regular.ttf")
                )
            )
        elif style == "mono":
            bundled.extend(BUNDLED_FONT_DIR / n for n in ("JetBrainsMono-Bold.ttf", "JetBrainsMono-Regular.ttf", "SourceCodePro-Regular.ttf"))

    win = Path("C:/Windows/Fonts")
    mac_sys = Path("/System/Library/Fonts")
    mac_sup = mac_sys / "Supplemental"
    mac_lib = Path("/Library/Fonts")
    lin_usr = Path("/usr/share/fonts")
    lin_loc = home / ".local" / "share" / "fonts"

    if cjk:
        if style == "serif":
            candidates = [
                *bundled,
                win / ("simsunb.ttf" if bold else "simsun.ttc"),
                win / ("msyhbd.ttc" if bold else "msyh.ttc"),
                win / ("Dengb.ttf" if bold else "Deng.ttf"),
                mac_sup / "Songti.ttc",
                mac_sys / "STHeiti Medium.ttc",
                mac_sys / "PingFang.ttc",
                mac_sys / "Hiragino Sans GB.ttc",
                lin_usr / "opentype/noto/NotoSerifCJK-Bold.ttc" if bold else lin_usr / "opentype/noto/NotoSerifCJK-Regular.ttc",
                lin_usr / "opentype/noto/NotoSansCJK-Bold.ttc" if bold else lin_usr / "opentype/noto/NotoSansCJK-Regular.ttc",
                lin_usr / "truetype/noto/NotoSansCJK-Bold.ttc" if bold else lin_usr / "truetype/noto/NotoSansCJK-Regular.ttc",
                lin_usr / "truetype/wqy/wqy-zenhei.ttc",
                lin_usr / "truetype/wqy/wqy-microhei.ttc",
                lin_loc / "NotoSansSC-Regular.ttf",
            ]
        else:
            candidates = [
                *bundled,
                win / ("msyhbd.ttc" if bold else "msyh.ttc"),
                win / ("Dengb.ttf" if bold else "Deng.ttf"),
                win / "simhei.ttf",
                mac_sys / "PingFang.ttc",
                mac_sys / "Hiragino Sans GB.ttc",
                mac_sys / "STHeiti Medium.ttc",
                mac_sup / "Arial Unicode.ttf",
                lin_usr / "opentype/noto/NotoSansCJK-Bold.ttc" if bold else lin_usr / "opentype/noto/NotoSansCJK-Regular.ttc",
                lin_usr / "truetype/noto/NotoSansCJK-Bold.ttc" if bold else lin_usr / "truetype/noto/NotoSansCJK-Regular.ttc",
                lin_usr / "truetype/wqy/wqy-zenhei.ttc",
                lin_usr / "truetype/wqy/wqy-microhei.ttc",
                lin_usr / "truetype/arphic/uming.ttc",
                lin_loc / "NotoSansSC-Regular.ttf",
            ]
    elif style == "serif":
        candidates = [
            *bundled,
            win / ("georgiab.ttf" if bold else "georgia.ttf"),
            win / "georgia.ttf",
            mac_sup / ("Georgia Bold.ttf" if bold else "Georgia.ttf"),
            mac_sup / "Times New Roman.ttf",
            lin_usr / ("truetype/liberation/LiberationSerif-Bold.ttf" if bold else "truetype/liberation/LiberationSerif-Regular.ttf"),
            lin_usr / ("truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "truetype/dejavu/DejaVuSerif.ttf"),
        ]
    elif style == "mono":
        candidates = [
            *bundled,
            win / ("consolab.ttf" if bold else "SourceCodePro-Regular.ttf"),
            win / "consola.ttf",
            mac_sys / "Menlo.ttc",
            mac_sys / "Monaco.ttf",
            mac_lib / "SF-Mono-Regular.otf",
            lin_usr / ("truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "truetype/dejavu/DejaVuSansMono.ttf"),
            lin_usr / ("truetype/liberation/LiberationMono-Bold.ttf" if bold else "truetype/liberation/LiberationMono-Regular.ttf"),
        ]
    elif style == "display":
        candidates = [
            *bundled,
            win / "bahnschrift.ttf",
            win / "segoeuib.ttf",
            win / "arialbd.ttf",
            mac_sys / "SFNS.ttf",
            mac_sys / "HelveticaNeue.ttc",
            mac_sup / "Arial Bold.ttf",
            lin_usr / "truetype/dejavu/DejaVuSans-Bold.ttf",
            lin_usr / "truetype/liberation/LiberationSans-Bold.ttf",
        ]
    else:
        candidates = [
            *bundled,
            win / ("segoeuib.ttf" if bold else "segoeui.ttf"),
            win / "bahnschrift.ttf",
            win / ("arialbd.ttf" if bold else "arial.ttf"),
            mac_sys / "SFNS.ttf",
            mac_sys / "HelveticaNeue.ttc",
            mac_sup / ("Arial Bold.ttf" if bold else "Arial.ttf"),
            lin_usr / ("truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "truetype/dejavu/DejaVuSans.ttf"),
            lin_usr / ("truetype/liberation/LiberationSans-Bold.ttf" if bold else "truetype/liberation/LiberationSans-Regular.ttf"),
        ]

    candidates.append(
        lin_usr / ("truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "truetype/dejavu/DejaVuSans.ttf")
    )
    return candidates


def font_diagnostics() -> dict[str, Any]:
    """Inspect resolved font paths on the current OS for `cli.py doctor`."""
    cjk_path = next((p for p in [*_cjk_variable_candidates("sans"), *_font_fallback_paths("sans", False, True)] if p.exists()), None)
    latin_path = next((p for p in _font_fallback_paths("sans", False, False) if p.exists()), None)
    mono_path = next((p for p in _font_fallback_paths("mono", False, False) if p.exists()), None)
    return {
        "platform": sys.platform,
        "cjk_font": str(cjk_path) if cjk_path else None,
        "latin_font": str(latin_path) if latin_path else None,
        "mono_font": str(mono_path) if mono_path else None,
        "assets_dir_exists": ASSET_DIR.exists(),
    }


@lru_cache(maxsize=256)
def _load_font_cached(
    size: int,
    style: str,
    bold: bool,
    cjk: bool,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    px = max(10, int(size * SCALE))

    if cjk:
        for vf in _cjk_variable_candidates(style):
            if vf.exists():
                try:
                    f = ImageFont.truetype(str(vf), px)
                    f.set_variation_by_axes([750 if bold else 450] if style == "serif" else [700 if bold else 420])
                    return f
                except Exception:
                    pass
        if style == "serif":
            for vf_sans in _cjk_variable_candidates("sans"):
                if vf_sans.exists():
                    try:
                        f = ImageFont.truetype(str(vf_sans), px)
                        f.set_variation_by_axes([700 if bold else 420])
                        return f
                    except Exception:
                        pass

    for p in _font_fallback_paths(style, bold, cjk):
        if p.exists():
            try:
                return ImageFont.truetype(str(p), px)
            except OSError:
                continue
    return ImageFont.load_default()


def _load_font(
    size: int,
    style: str = "sans",
    bold: bool = False,
    text: str = "",
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return _load_font_cached(size, style, bold, _has_cjk(text))


def _s(v: float) -> int:
    return int(round(v * SCALE))


def _text(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    value: Any,
    size: int,
    fill: tuple[int, ...],
    style: str = "sans",
    bold: bool = False,
    anchor: str = "la",
) -> None:
    s = str(value)
    font = _load_font(size, style=style, bold=bold, text=s)
    draw.text((_s(x), _s(y)), s, font=font, fill=fill, anchor=anchor)


def _text_w(text: str, size: int, style: str = "sans", bold: bool = False) -> float:
    font = _load_font(size, style=style, bold=bold, text=text)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    return probe.textlength(text, font=font) / SCALE


def _fit(text: str, size: int, max_w: float, style: str = "sans", bold: bool = False) -> str:
    s = str(text or "")
    font = _load_font(size, style=style, bold=bold, text=s)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    limit = _s(max_w)
    if probe.textlength(s, font=font) <= limit:
        return s
    while len(s) > 2 and probe.textlength(s + "…", font=font) > limit:
        s = s[:-1]
    return s + "…"


def _fmt_compact(value: int | float, locale: str = "zh") -> str:
    """Format compact numbers according to card language (`zh`: 万/亿/万亿, `en`: K/M/B/T)."""
    n = float(value or 0)
    sign = "-" if n < 0 else ""
    a = abs(n)
    if str(locale or "zh").lower().startswith("en"):
        if a >= 1_000_000_000_000:
            return f"{sign}{a / 1_000_000_000_000:.2f}T" if a < 10_000_000_000_000 else f"{sign}{a / 1_000_000_000_000:.1f}T"
        if a >= 1_000_000_000:
            return f"{sign}{a / 1_000_000_000:.2f}B" if a < 10_000_000_000 else f"{sign}{a / 1_000_000_000:.1f}B"
        if a >= 1_000_000:
            return f"{sign}{a / 1_000_000:.2f}M" if a < 10_000_000 else f"{sign}{a / 1_000_000:.1f}M"
        if a >= 10_000:
            return f"{sign}{a / 1_000:.1f}K"
        return f"{sign}{int(round(a)):,}"

    # Chinese myriad scale: 万 (10^4), 亿 (10^8), 万亿 (10^12)
    if a >= 1_000_000_000_000:
        v = a / 1_000_000_000_000
        return f"{sign}{v:.2f}万亿" if v < 10 else f"{sign}{v:.1f}万亿"
    if a >= 100_000_000:
        v = a / 100_000_000
        if v >= 1000:
            return f"{sign}{v:.0f}亿"
        if v >= 10:
            return f"{sign}{v:.1f}亿"
        return f"{sign}{v:.2f}亿"
    if a >= 10_000:
        v = a / 10_000
        if v >= 100:
            return f"{sign}{v:.0f}万"
        if v >= 10:
            return f"{sign}{v:.1f}万"
        return f"{sign}{v:.2f}万"
    return f"{sign}{int(round(a)):,}"


def _extract_metrics(report: Mapping[str, Any]) -> dict[str, Any]:
    year = int(report.get("year") or 2026)
    sessions = int(report.get("session_count") or report.get("conversation_count") or 0)
    messages = int(report.get("message_count") or 0)
    tokens = int(report.get("total_tokens") or 0)
    active_days = int(report.get("active_days") or 0)
    tool_calls = int(report.get("tool_call_count") or 0)
    longest_streak = int(report.get("longest_streak") or 0)
    busiest_date = str(report.get("busiest_date") or "")
    personality = str(report.get("personality") or "")
    headline = str(report.get("headline") or "")
    achievements = [str(item) for item in (report.get("achievements") or []) if item]

    rows: list[dict[str, Any]] = []
    if isinstance(report.get("agent_comparison"), list) and report["agent_comparison"]:
        for item in report["agent_comparison"]:
            rows.append(
                {
                    "agent": str(item.get("agent") or "未知"),
                    "sessions": int(item.get("session_count") or 0),
                    "messages": int(item.get("message_count") or 0),
                    "tokens": int(item.get("total_tokens") or 0),
                    "tools": int(item.get("tool_call_count") or 0),
                    "models": list(item.get("top_models") or []),
                }
            )
    else:
        agents_map = report.get("agents") or {}
        tok_map = report.get("tokens_by_agent") or {}
        msg_map = report.get("messages_by_agent") or {}
        tool_map = report.get("tools_by_agent") or {}
        for name, cnt in sorted(agents_map.items(), key=lambda kv: kv[1], reverse=True):
            rows.append(
                {
                    "agent": str(name),
                    "sessions": int(cnt or 0),
                    "messages": int(msg_map.get(name, 0) or 0),
                    "tokens": int(tok_map.get(name, 0) or 0),
                    "tools": int(tool_map.get(name, 0) or 0),
                    "models": [],
                }
            )
    rows.sort(key=lambda r: (r["sessions"], r["tokens"]), reverse=True)
    if not sessions and rows:
        sessions = sum(r["sessions"] for r in rows)
    if not messages and rows:
        messages = sum(r["messages"] for r in rows)
    if not tokens and rows:
        tokens = sum(r["tokens"] for r in rows)
    if not tool_calls and rows:
        tool_calls = sum(r["tools"] for r in rows)

    in_tok = int(report.get("input_tokens") or 0)
    out_tok = int(report.get("output_tokens") or 0)
    cached_tok = int(report.get("cached_input_tokens") or 0)
    reason_tok = int(report.get("reasoning_tokens") or 0)
    if tokens > 0 and (in_tok + out_tok + cached_tok + reason_tok) == 0:
        in_tok = int(tokens * 0.34)
        cached_tok = int(tokens * 0.38)
        out_tok = int(tokens * 0.22)
        reason_tok = max(0, tokens - in_tok - cached_tok - out_tok)

    monthly_raw = report.get("monthly") or {}
    monthly_vals = [0] * 12
    if isinstance(monthly_raw, Mapping):
        for k, v in monthly_raw.items():
            ks = str(k)
            try:
                m = int(ks.split("-")[1]) if "-" in ks else int(ks)
                if 1 <= m <= 12:
                    monthly_vals[m - 1] += int(v or 0)
            except ValueError:
                continue

    hourly_raw = report.get("hours") or report.get("hourly") or {}
    hourly_vals = [0] * 24
    if isinstance(hourly_raw, Mapping):
        for k, v in hourly_raw.items():
            try:
                hr = int(str(k).split(":")[0])
                if 0 <= hr < 24:
                    hourly_vals[hr] += int(v or 0)
            except ValueError:
                continue
    elif isinstance(hourly_raw, list) and len(hourly_raw) == 24:
        hourly_vals = [int(x or 0) for x in hourly_raw]

    peak_hour = max(range(24), key=lambda h: hourly_vals[h]) if any(hourly_vals) else 22

    top_models: list[str] = []
    if isinstance(report.get("top_models"), list):
        top_models = [str(x) for x in report["top_models"] if x][:4]
    if not top_models:
        for r in rows:
            for m in r.get("models", []):
                if m and m not in top_models:
                    top_models.append(m)
    top_models = top_models[:4]

    top_tools: list[tuple[str, int]] = []
    raw_tools = report.get("top_tools")
    if isinstance(raw_tools, Mapping):
        top_tools = sorted(((str(k), int(v or 0)) for k, v in raw_tools.items()), key=lambda x: x[1], reverse=True)[:4]
    elif isinstance(raw_tools, list):
        for item in raw_tools[:4]:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                top_tools.append((str(item[0]), int(item[1] or 0)))
            elif isinstance(item, Mapping):
                top_tools.append((str(item.get("name", "")), int(item.get("count", 0) or 0)))

    top_agent = rows[0]["agent"] if rows else str(report.get("top_agent") or "—")
    return {
        "year": year,
        "sessions": sessions,
        "messages": messages,
        "tokens": tokens,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cached_tokens": cached_tok,
        "reasoning_tokens": reason_tok,
        "active_days": active_days,
        "tool_calls": tool_calls,
        "longest_streak": longest_streak,
        "busiest_date": busiest_date,
        "personality": personality,
        "headline": headline,
        "achievements": achievements[:5],
        "agent_count": len(rows) or int(report.get("agent_count") or 0),
        "top_agent": top_agent,
        "agents": rows[:5],
        "monthly": monthly_vals,
        "hourly": hourly_vals,
        "peak_hour": peak_hour,
        "top_models": top_models,
        "top_tools": top_tools,
    }


def _add_subtle_grain(img: Image.Image, strength: int = 4, seed: int = 42) -> Image.Image:
    rnd = random.Random(seed)
    w, h = img.size
    tile_w, tile_h = 160, 160
    noise = Image.new("L", (tile_w, tile_h))
    noise.putdata([128 + rnd.randint(-strength, strength) for _ in range(tile_w * tile_h)])
    tiled = Image.new("L", (w, h))
    for y in range(0, h, tile_h):
        for x in range(0, w, tile_w):
            tiled.paste(noise, (x, y))
    rgb_noise = Image.merge("RGB", (tiled, tiled, tiled))
    return ImageChops.soft_light(img.convert("RGB"), rgb_noise).convert("RGBA")


def _paste_soft_vignette(
    canvas: Image.Image,
    motif: Image.Image,
    dest_xy: tuple[int, int],
    size: tuple[int, int],
    multiply: bool = False,
) -> None:
    resized = ImageOps.fit(motif.convert("RGB"), size, method=Image.Resampling.LANCZOS)
    mw, mh = size
    mask = Image.new("L", (mw, mh), 255)
    mdraw = ImageDraw.Draw(mask)
    edge = max(16, int(min(mw, mh) * 0.14))
    for i in range(edge):
        alpha = int(255 * (i / edge))
        mdraw.rectangle((i, i, mw - 1 - i, mh - 1 - i), outline=alpha)
    mask = mask.filter(ImageFilter.GaussianBlur(edge * 0.35))

    x0, y0 = dest_xy
    if multiply:
        c0 = resized.getpixel((4, 4))
        lut_r = [min(255, int(round(i * 255 / max(1, c0[0])))) for i in range(256)]
        lut_g = [min(255, int(round(i * 255 / max(1, c0[1])))) for i in range(256)]
        lut_b = [min(255, int(round(i * 255 / max(1, c0[2])))) for i in range(256)]
        r_ch, g_ch, b_ch = resized.split()
        norm_motif = Image.merge("RGB", (r_ch.point(lut_r), g_ch.point(lut_g), b_ch.point(lut_b)))
        region = canvas.crop((x0, y0, x0 + mw, y0 + mh)).convert("RGB")
        blended = ImageChops.multiply(region, norm_motif)
        out = Image.composite(blended, region, mask).convert("RGBA")
        canvas.paste(out, (x0, y0))
    else:
        rgba = resized.convert("RGBA")
        rgba.putalpha(mask)
        canvas.alpha_composite(rgba, (x0, y0))


def _rounded_card_with_shadow(
    canvas: Image.Image,
    box: tuple[float, float, float, float],
    radius: float,
    fill: tuple[int, ...],
    outline: tuple[int, ...] | None = None,
    shadow_alpha: int = 16,
    shadow_offset: float = 6,
    shadow_blur: float = 16,
) -> None:
    x1, y1, x2, y2 = (_s(c) for c in box)
    r = _s(radius)
    if shadow_alpha > 0:
        shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow_layer, "RGBA")
        off = _s(shadow_offset)
        sdraw.rounded_rectangle((x1, y1 + off, x2, y2 + off), radius=r, fill=(15, 23, 42, shadow_alpha))
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(_s(shadow_blur)))
        canvas.alpha_composite(shadow_layer)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rounded_rectangle((x1, y1, x2, y2), radius=r, fill=fill, outline=outline, width=max(1, _s(1)) if outline else 0)


def _draw_donut(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    slices: list[tuple[float, tuple[int, int, int]]],
    bg_fill: tuple[int, int, int],
    gap_deg: float = 2.5,
) -> None:
    total = sum(v for v, _ in slices) or 1.0
    bbox = (_s(cx - outer_r), _s(cy - outer_r), _s(cx + outer_r), _s(cy + outer_r))
    start = -90.0
    for val, color in slices:
        if val <= 0:
            continue
        sweep = 360.0 * (val / total)
        eff_gap = min(gap_deg, sweep * 0.25) if len(slices) > 1 else 0.0
        draw.pieslice(bbox, start=start + eff_gap / 2, end=start + sweep - eff_gap / 2, fill=(*color, 255))
        start += sweep
    hole = (_s(cx - inner_r), _s(cy - inner_r), _s(cx + inner_r), _s(cy + inner_r))
    draw.ellipse(hole, fill=(*bg_fill, 255))


def _draw_crop_marks(draw: ImageDraw.ImageDraw, color: tuple[int, int, int]) -> None:
    ln = 16
    offset = 24
    for x, y in ((offset, offset), (W - offset, offset), (offset, H - offset), (W - offset, H - offset)):
        draw.line((_s(x - ln / 2), _s(y), _s(x + ln / 2), _s(y)), fill=(*color, 180), width=_s(1))
        draw.line((_s(x), _s(y - ln / 2), _s(x), _s(y + ln / 2)), fill=(*color, 180), width=_s(1))


# ======================================================================
# THEME 1: Editorial (瑞士杂志 / 典藏印艺中文版)
# ======================================================================
def _render_editorial(data: dict[str, Any]) -> Image.Image:
    paper = (244, 240, 232)
    ink = (22, 22, 20)
    muted = (106, 101, 92)
    faint = (156, 150, 139)
    rule = (206, 200, 189)
    vermilion = (217, 74, 39)
    cobalt = (34, 78, 156)
    forest = (38, 108, 76)
    ochre = (182, 134, 58)

    canvas = Image.new("RGBA", (SW, SH), (*paper, 255))
    canvas = _add_subtle_grain(canvas, strength=4, seed=101)

    emblem_path = ASSET_DIR / "motif_swiss_editorial.jpg"
    if emblem_path.exists():
        try:
            emblem = Image.open(emblem_path)
            _paste_soft_vignette(canvas, emblem, (_s(620), _s(118)), (_s(395), _s(395)), multiply=True)
        except OSError:
            pass

    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 68
    _draw_crop_marks(draw, faint)

    # Masthead + 5-color Swiss ink calibration bar
    draw.line((_s(m), _s(54), _s(W - m), _s(54)), fill=(*ink, 255), width=_s(3))
    _text(draw, m, 66, "AGENT WRAPPED", 16, ink, style="mono", bold=True)
    _text(draw, W / 2 - 36, 65, f"{data['year']} 年度典藏号", 14, muted, style="sans", bold=True, anchor="ma")
    for i, col in enumerate((ink, vermilion, cobalt, forest, ochre)):
        sx = W - m - 188 + i * 16
        draw.rectangle((_s(sx), _s(69), _s(sx + 11), _s(80)), fill=(*col, 255))
    _text(draw, W - m, 65, "本地档案", 14, vermilion, style="sans", bold=True, anchor="ra")
    draw.line((_s(m), _s(96), _s(W - m), _s(96)), fill=(*rule, 255), width=_s(1))

    # Hero Masthead (NotoSerifSC Bold editorial typography)
    _text(draw, m, 122, "年度使用遥测  //  纯本地离线版", 14, vermilion, style="sans", bold=True)
    _text(draw, m, 156, "多 Agent", 60, ink, style="serif", bold=True)
    _text(draw, m, 232, "年度使用档案。", 56, ink, style="serif", bold=True)
    _text(draw, m, 314, "本地日志与 SQLite 统一解析 · 零云端上传", 16, muted, style="sans")

    # Hero Metric + Streak Badge
    _text(draw, m, 366, "累计处理 TOKEN 总量", 13, muted, style="sans", bold=True)
    _text(draw, m, 392, _fmt_compact(data["tokens"]), 82, ink, style="display", bold=True)
    tag_x = m + 258
    if data["longest_streak"]:
        draw.rectangle((_s(tag_x), _s(404), _s(tag_x + 150), _s(432)), fill=(*vermilion, 255))
        _text(draw, tag_x + 75, 418, f"连续活跃 {data['longest_streak']} 天", 13, paper, style="sans", bold=True, anchor="mm")
    _text(draw, tag_x, 444, f"主力：{data['top_agent']}", 15, ink, style="sans", bold=True)

    _text(draw, 818, 488, "图 01 — 孔版印艺年度徽章", 12, faint, style="sans", anchor="ma")

    # 4-Column KPI Strip
    draw.line((_s(m), _s(516), _s(W - m), _s(516)), fill=(*ink, 255), width=_s(2))
    kpis = [
        ("总会话数", f"{data['sessions']:,}"),
        ("消息轮次", f"{data['messages']:,}"),
        ("工具调用", f"{data['tool_calls']:,}"),
        ("活跃天数", f"{data['active_days']:,}"),
    ]
    col_w = (W - 2 * m) / 4
    for i, (lbl, val) in enumerate(kpis):
        cx = m + i * col_w
        if i > 0:
            draw.line((_s(cx - 14), _s(532), _s(cx - 14), _s(610)), fill=(*rule, 255), width=_s(1))
        _text(draw, cx, 530, lbl, 13, muted, style="sans", bold=True)
        _text(draw, cx, 558, val, 42, ink, style="display", bold=True)
    draw.line((_s(m), _s(624), _s(W - m), _s(624)), fill=(*rule, 255), width=_s(1))

    # 01 / TOKEN 构成与缓存
    _text(draw, m, 640, "01 / TOKEN 构成与缓存", 14, ink, style="sans", bold=True)
    tok_parts = [
        ("输入", data["input_tokens"], ink),
        ("缓存", data["cached_tokens"], vermilion),
        ("输出", data["output_tokens"], cobalt),
        ("推理", data["reasoning_tokens"], forest),
    ]
    tok_sum = sum(v for _, v, _ in tok_parts) or 1
    cache_pct = int(round(100 * data["cached_tokens"] / tok_sum))
    _text(draw, W - m, 640, f"缓存命中率  {cache_pct}%", 14, vermilion, style="sans", bold=True, anchor="ra")

    bar_x, bar_y, bar_w, bar_h = m, 672, W - 2 * m, 18
    active_tp = [(v, c) for _, v, c in tok_parts if v > 0]
    if active_tp:
        raw_ws = [max(8.0, bar_w * (v / tok_sum)) for v, _ in active_tp]
        sc = (bar_w - 2.0 * (len(active_tp) - 1)) / sum(raw_ws)
        cur_x = float(bar_x)
        for idx, ((_, col), sw) in enumerate(zip(active_tp, [w * sc for w in raw_ws])):
            x2 = (bar_x + bar_w) if idx == len(active_tp) - 1 else min(bar_x + bar_w, cur_x + sw)
            if x2 > cur_x + 0.5:
                draw.rectangle((_s(cur_x), _s(bar_y), _s(x2), _s(bar_y + bar_h)), fill=(*col, 255))
            cur_x = x2 + 2.0

    lx = float(m)
    for lbl, val, col in tok_parts:
        pct = int(round(100 * val / tok_sum))
        draw.rectangle((_s(lx), _s(704), _s(lx + 10), _s(714)), fill=(*col, 255))
        cap = f"{lbl} {pct}% ({_fmt_compact(val)})"
        _text(draw, lx + 16, 700, cap, 13, muted, style="sans")
        lx += _text_w(cap, 13, style="sans") + 38

    draw.line((_s(m), _s(732), _s(W - m), _s(732)), fill=(*rule, 255), width=_s(1))

    # 02 / 各 AGENT 使用分布
    _text(draw, m, 746, "02 / 各 AGENT 使用分布", 14, ink, style="sans", bold=True)
    _text(draw, W - m, 747, f"{data['agent_count']} 个活跃 Agent · 会话 / 工具 / Token", 13, muted, style="sans", anchor="ra")

    agents = data["agents"]
    bar_colors = [vermilion, ink, cobalt, forest, ochre]
    max_sess = max((a["sessions"] for a in agents), default=1) or 1
    tot_sess = sum(a["sessions"] for a in agents) or 1
    for i, item in enumerate(agents[:5]):
        y = 784 + i * 44
        col = bar_colors[i % len(bar_colors)]
        pct = int(round(100 * item["sessions"] / tot_sess))
        _text(draw, m, y, _fit(item["agent"], 18, 185, bold=True), 18, ink, style="sans", bold=True)
        bx1, bx2 = 270, 650
        bw = max(10, int((bx2 - bx1) * item["sessions"] / max_sess))
        draw.rectangle((_s(bx1), _s(y + 7), _s(bx2), _s(y + 19)), fill=(228, 222, 212, 255))
        draw.rectangle((_s(bx1), _s(y + 7), _s(bx1 + bw), _s(y + 19)), fill=(*col, 255))
        _text(draw, 774, y + 1, f"{item['sessions']:,}次 ({pct}%)", 13, ink, style="sans", bold=True, anchor="ra")
        _text(draw, 892, y + 1, f"{item['tools']:,}次工具", 13, muted, style="sans", anchor="ra")
        _text(draw, W - m, y + 2, _fmt_compact(item["tokens"]), 14, ink, style="mono", bold=True, anchor="ra")

    # 03 / 分栏数据区 (月度趋势 | 24小时节律与模型工具)
    sec3 = 1020
    draw.line((_s(m), _s(sec3 - 14), _s(W - m), _s(sec3 - 14)), fill=(*rule, 255), width=_s(1))
    mid_split = 576
    draw.line((_s(mid_split), _s(sec3 - 2), _s(mid_split), _s(1254)), fill=(*rule, 255), width=_s(1))

    # Left: 03A 月度活跃趋势
    _text(draw, m, sec3 - 2, "03A / 月度活跃趋势", 14, ink, style="sans", bold=True)
    if data["busiest_date"]:
        _text(draw, mid_split - 24, sec3, f"最高峰 {data['busiest_date']}", 12, vermilion, style="sans", bold=True, anchor="ra")

    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    mx1, mx2 = m, mid_split - 24
    mtop, mbot = sec3 + 38, sec3 + 190
    mstep = (mx2 - mx1) / 12
    for i, v in enumerate(mvals):
        cx1 = mx1 + i * mstep + 4
        cx2 = mx1 + (i + 1) * mstep - 4
        bh = max(5, int((mbot - mtop) * (v / mpeak))) if v > 0 else 3
        col = vermilion if (v == mpeak and v > 0) else (ink if v > 0 else rule)
        draw.rectangle((_s(cx1), _s(mbot - bh), _s(cx2), _s(mbot)), fill=(*col, 255))
        _text(draw, (cx1 + cx2) / 2, mbot + 10, f"{i + 1}月", 11, muted, style="sans", anchor="ma")

    # Right: 03B 24小时节律 + 常用模型与工具
    rx = mid_split + 24
    _text(draw, rx, sec3 - 2, "03B / 24 小时节律", 14, ink, style="sans", bold=True)
    _text(draw, W - m, sec3, f"高峰 {data['peak_hour']:02d}:00", 12, cobalt, style="sans", bold=True, anchor="ra")

    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    hx1, hx2 = rx, W - m
    htop, hbot = sec3 + 34, sec3 + 104
    hstep = (hx2 - hx1) / 24
    for h_i, hv in enumerate(hvals):
        bx1 = hx1 + h_i * hstep + 1.5
        bx2 = hx1 + (h_i + 1) * hstep - 1.5
        bh = max(3, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 2
        col = cobalt if h_i == data["peak_hour"] else (ink if hv > 0 else rule)
        draw.rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), fill=(*col, 255))
    for mark_h in (0, 6, 12, 18, 23):
        mx_pos = hx1 + (mark_h + 0.5) * hstep
        _text(draw, mx_pos, hbot + 6, f"{mark_h:02d}时", 10, faint, style="sans", anchor="ma")

    _text(draw, rx, sec3 + 130, "常用模型与高频工具", 13, muted, style="sans", bold=True)
    tags: list[tuple[str, tuple[int, int, int]]] = []
    for mod in data["top_models"][:3]:
        tags.append((mod, ink))
    for tname, tcnt in data["top_tools"][:3]:
        tags.append((f"{tname} · {tcnt}次", forest))

    tx, ty = float(rx), float(sec3 + 158)
    for label, border_col in tags:
        tw = _text_w(label, 12, style="sans", bold=True) + 20
        if tx + tw > W - m + 2:
            tx = float(rx)
            ty += 32
        if ty > 1236:
            break
        draw.rectangle((_s(tx), _s(ty), _s(tx + tw), _s(ty + 25)), outline=(*border_col, 220), width=_s(1))
        _text(draw, tx + tw / 2, ty + 12.5, label, 12, border_col, style="sans", bold=True, anchor="mm")
        tx += tw + 8

    # Colophon Footer
    draw.line((_s(m), _s(1272), _s(W - m), _s(1272)), fill=(*ink, 255), width=_s(2))
    _text(draw, m, 1288, "本地优先 · 只读解析 · 零云端上传", 13, muted, style="sans")
    _text(draw, W - m, 1288, "AGENT WRAPPED / 典藏印艺版", 13, ink, style="sans", bold=True, anchor="ra")
    return canvas


# ======================================================================
# THEME 3: Receipt (复古热敏小票 / 极客中文账单版)
# ======================================================================
def _render_receipt(data: dict[str, Any]) -> Image.Image:
    desk = (224, 219, 209)
    paper = (252, 250, 245)
    ink = (25, 25, 23)
    muted = (106, 102, 94)
    faint = (156, 150, 140)
    stamp_red = (186, 50, 42)
    stamp_blue = (36, 78, 134)

    canvas = Image.new("RGBA", (SW, SH), (*desk, 255))
    canvas = _add_subtle_grain(canvas, strength=5, seed=303)

    rx1, rx2 = 96, W - 96
    ry1, ry2 = 48, H - 48
    tooth_w = 18
    tooth_h = 10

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

    shadow = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(shadow, "RGBA").polygon([(px + _s(7), py + _s(12)) for px, py in poly], fill=(38, 33, 26, 44))
    shadow = shadow.filter(ImageFilter.GaussianBlur(_s(18)))
    canvas.alpha_composite(shadow)

    paper_layer = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(paper_layer, "RGBA").polygon(poly, fill=(*paper, 255))
    canvas.alpha_composite(paper_layer)

    emblem_path = ASSET_DIR / "motif_receipt_emblem.jpg"
    header_y = 82
    if emblem_path.exists():
        try:
            emblem = Image.open(emblem_path).convert("RGB")
            gray = emblem.convert("L")
            inv = ImageOps.invert(gray)
            bbox = inv.point(lambda p: 255 if p > 35 else 0).getbbox()
            if bbox:
                pad_px = max(12, int((bbox[2] - bbox[0]) * 0.14))
                crop_box = (
                    max(0, bbox[0] - pad_px),
                    max(0, bbox[1] - pad_px),
                    min(emblem.width, bbox[2] + pad_px),
                    min(emblem.height, bbox[3] + pad_px),
                )
                emblem = emblem.crop(crop_box)
            _paste_soft_vignette(canvas, emblem, (_s(W / 2 - 44), _s(68)), (_s(88), _s(78)), multiply=True)
            header_y = 156
        except OSError:
            pass

    draw = ImageDraw.Draw(canvas, "RGBA")
    pad_l, pad_r = rx1 + 52, rx2 - 52
    mid_x = (rx1 + rx2) / 2

    def dashed(y_pos: float, char: str = "-") -> None:
        line = (char + " ") * 39
        _text(draw, mid_x, y_pos, line.strip(), 13, faint, style="mono", anchor="ma")

    # Header
    _text(draw, mid_x, header_y, "***  AGENT WRAPPED  ***", 24, ink, style="mono", bold=True, anchor="ma")
    _text(draw, mid_x, header_y + 34, "本地多 AGENT 年度使用账单", 15, muted, style="sans", bold=True, anchor="ma")
    _text(draw, mid_x, header_y + 58, f"{data['year']} 年度 · SQLite 本地索引 · 断网运行", 12, faint, style="sans", anchor="ma")

    # Circular indigo vintage audit stamp upper-right (Chinese)
    cstamp = Image.new("RGBA", (_s(134), _s(134)), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cstamp, "RGBA")
    cd.ellipse((_s(6), _s(6), _s(128), _s(128)), outline=(*stamp_blue, 175), width=_s(3))
    cd.ellipse((_s(13), _s(13), _s(121), _s(121)), outline=(*stamp_blue, 120), width=_s(1))
    _text(cd, 67, 43, "本地核验", 14, (*stamp_blue, 195), style="sans", bold=True, anchor="mm")
    _text(cd, 67, 67, str(data["year"]), 20, (*stamp_blue, 200), style="mono", bold=True, anchor="mm")
    _text(cd, 67, 92, "离线归档", 12, (*stamp_blue, 175), style="sans", bold=True, anchor="mm")
    cstamp_rot = cstamp.rotate(-14, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(cstamp_rot, (_s(pad_r - 126), _s(70)))
    draw = ImageDraw.Draw(canvas, "RGBA")

    y = header_y + 84
    dashed(y, "=")
    y += 22

    # 2x2 Compact Terminal Metadata
    meta_rows = [
        ("主力搭档：", data["top_agent"], "最长连击：", f"{data['longest_streak']} 天"),
        ("活跃天数：", f"{data['active_days']} 天", "活跃高峰：", f"{data['peak_hour']:02d}:00"),
    ]
    for l1, v1, l2, v2 in meta_rows:
        _text(draw, pad_l, y, f"{l1}{v1}", 14, ink, style="sans", bold=True)
        _text(draw, pad_r, y, f"{l2}{v2}", 14, muted, style="sans", bold=True, anchor="ra")
        y += 26

    y += 2
    dashed(y, "-")
    y += 18

    # Itemized Agent Ledger
    _text(draw, pad_l, y, "次数   AGENT 平台", 13, muted, style="sans", bold=True)
    _text(draw, pad_r - 235, y, "消息", 13, muted, style="sans", bold=True, anchor="ra")
    _text(draw, pad_r - 125, y, "工具", 13, muted, style="sans", bold=True, anchor="ra")
    _text(draw, pad_r, y, "TOKEN", 13, muted, style="mono", bold=True, anchor="ra")
    y += 22
    dashed(y, "-")
    y += 18

    tot_s = sum(a["sessions"] for a in data["agents"]) or 1
    for item in data["agents"][:5]:
        qty = f"{item['sessions']:03d}x"
        pct = int(round(100 * item["sessions"] / tot_s))
        name = _fit(item["agent"], 17, 280, style="mono", bold=True)
        _text(draw, pad_l, y, f"{qty}  {name}", 17, ink, style="mono", bold=True)
        _text(draw, pad_r - 235, y, f"{item['messages']:,}", 15, muted, style="mono", anchor="ra")
        _text(draw, pad_r - 125, y, f"{item['tools']:,}", 15, muted, style="mono", anchor="ra")
        _text(draw, pad_r, y, _fmt_compact(item["tokens"]), 17, ink, style="mono", bold=True, anchor="ra")
        _text(draw, pad_l + 60, y + 23, f"占比 {pct:02d}% · 本地日志只读核验", 11, faint, style="sans")
        y += 50

    dashed(y + 2, "-")
    y += 22

    # Thermal 12-Month Mini Bar Graph
    _text(draw, pad_l, y, "月度热敏走势（1-12月）", 13, muted, style="sans", bold=True)
    if data["busiest_date"]:
        _text(draw, pad_r, y, f"峰值日期：{data['busiest_date']}", 12, ink, style="sans", bold=True, anchor="ra")
    y += 26

    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    gx1, gx2 = pad_l, pad_r
    gtop, gbot = y, y + 52
    gstep = (gx2 - gx1) / 12
    for i, mv in enumerate(mvals):
        bx1 = gx1 + i * gstep + 8
        bx2 = gx1 + (i + 1) * gstep - 8
        bh = max(4, int((gbot - gtop) * (mv / mpeak))) if mv > 0 else 3
        bar_col = stamp_red if (mv == mpeak and mv > 0) else ink
        draw.rectangle((_s(bx1), _s(gbot - bh), _s(bx2), _s(gbot)), fill=(*bar_col, 220))
        _text(draw, (bx1 + bx2) / 2, gbot + 6, f"{i + 1}月", 10, muted, style="sans", anchor="ma")

    y = gbot + 28
    dashed(y, "-")
    y += 20

    # Token Breakdown + Top Models/Tools Tax Section (Chinese)
    tok_sum = max(1, data["input_tokens"] + data["output_tokens"] + data["cached_tokens"] + data["reasoning_tokens"])
    cache_pct = int(round(100 * data["cached_tokens"] / tok_sum))
    breakdown = [
        ("输入 TOKEN", _fmt_compact(data["input_tokens"])),
        ("输出 TOKEN", _fmt_compact(data["output_tokens"])),
        (f"缓存命中节省（{cache_pct}%）", f"-{_fmt_compact(data['cached_tokens'])}"),
        ("推理思考 TOKEN", _fmt_compact(data["reasoning_tokens"])),
        ("最常用模型", data["top_models"][0] if data["top_models"] else "—"),
        ("最常用工具", f"{data['top_tools'][0][0]}（{data['top_tools'][0][1]}次）" if data["top_tools"] else f"{data['tool_calls']:,}次"),
        ("云端上传流量", "0 B"),
    ]
    stamp_anchor_y = y + 20
    for lbl, val in breakdown:
        _text(draw, pad_l, y, lbl, 13, muted, style="sans")
        _text(draw, pad_r, y, val, 13, ink, style="sans", bold=True, anchor="ra")
        y += 24

    # Tilted crimson Chinese LOCAL ONLY stamp cleanly placed in open center gap
    stamp = Image.new("RGBA", (_s(226), _s(88)), (0, 0, 0, 0))
    st_draw = ImageDraw.Draw(stamp, "RGBA")
    st_draw.rounded_rectangle((_s(5), _s(5), _s(221), _s(83)), radius=_s(8), outline=(*stamp_red, 190), width=_s(3))
    st_draw.rounded_rectangle((_s(11), _s(11), _s(215), _s(77)), radius=_s(5), outline=(*stamp_red, 125), width=_s(1))
    _text(st_draw, 113, 32, "纯本地解析", 19, (*stamp_red, 200), style="sans", bold=True, anchor="mm")
    _text(st_draw, 113, 60, "0 字节云端上传", 12, (*stamp_red, 180), style="sans", bold=True, anchor="mm")
    stamp_rot = stamp.rotate(9, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(stamp_rot, (_s(mid_x - 86), _s(stamp_anchor_y + 18)))
    draw = ImageDraw.Draw(canvas, "RGBA")

    y += 4
    dashed(y, "=")
    y += 18

    # Grand Total
    _text(draw, pad_l, y + 8, "TOKEN 总计", 22, ink, style="sans", bold=True)
    _text(draw, pad_r, y, _fmt_compact(data["tokens"]), 40, ink, style="mono", bold=True, anchor="ra")
    _text(draw, pad_l, y + 42, f"共 {data['sessions']:,} 次会话 · {data['messages']:,} 条消息 · {data['tool_calls']:,} 次工具调用", 12, muted, style="sans")

    # Perforated Tear-off Cut Line
    tear_y = 1134
    _text(draw, pad_l, tear_y - 2, "沿线裁切", 11, faint, style="sans", bold=True)
    for dx in range(int(pad_l + 54), int(pad_r), 14):
        draw.line((_s(dx), _s(tear_y + 6), _s(dx + 7), _s(tear_y + 6)), fill=(*faint, 200), width=_s(1))

    # Crisp Vector Barcode
    bx1, bx2 = pad_l + 48, pad_r - 48
    by1, by2 = 1158, 1220
    rnd = random.Random(data["tokens"] + data["sessions"] + 2026)
    cx = bx1
    while cx < bx2 - 6:
        bw = rnd.choice([2, 3, 4, 6, 7])
        gap = rnd.choice([2, 3, 5, 6])
        if cx + bw <= bx2:
            draw.rectangle((_s(cx), _s(by1), _s(cx + bw), _s(by2)), fill=(*ink, 235))
        cx += bw + gap
    _text(draw, mid_x, 1230, f"AW-{data['year']}-{data['sessions']:05d}-{data['agent_count']:02d}A-LOCAL", 12, muted, style="mono", anchor="ma")
    _text(draw, mid_x, 1254, "感谢坚持本地优先开发与创作。", 13, ink, style="sans", bold=True, anchor="ma")
    return canvas


# ======================================================================
# THEME 4: BentoLight (苹果极简 / 小红书全中文 7 卡 Bento 版)
# ======================================================================
def _render_bento_light(data: dict[str, Any]) -> Image.Image:
    bg = (242, 244, 248)
    card = (255, 255, 255, 255)
    border = (226, 231, 240, 255)
    ink = (17, 24, 39)
    muted = (100, 116, 139)
    faint = (148, 163, 184)
    blue = (37, 99, 235)
    indigo = (79, 70, 229)
    emerald = (5, 150, 105)
    coral = (234, 88, 12)
    slate = (100, 116, 139)

    canvas = Image.new("RGBA", (SW, SH), (*bg, 255))
    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 48
    gap = 18

    # Top Header Bar
    _text(draw, m, 44, "Agent Wrapped", 24, ink, style="sans", bold=True)
    _text(draw, m + 190, 50, f"{data['year']} 多 Agent 年度档案", 15, muted, style="sans")
    draw.rounded_rectangle((_s(W - m - 208), _s(40), _s(W - m), _s(76)), radius=_s(18), fill=(255, 255, 255, 255), outline=border, width=_s(1))
    draw.ellipse((_s(W - m - 190), _s(53), _s(W - m - 180), _s(63)), fill=(*emerald, 255))
    _text(draw, W - m - 170, 58, "本地离线 · 0 上传", 13, ink, style="sans", bold=True, anchor="lm")

    # Row 1: Hero Bento Card (y=94..372)
    _rounded_card_with_shadow(canvas, (m, 94, W - m, 372), 28, card, border, shadow_alpha=14, shadow_offset=8, shadow_blur=18)
    ceramic_path = ASSET_DIR / "motif_bento_ceramic.jpg"
    if ceramic_path.exists():
        try:
            ceramic = Image.open(ceramic_path)
            _paste_soft_vignette(canvas, ceramic, (_s(W - m - 294), _s(108)), (_s(264), _s(264)), multiply=False)
        except OSError:
            pass

    draw = ImageDraw.Draw(canvas, "RGBA")
    tok_sum = max(1, data["input_tokens"] + data["output_tokens"] + data["cached_tokens"] + data["reasoning_tokens"])
    cache_pct = int(round(100 * data["cached_tokens"] / tok_sum))
    draw.rounded_rectangle((_s(m + 30), _s(122), _s(m + 180), _s(154)), radius=_s(16), fill=(239, 246, 255, 255))
    _text(draw, m + 105, 138, f"{data['agent_count']} 个活跃 Agent", 13, blue, style="sans", bold=True, anchor="mm")
    draw.rounded_rectangle((_s(m + 190), _s(122), _s(m + 340), _s(154)), radius=_s(16), fill=(236, 253, 245, 255))
    _text(draw, m + 265, 138, f"缓存命中 {cache_pct}%", 13, emerald, style="sans", bold=True, anchor="mm")

    _text(draw, m + 30, 172, "总计处理 Token", 16, muted, style="sans")
    _text(draw, m + 30, 200, _fmt_compact(data["tokens"]), 82, ink, style="display", bold=True)
    _text(draw, m + 30, 298, f"主力搭档：{data['top_agent']}", 18, blue, style="sans", bold=True)
    _text(draw, m + 30, 330, f"累计活跃 {data['active_days']} 天 · 峰值日期 {data['busiest_date'] or '—'}", 14, muted, style="sans")

    # Row 2: 4 Compact KPI Bento Tiles (全中文副标题)
    tw4 = (W - 2 * m - 3 * gap) / 4
    kpi4 = [
        ("会话总数", f"{data['sessions']:,}", "跨平台统一汇总", blue),
        ("消息轮次", f"{data['messages']:,}", "问答交互总数", emerald),
        ("工具调用", f"{data['tool_calls']:,}", "自动执行动作", coral),
        ("最长连击", f"{data['longest_streak']}天" if data["longest_streak"] else f"{data['active_days']}天", "连续活跃记录", indigo),
    ]
    for i, (cn, val, sub, col) in enumerate(kpi4):
        x1 = m + i * (tw4 + gap)
        x2 = x1 + tw4
        _rounded_card_with_shadow(canvas, (x1, 390, x2, 526), 22, card, border, shadow_alpha=11, shadow_offset=5, shadow_blur=14)
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.ellipse((_s(x1 + 20), _s(414), _s(x1 + 29), _s(423)), fill=(*col, 255))
        _text(draw, x1 + 38, 408, cn, 14, muted, style="sans", bold=True)
        _text(draw, x1 + 20, 440, val, 40, ink, style="display", bold=True)
        _text(draw, x1 + 20, 492, sub, 12, faint, style="sans")

    # Row 3: Asymmetric Split
    left_w = 516
    right_x = m + left_w + gap
    _rounded_card_with_shadow(canvas, (m, 544, m + left_w, 928), 26, card, border, shadow_alpha=12, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 28, 570, "各 Agent 使用占比", 18, ink, style="sans", bold=True)
    _text(draw, m + left_w - 28, 574, "按会话数", 12, muted, style="sans", anchor="ra")

    agents = data["agents"]
    bento_cols = [blue, indigo, emerald, coral, slate]
    tot_s = sum(a["sessions"] for a in agents) or 1
    slices = [(a["sessions"], bento_cols[i % len(bento_cols)]) for i, a in enumerate(agents[:5])]
    donut_cx, donut_cy = m + 122, 742
    _draw_donut(draw, donut_cx, donut_cy, 88, 56, slices, (255, 255, 255), gap_deg=3.0)
    _text(draw, donut_cx, donut_cy - 10, f"{data['sessions']:,}", 26, ink, style="display", bold=True, anchor="mm")
    _text(draw, donut_cx, donut_cy + 16, "总会话", 11, muted, style="sans", bold=True, anchor="mm")

    leg_x = m + 232
    for i, item in enumerate(agents[:5]):
        ly = 626 + i * 56
        col = bento_cols[i % len(bento_cols)]
        pct = int(round(100 * item["sessions"] / tot_s))
        draw.rounded_rectangle((_s(leg_x), _s(ly + 5), _s(leg_x + 11), _s(ly + 16)), radius=_s(3), fill=(*col, 255))
        _text(draw, leg_x + 20, ly, _fit(item["agent"], 15, 165, bold=True), 15, ink, style="sans", bold=True)
        _text(draw, m + left_w - 26, ly + 1, f"{pct}%", 14, col, style="mono", bold=True, anchor="ra")
        _text(draw, leg_x + 20, ly + 22, f"{item['sessions']:,} 会话 · {_fmt_compact(item['tokens'])}", 12, muted, style="sans")

    # Right Middle Card: Models + Top Tools + 3D Blocks Micro-Sculpture
    _rounded_card_with_shadow(canvas, (right_x, 544, W - m, 928), 26, card, border, shadow_alpha=12, shadow_offset=6, shadow_blur=16)
    blocks_path = ASSET_DIR / "motif_bento_blocks.jpg"
    if blocks_path.exists():
        try:
            blocks = Image.open(blocks_path)
            _paste_soft_vignette(canvas, blocks, (_s(W - m - 122), _s(556)), (_s(104), _s(104)), multiply=False)
        except OSError:
            pass

    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, right_x + 26, 570, "常用模型与工具", 18, ink, style="sans", bold=True)
    _text(draw, right_x + 26, 598, "高频模型", 12, faint, style="sans", bold=True)

    mx, my = float(right_x + 26), 622.0
    pill_styles = [
        ((239, 246, 255, 255), blue),
        ((238, 242, 255, 255), indigo),
        ((236, 253, 245, 255), emerald),
        ((255, 247, 237, 255), coral),
    ]
    for i, mod in enumerate(data["top_models"][:4]):
        pbg, pfg = pill_styles[i % len(pill_styles)]
        pw = min(215.0, _text_w(mod, 12, style="mono", bold=True) + 22)
        max_row_x = (W - m - 126) if my < 660 else (W - m - 26)
        if mx + pw > max_row_x:
            mx = float(right_x + 26)
            my += 34
        draw.rounded_rectangle((_s(mx), _s(my), _s(mx + pw), _s(my + 26)), radius=_s(13), fill=pbg)
        _text(draw, mx + pw / 2, my + 13, _fit(mod, 12, pw - 14, style="mono", bold=True), 12, pfg, style="mono", bold=True, anchor="mm")
        mx += pw + 8

    tool_top = max(708, int(my + 44))
    _text(draw, right_x + 26, tool_top, "高频工具调用 TOP 4", 13, muted, style="sans", bold=True)
    tools = data["top_tools"][:4]
    max_t = max((c for _, c in tools), default=1) or 1
    for i, (tname, tcnt) in enumerate(tools):
        ty = tool_top + 28 + i * 44
        if ty + 32 > 916:
            break
        col = bento_cols[i % len(bento_cols)]
        _text(draw, right_x + 26, ty, _fit(tname, 14, 210, style="mono", bold=True), 14, ink, style="mono", bold=True)
        _text(draw, W - m - 26, ty, f"{tcnt:,} 次", 13, muted, style="sans", bold=True, anchor="ra")
        bx1, bx2 = right_x + 26, W - m - 26
        bw = max(10, int((bx2 - bx1) * tcnt / max_t))
        draw.rounded_rectangle((_s(bx1), _s(ty + 22), _s(bx2), _s(ty + 30)), radius=_s(4), fill=(241, 245, 249, 255))
        draw.rounded_rectangle((_s(bx1), _s(ty + 22), _s(bx1 + bw), _s(ty + 30)), radius=_s(4), fill=(*col, 255))

    # Row 4: Bottom Split
    bl_w = 544
    br_x = m + bl_w + gap
    _rounded_card_with_shadow(canvas, (m, 946, m + bl_w, 1264), 26, card, border, shadow_alpha=12, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 28, 972, "月度使用节奏", 18, ink, style="sans", bold=True)
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    peak_m = mvals.index(mpeak) + 1 if any(mvals) else 1
    draw.rounded_rectangle((_s(m + bl_w - 156), _s(968), _s(m + bl_w - 26), _s(996)), radius=_s(14), fill=(239, 246, 255, 255))
    _text(draw, m + bl_w - 91, 982, f"{peak_m}月最高 · {mpeak}次", 12, blue, style="sans", bold=True, anchor="mm")

    cx1_all, cx2_all = m + 28, m + bl_w - 28
    ctop, cbot = 1024, 1206
    step = (cx2_all - cx1_all) / 12
    for i, v in enumerate(mvals):
        x1 = cx1_all + i * step + 5
        x2 = cx1_all + (i + 1) * step - 5
        bh = max(8, int((cbot - ctop) * (v / mpeak))) if v > 0 else 6
        col = blue if (v == mpeak and v > 0) else ((191, 219, 254) if v > 0 else (241, 245, 249))
        draw.rounded_rectangle((_s(x1), _s(cbot - bh), _s(x2), _s(cbot)), radius=_s(7), fill=(*col, 255))
        _text(draw, (x1 + x2) / 2, cbot + 12, f"{i + 1}月", 11, muted, style="sans", anchor="ma")

    # Bottom Right: 24H Circadian Rhythm + Token Composition Bar
    _rounded_card_with_shadow(canvas, (br_x, 946, W - m, 1264), 26, card, border, shadow_alpha=12, shadow_offset=6, shadow_blur=16)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, br_x + 26, 972, "活跃时段与 Token 构成", 17, ink, style="sans", bold=True)
    _text(draw, br_x + 26, 1002, f"高峰时段 {data['peak_hour']:02d}:00", 12, indigo, style="sans", bold=True)

    hvals = data["hourly"]
    hpeak = max(hvals) or 1
    hx1, hx2 = br_x + 26, W - m - 26
    htop, hbot = 1028, 1106
    hstep = (hx2 - hx1) / 24
    for h_i, hv in enumerate(hvals):
        bx1 = hx1 + h_i * hstep + 1.5
        bx2 = hx1 + (h_i + 1) * hstep - 1.5
        bh = max(4, int((hbot - htop) * (hv / hpeak))) if hv > 0 else 3
        col = indigo if h_i == data["peak_hour"] else ((199, 210, 254) if hv > 0 else (241, 245, 249))
        draw.rounded_rectangle((_s(bx1), _s(hbot - bh), _s(bx2), _s(hbot)), radius=_s(3), fill=(*col, 255))
    for mh in (0, 6, 12, 18, 23):
        _text(draw, hx1 + (mh + 0.5) * hstep, hbot + 7, f"{mh:02d}时", 10, faint, style="sans", anchor="ma")

    draw.line((_s(br_x + 26), _s(1144), _s(W - m - 26), _s(1144)), fill=(241, 245, 249, 255), width=_s(1))
    _text(draw, br_x + 26, 1156, "Token 构成比例", 13, muted, style="sans", bold=True)
    t_parts = [
        ("输入", data["input_tokens"], blue),
        ("缓存", data["cached_tokens"], emerald),
        ("输出", data["output_tokens"], indigo),
        ("推理", data["reasoning_tokens"], coral),
    ]
    bx1_t, bw_t = br_x + 26, (W - m - 26) - (br_x + 26)
    active_bt = [(v, c) for _, v, c in t_parts if v > 0]
    if active_bt:
        raw_ws = [max(8.0, bw_t * (v / tok_sum)) for v, _ in active_bt]
        sc = (bw_t - 3.0 * (len(active_bt) - 1)) / sum(raw_ws)
        cur_x = float(bx1_t)
        for idx, ((_, col), sw) in enumerate(zip(active_bt, [w * sc for w in raw_ws])):
            x2 = (bx1_t + bw_t) if idx == len(active_bt) - 1 else min(bx1_t + bw_t, cur_x + sw)
            if x2 > cur_x + 0.5:
                draw.rounded_rectangle((_s(cur_x), _s(1184), _s(x2), _s(1198)), radius=_s(6), fill=(*col, 255))
            cur_x = x2 + 3.0

    for i, (lbl, val, col) in enumerate(t_parts):
        r, c = divmod(i, 2)
        lx = br_x + 26 + c * 186
        ly = 1212 + r * 22
        pct = int(round(100 * val / tok_sum))
        draw.ellipse((_s(lx), _s(ly + 4), _s(lx + 8), _s(ly + 12)), fill=(*col, 255))
        _text(draw, lx + 14, ly, f"{lbl} {pct}% ({_fmt_compact(val)})", 12, muted, style="sans")

    # Footer
    _text(draw, m, 1292, "仅含本地聚合统计 · 隐藏对话正文与私有路径", 13, muted, style="sans")
    _text(draw, W - m, 1292, "Agent Wrapped · 极简卡片版", 13, faint, style="sans", bold=True, anchor="ra")
    return canvas


# ======================================================================
# THEME 2 (kept available): MinimalDark (中文版)
# ======================================================================
def _render_minimal_dark(data: dict[str, Any]) -> Image.Image:
    bg = (13, 15, 18)
    card_bg = (20, 23, 29, 235)
    border = (40, 46, 56, 255)
    white = (242, 244, 248)
    muted = (138, 147, 163)
    faint = (88, 96, 112)
    mint = (74, 222, 128)
    amber = (245, 158, 11)
    ice = (148, 163, 184)

    bg_path = ASSET_DIR / "bg_minimal_dark.jpg"
    if bg_path.exists():
        try:
            canvas = ImageOps.fit(Image.open(bg_path).convert("RGBA"), (SW, SH), method=Image.Resampling.LANCZOS)
            canvas.alpha_composite(Image.new("RGBA", (SW, SH), (10, 12, 15, 85)))
        except OSError:
            canvas = Image.new("RGBA", (SW, SH), (*bg, 255))
    else:
        canvas = Image.new("RGBA", (SW, SH), (*bg, 255))

    draw = ImageDraw.Draw(canvas, "RGBA")
    m = 64
    draw.ellipse((_s(m), _s(66), _s(m + 10), _s(76)), fill=(*mint, 255))
    _text(draw, m + 20, 61, "AGENT WRAPPED // 本地遥测报告", 15, muted, style="sans", bold=True)
    _text(draw, W - m, 61, f"{data['year']} 年度 · 离线模式", 14, faint, style="sans", anchor="ra")
    draw.line((_s(m), _s(98), _s(W - m), _s(98)), fill=border, width=_s(1))

    _rounded_card_with_shadow(canvas, (m, 124, W - m, 404), 18, card_bg, border, shadow_alpha=0)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 34, 154, "累计 TOKEN 总量", 14, muted, style="sans", bold=True)
    _text(draw, m + 34, 188, _fmt_compact(data["tokens"]), 104, white, style="display", bold=True)
    _text(draw, m + 34, 314, f"共 {data['tokens']:,} Tokens · 覆盖 {data['agent_count']} 个本地 Agent", 17, muted, style="sans")
    draw.rounded_rectangle((_s(W - m - 250), _s(154), _s(W - m - 34), _s(192)), radius=_s(8), fill=(26, 44, 35, 255), outline=(52, 120, 82, 255), width=_s(1))
    _text(draw, W - m - 142, 173, "本地 SQLite 增量索引", 13, mint, style="sans", bold=True, anchor="mm")
    _text(draw, W - m - 34, 232, "主力 AGENT", 13, faint, style="sans", anchor="ra")
    _text(draw, W - m - 34, 258, _fit(data["top_agent"], 34, 280, bold=True), 34, white, style="sans", bold=True, anchor="ra")
    _text(draw, W - m - 34, 314, f"累计活跃 {data['active_days']} 天", 16, mint, style="sans", anchor="ra")

    gap = 18
    tile_w = (W - 2 * m - 2 * gap) / 3
    for i, (lbl, val, sub, accent) in enumerate([
        ("总会话数", f"{data['sessions']:,}", "跨平台统一会话", white),
        ("消息轮次", f"{data['messages']:,}", "问答消息总数", white),
        ("工具调用", f"{data['tool_calls']:,}", "自动执行工具次数", amber),
    ]):
        tx1 = m + i * (tile_w + gap)
        _rounded_card_with_shadow(canvas, (tx1, 424, tx1 + tile_w, 594), 16, card_bg, border, shadow_alpha=0)
        draw = ImageDraw.Draw(canvas, "RGBA")
        _text(draw, tx1 + 26, 448, lbl, 14, muted, style="sans", bold=True)
        _text(draw, tx1 + 26, 478, val, 54, accent, style="display", bold=True)
        _text(draw, tx1 + 26, 548, sub, 13, faint, style="sans")

    _rounded_card_with_shadow(canvas, (m, 614, W - m, 962), 18, card_bg, border, shadow_alpha=0)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 32, 640, "各 AGENT 分布", 14, muted, style="sans", bold=True)
    _text(draw, W - m - 32, 640, "会话数 / TOKEN", 13, faint, style="sans", anchor="ra")
    draw.line((_s(m + 32), _s(674), _s(W - m - 32), _s(674)), fill=border, width=_s(1))
    max_s = max((a["sessions"] for a in data["agents"]), default=1) or 1
    bar_palette = [mint, (226, 232, 240), amber, ice, (100, 116, 139)]
    for i, item in enumerate(data["agents"][:5]):
        y = 698 + i * 50
        col = bar_palette[i % len(bar_palette)]
        _text(draw, m + 32, y, _fit(item["agent"], 19, 210, bold=True), 19, white, style="sans", bold=True)
        bx1, bx2 = m + 255, W - m - 235
        bw = max(8, int((bx2 - bx1) * item["sessions"] / max_s))
        draw.rounded_rectangle((_s(bx1), _s(y + 9), _s(bx2), _s(y + 19)), radius=_s(5), fill=(32, 37, 46, 255))
        draw.rounded_rectangle((_s(bx1), _s(y + 9), _s(bx1 + bw), _s(y + 19)), radius=_s(5), fill=(*col, 255))
        _text(draw, W - m - 115, y + 2, f"{item['sessions']:,}", 17, white, style="mono", bold=True, anchor="ra")
        _text(draw, W - m - 32, y + 2, _fmt_compact(item["tokens"]), 16, muted, style="mono", anchor="ra")

    _rounded_card_with_shadow(canvas, (m, 982, W - m, 1236), 18, card_bg, border, shadow_alpha=0)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _text(draw, m + 32, 1008, "月度活跃趋势", 14, muted, style="sans", bold=True)
    mvals = data["monthly"]
    mpeak = max(mvals) or 1
    cx_start, cx_end = m + 34, W - m - 34
    ctop, cbot = 1054, 1182
    step = (cx_end - cx_start) / 12
    for i, v in enumerate(mvals):
        x1 = cx_start + i * step + 10
        x2 = cx_start + (i + 1) * step - 10
        bh = max(5, int((cbot - ctop) * (v / mpeak))) if v > 0 else 4
        col = mint if (v == mpeak and v > 0) else ((180, 190, 206) if v > 0 else (40, 46, 56))
        draw.rounded_rectangle((_s(x1), _s(cbot - bh), _s(x2), _s(cbot)), radius=_s(4), fill=(*col, 255))
        _text(draw, (x1 + x2) / 2, cbot + 12, f"{i + 1}月", 12, faint, style="sans", anchor="ma")

    _text(draw, m, 1284, "零上传 · 严格只读解析", 13, faint, style="sans")
    _text(draw, W - m, 1284, "AGENT WRAPPED // 极简暗色版", 13, muted, style="sans", anchor="ra")
    return canvas


def export_share_card(report: Mapping[str, Any], output_path: str | Path, theme: str = "Editorial") -> Path:
    theme_key = LEGACY_THEME_MAP.get(theme, theme)
    if theme_key not in THEMES:
        theme_key = "Editorial"

    data = _extract_metrics(report)
    if theme_key == "Editorial":
        hi_res = _render_editorial(data)
    elif theme_key == "Receipt":
        hi_res = _render_receipt(data)
    elif theme_key == "BentoLight":
        hi_res = _render_bento_light(data)
    else:
        hi_res = _render_minimal_dark(data)

    final = hi_res.convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    final.save(output, "PNG", optimize=True)
    return output
