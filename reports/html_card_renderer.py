"""Local offline HTML + CSS + SVG high-craft share-card engine for Agent Wrapped (v10 · 9:16 Mobile).

Renders 4 flagship aesthetics x 4 smartphone full-screen 9:16 (1080x1920) cards
following a de-duplicated 4-act annual-report narrative arc (起·震撼开场 ->
承·灵魂搭档与兵器谱 -> 转·昼夜节律与高光时刻 -> 合·年度封神与社交名片) with
4 distinct editorial voices:
  - Editorial  (瑞士印艺典藏画报 · 人物特稿腔)
  - Receipt    (复古热敏分段票据 · 24H 本地算力便利店冷幽默腔)
  - BentoLight (极简瓷光工作台 · Keynote 旗舰发布会腔)
  - Terminal   (极客终端命令行 · Linux/Vim 极客黑话腔)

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

W, H = 1080, 1920
THEMES = pil_series.THEMES
PAGE_NAMES = pil_series.PAGE_NAMES
ASSET_DIR = base.ASSET_DIR
WEEKDAY_SHORT_ZH = ("一", "二", "三", "四", "五", "六", "日")
SHELL_TOOL_KEYS = {"exec", "run_command", "bash", "shell", "terminal", "powershell", "cmd", "sh", "execute"}
CASE_FOLD_TOOLS = {
    "bash": "Bash",
    "exec": "exec",
    "edit": "Edit",
    "read": "Read",
    "write": "Write",
    "grep": "Grep",
    "glob": "Glob",
    "shell": "Shell",
    "run_command": "run_command",
}


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _fmt(val: int | float, locale: str = "zh") -> str:
    return base._fmt_compact(val, locale=locale)


def _fmt_pct(val: int | float, total: int | float) -> str:
    if total <= 0 or val <= 0:
        return "0%"
    pct = 100.0 * float(val) / float(total)
    if pct < 0.1:
        return "<0.1%"
    if pct < 1.0:
        return f"{pct:.1f}%"
    return f"{int(round(pct))}%"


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


def _asset_uri_first(*filenames: str) -> str:
    for fn in filenames:
        uri = _asset_uri(fn)
        if uri:
            return uri
    return ""


def _normalize_tools(raw_tools: list[tuple[str, int]]) -> list[tuple[str, int]]:
    merged: dict[str, int] = {}
    for name, count in raw_tools:
        key = CASE_FOLD_TOOLS.get(str(name).strip().lower(), str(name).strip())
        if not key:
            continue
        merged[key] = merged.get(key, 0) + int(count or 0)
    return sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))


def _reframe_topics(raw_topics: list[tuple[str, int]]) -> list[tuple[str, int, bool]]:
    concrete: list[tuple[str, int]] = []
    other_cnt = 0
    for lbl, cnt in raw_topics:
        c = int(cnt or 0)
        if c <= 0:
            continue
        if lbl in ("其他", "Other", "日常对话", "自由探讨", "综合协作"):
            other_cnt += c
        else:
            concrete.append((lbl, c))
    concrete.sort(key=lambda kv: -kv[1])
    out: list[tuple[str, int, bool]] = [(l, c, False) for l, c in concrete[:3]]
    if other_cnt > 0:
        out.append(("跨域探索", other_cnt, True))
    elif len(concrete) > 3:
        out.append((concrete[3][0], concrete[3][1], False))
    return out or [("跨域探索", 1, True)]


def _enrich_data(report: Mapping[str, Any]) -> dict[str, Any]:
    data = dict(pil_series._extract_deck_data(report))
    # Preserve up to 6 platforms (e.g. Gemini CLI) on 9:16 mobile P02 leaderboards
    raw_comp = report.get("agent_comparison")
    if isinstance(raw_comp, list) and len(raw_comp) > len(data.get("agents") or []):
        full_rows = [
            {
                "agent": str(item.get("agent") or item.get("source_agent") or "未知"),
                "sessions": int(item.get("session_count") or item.get("sessions") or 0),
                "messages": int(item.get("message_count") or item.get("messages") or 0),
                "tokens": int(item.get("total_tokens") or item.get("tokens") or 0),
                "tools": int(item.get("tool_call_count") or item.get("tool_calls") or 0),
                "models": list(item.get("top_models") or []),
            }
            for item in raw_comp
        ]
        full_rows.sort(key=lambda r: (r["sessions"], r["tokens"]), reverse=True)
        data["agents"] = full_rows[:6]
    loc = data["locale"]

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
    data["cache_discount_pct"] = int(round(100.0 * rmb_saved / max(0.01, rmb_gross))) if rmb_saved > 0 else 0
    data["cache_pay_fold"] = max(0.5, round((100 - data["cache_discount_pct"]) / 10.0, 1)) if data["cache_discount_pct"] > 0 else 10.0

    data["max_tokens_session"] = int(report.get("max_tokens") or 0)
    data["max_tokens_agent"] = str(report.get("max_tokens_agent") or data["top_agent"])
    data["max_messages_session"] = int(report.get("max_messages_session") or 0)
    data["latest_night_time"] = str(report.get("latest_night_time") or "")
    data["rpg_level"] = min(99, max(1, int(round(data["radar_avg"] * 0.99)))) if data["sessions"] > 0 else 1

    norm_tools = _normalize_tools(data["top_tools"])
    data["norm_tools"] = norm_tools
    shell_calls = sum(v for k, v in norm_tools if k.lower() in SHELL_TOOL_KEYS)
    data["shell_share_pct"] = min(100, int(round(100.0 * shell_calls / max(1, data["tool_calls"])))) if data["tool_calls"] > 0 else 0

    data["clean_topics"] = _reframe_topics(data["topics"])
    lead_domains = [l for l, _, is_other in data["clean_topics"] if not is_other][:2]
    data["lead_domain_str"] = " + ".join(lead_domains) if lead_domains else "多元跨域协作"

    valid_dates: list[str] = []
    for ds in sorted(data["daily_counts"].keys()):
        try:
            date.fromisoformat(ds)
            valid_dates.append(ds)
        except ValueError:
            continue
    first_date = valid_dates[0] if valid_dates else ""
    last_date = valid_dates[-1] if valid_dates else ""
    if first_date and last_date:
        span_days = max(1, (date.fromisoformat(last_date) - date.fromisoformat(first_date)).days + 1)
        attendance_pct = min(100, int(round(100.0 * data["active_days"] / span_days)))
    else:
        span_days = max(1, data["active_days"])
        attendance_pct = 100 if data["active_days"] > 0 else 0
    data["first_date"] = first_date
    data["last_date"] = last_date
    same_year = bool(first_date and last_date and first_date[:4] == last_date[:4])
    data["first_mmdd"] = (first_date[5:] if same_year else first_date[2:]) if len(first_date) >= 10 else (first_date or "年初")
    data["last_mmdd"] = (last_date[5:] if same_year else last_date[2:]) if len(last_date) >= 10 else (last_date or "年末")
    data["span_days"] = span_days
    data["attendance_pct"] = attendance_pct

    bdate = data["busiest_date"] or ""
    data["busiest_mmdd"] = bdate[5:] if len(bdate) >= 10 else (bdate or "—")
    data["busiest_mult"] = round(data["max_daily"] / max(0.1, data["sessions_per_day"]), 1) if data["max_daily"] > 0 else 1.0
    data["busiest_interval_min"] = max(1, int(round(1440.0 / max(1, data["max_daily"]))))
    m_vals = data["monthly"] or [0] * 12
    data["peak_month_cnt"] = max(m_vals) if any(m_vals) else 0
    data["peak_month_share_pct"] = int(round(100.0 * data["peak_month_cnt"] / max(1, data["sessions"])))
    wd_vals = data["weekdays"] or [0] * 7
    wk_sum = sum(wd_vals) or 1
    data["weekend_pct"] = int(round(100.0 * ((wd_vals[5] + wd_vals[6]) if len(wd_vals) >= 7 else 0) / wk_sum))

    data["tool_per_msg"] = round(data["tool_calls"] / max(1, data["messages"]), 1) if data["tool_calls"] > 0 else 0.0
    saved_hours = int(round(data["tool_calls"] * 15.0 / 3600.0))
    data["saved_work_hours"] = saved_hours
    data["saved_work_days"] = max(1, int(round(saved_hours / 8.0))) if saved_hours >= 8 else 0

    agents = data["agents"]
    min_q = max(3, int(data["sessions"] * 0.02))
    qualified = [a for a in agents if a["sessions"] >= min_q] or agents
    heavy = max(qualified, key=lambda a: a["tokens"] / max(1, a["sessions"])) if qualified else None
    main_ag = agents[0] if agents else None
    main_tps = int(main_ag["tokens"] / max(1, main_ag["sessions"])) if main_ag else 1
    heavy_tps = int(heavy["tokens"] / max(1, heavy["sessions"])) if heavy else 0
    heavy_ratio = round(heavy_tps / max(1, main_tps), 1)
    has_contrast = bool(heavy and main_ag and heavy["agent"] != main_ag["agent"] and heavy_ratio >= 1.5)
    data["has_heavy_contrast"] = has_contrast
    data["heavy_agent"] = heavy["agent"] if heavy else data["top_agent"]
    data["heavy_tok_per_sess"] = _fmt(heavy_tps, loc)
    data["heavy_ratio"] = heavy_ratio

    if data["agent_count"] <= 1 or data["top_agent_pct"] >= 80:
        data["loyalty_tag"] = "绝对专一派"
    elif data["top_agent_pct"] >= 50:
        data["loyalty_tag"] = "一主多副阵型"
    else:
        data["loyalty_tag"] = "多端调度大师"

    hourly = (data["hourly"] + [0] * 24)[:24]
    best_3h = max(range(24), key=lambda h: hourly[h] + hourly[(h + 1) % 24] + hourly[(h + 2) % 24])
    data["golden_window"] = f"{best_3h:02d}:00–{(best_3h + 3) % 24:02d}:00"
    circ = data["circadian"]
    eve_p = circ[1][2] if len(circ) > 1 else 0
    night_c = circ[2][1] if len(circ) > 2 else 0
    night_p = circ[2][2] if len(circ) > 2 else 0
    data["night_count"] = night_c
    data["night_pct"] = night_p
    ln = data["latest_night_time"]
    if ln >= "04:00":
        chrono = "破晓守夜人"
    elif night_p >= 22 or ln >= "02:00":
        chrono = "零点夜航者"
    elif eve_p >= 38:
        chrono = "暮色冲刺派"
    elif data["peak_hour"] <= 10:
        chrono = "晨光早鸟派"
    else:
        chrono = "白昼稳态流"
    data["chrono_title"] = chrono

    streak_n = data["longest_streak"] or data["active_days"]
    data["streak_n"] = streak_n
    data["streak_share_pct"] = min(100, int(round(100.0 * streak_n / max(1, data["active_days"]))))

    tok_s = _fmt(data["tokens"], loc)
    night_ed = f"凌晨 {ln} 仍有余烬" if ln else "每个白昼皆有回响"
    night_rc = f"最晚宵夜单在凌晨 {ln}，收银员劝您早点睡" if ln else "全年规律打卡零点前打烊"
    night_tm = f"last_night={ln} (建议执行 sudo sleep)" if ln else "nocturnal=0 (作息健康 exit 0)"
    saved_clause_ed = f"以 {data['cache_pct']}% 缓存复用省下约 {data['est_saved_str']} 算力" if data["cache_pct"] >= 15 else "每一枚 Token 皆为即时直连鲜算"
    saved_clause_rc = f"硬靠 {data['cache_pct']}% 缓存薅回 ≈ {data['est_saved_str']}" if data["cache_pct"] >= 15 else "全程原价直连，豪气冲天"

    data["quotes"] = {
        "Editorial": f"「白昼运筹 {data['agent_count']} 端星轨，{night_ed}。你以 {streak_n} 日不辍的节律，{saved_clause_ed}，为 {data['year']} 刻下 {tok_s} Token 的思维年轮。」",
        "Receipt": f"「感谢您本年豪掷 {tok_s} Token，{saved_clause_rc}；{night_rc}。本店严格本地结账，小票绝不上传云端。」",
        "BentoLight": f"「以 {data['agent_count']} 端协同与 {streak_n} 天连续心流，将 {tok_s} Token 与 {_fmt(data['tool_calls'], loc)} 次自动执行转化为真实产出。所有洞察生于本机，止于本机。」",
        "Terminal": f"// uptime {streak_n}d 无宕机，{data['cache_pct']}% cache-hit 跑完 {tok_s} Token；{night_tm}。0B 云端上传，exit 0。",
    }

    deep_val = f"{data['max_messages_session']:,} 轮" if data["max_messages_session"] >= 30 else f"{data['max_daily']} 次/日"
    deep_sub = f"单次消耗 {_fmt(data['max_tokens_session'], loc)} Token" if data["max_messages_session"] >= 30 else f"{data['busiest_mmdd']} 单日爆发"
    night_val = f"凌晨 {ln}" if ln else "规律作息"
    night_sub = f"全年深夜协作 {night_c:,} 次 ({night_p}%)" if ln else f"{data['agent_count']} 平台零点前收工"
    cache_val = f"打 {data['cache_pay_fold']} 折" if data["cache_pct"] >= 15 else f"命中 {data['cache_pct']}%"
    cache_sub = f"省 {_fmt(cache_t, loc)} · 约 {data['est_saved_str']}" if data["cache_pct"] >= 15 else "全量直连即时鲜算"
    auto_val = f"场均 {data['tools_per_session']:.1f} 次" if data["tool_calls"] > 0 else f"场均 {data['messages_per_session']:.1f} 轮"
    auto_sub = f"约省 {data['saved_work_days']} 个工作日" if data["saved_work_days"] > 0 else "纯思辨高密对话流"

    data["theme_badges"] = {
        "Editorial": [
            ("crown", "灵魂主驾", data["top_agent"], f"承担 {data['top_agent_pct']}% 协作 · {data['loyalty_tag']}"),
            ("bolt", "静默省流", f"省 ≈ {data['est_saved_str']}", f"缓存复用 {data['cache_pct']}% ({_fmt(cache_t, loc)})"),
            ("flame", "不辍节律", f"连续 {streak_n} 天", f"占全年活跃日 {data['streak_share_pct']}%"),
            ("terminal", "实干之手", auto_val, f"命令行占 {data['shell_share_pct']}% · {auto_sub}"),
            ("trophy", "深水长谈", deep_val, deep_sub),
            ("moon" if ln else "shield", "破晓余烬" if ln else "稳态清风", night_val, night_sub),
        ],
        "Receipt": [
            ("crown", "头号常客", data["top_agent"], f"点单占比 {data['top_agent_pct']}%"),
            ("bolt", "薅缓存之王", cache_val, f"立减 ≈ {data['est_saved_str']}"),
            ("flame", "全勤打卡", f"{streak_n} 天连签", f"出勤率 {data['attendance_pct']}%"),
            ("gear", "甩手掌柜", f"跑腿 {_fmt(data['tool_calls'], loc)} 次", auto_sub),
            ("trophy", "超长霸王餐", deep_val, deep_sub),
            ("moon" if ln else "shield", "深夜加餐" if ln else "准点打烊", night_val, night_sub),
        ],
        "BentoLight": [
            ("crown", "主驾引擎", data["top_agent"], f"驱动 {data['top_agent_pct']}% 日常工作流"),
            ("bolt", "极致缓存", f"命中 {data['cache_pct']}%", f"等效省 ≈ {data['est_saved_str']}"),
            ("flame", "连击心流", f"{streak_n} 天不断档", f"覆盖 {data['streak_share_pct']}% 活跃日"),
            ("terminal", "自动化杠杆", f"{data['tool_per_msg']}× 执行/消息" if data["tool_calls"] > 0 else auto_val, auto_sub),
            ("trophy", "深度马拉松", deep_val, deep_sub),
            ("moon" if ln else "shield", "破晓时刻" if ln else "高效节律", night_val, night_sub),
        ],
        "Terminal": [
            ("crown", "MAIN_PID", data["top_agent"], f"LOAD {data['top_agent_pct']}% · {data['loyalty_tag']}"),
            ("bolt", "CACHE_HIT", f"{data['cache_pct']}% ({cache_val})", f"SAVED ≈ {data['est_saved_str']}"),
            ("flame", "UPTIME_MAX", f"{streak_n}d streak", f"ATTEND {data['attendance_pct']}% ({data['active_days']}d)"),
            ("terminal", "AUTO_OPS", auto_val, f"SHELL {data['shell_share_pct']}% · {data['tool_per_msg']}x/msg"),
            ("trophy", "LONG_PROC", deep_val, deep_sub),
            ("moon" if ln else "shield", "NOCTURNAL" if ln else "CLEAN_EXIT", night_val, night_sub),
        ],
    }
    return data


# ======================================================================
# Inline SVG Icons, Filters & High-Resolution 9:16 Data-Art Builders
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
    }
    body = paths.get(kind, paths["sparkles"])
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


def _svg_heatmap(
    daily_counts: Mapping[str, int],
    year: int,
    levels: list[str],
    label_color: str,
    *,
    radius: int = 4,
    glow_col: str = "",
) -> tuple[str, int]:
    parsed: list[date] = []
    for ds in daily_counts:
        try:
            parsed.append(date.fromisoformat(ds))
        except ValueError:
            continue
    if parsed:
        max_d = max(parsed)
        n_weeks = 24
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

    vw, vh = 690, 226
    left_m, top_m = 30, 28
    gap = 5.2
    cell = min((vw - left_m - 6 - gap * (n_weeks - 1)) / n_weeks, (vh - top_m - 30 - gap * 6) / 7)
    gw = n_weeks * cell + (n_weeks - 1) * gap
    gh = 7 * cell + 6 * gap
    gx0 = left_m + max(0.0, (vw - left_m - 4 - gw) / 2.0)
    gy0 = top_m

    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">']
    for r_idx, lbl in ((0, "一"), (2, "三"), (4, "五"), (6, "日")):
        ly = gy0 + r_idx * (cell + gap) + cell * 0.75
        parts.append(f'<text x="{gx0 - 8:.1f}" y="{ly:.1f}" text-anchor="end" font-size="15" font-weight="800" fill="{label_color}">{lbl}</text>')

    last_m, last_x = -1, -999.0
    for wk in range(n_weeks):
        wk_d = start_d + timedelta(days=wk * 7)
        cx = gx0 + wk * (cell + gap)
        if wk_d.month != last_m and (cx - last_x) >= 56:
            parts.append(f'<text x="{cx:.1f}" y="{gy0 - 10:.1f}" font-size="15.5" font-weight="800" fill="{label_color}">{wk_d.month}月</text>')
            last_m, last_x = wk_d.month, cx
        for dow in range(7):
            cd = wk_d + timedelta(days=dow)
            cnt = int(daily_counts.get(cd.isoformat(), 0) or 0)
            lv = 0 if cnt <= 0 else (1 if cnt <= q1 else (2 if cnt <= q2 else (3 if cnt <= q3 else 4)))
            cy = gy0 + dow * (cell + gap)
            extra = f' style="filter:drop-shadow(0 0 4px {glow_col})"' if (lv == 4 and glow_col) else ""
            parts.append(f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="{radius}" fill="{levels[lv]}"{extra}/>')

    ly_bot = gy0 + gh + 23
    span_txt = f"近 {n_weeks} 周日历热力 · 活跃 {len(parsed)} 天" if parsed else "等待本地活跃记录"
    parts.append(f'<text x="{gx0:.1f}" y="{ly_bot:.1f}" font-size="14.5" font-weight="800" fill="{label_color}">{span_txt}</text>')
    lx_start = gx0 + gw - 126
    parts.append(f'<text x="{lx_start - 8:.1f}" y="{ly_bot:.1f}" text-anchor="end" font-size="14" font-weight="800" fill="{label_color}">低</text>')
    for i, col in enumerate(levels):
        parts.append(f'<rect x="{lx_start + i * 19:.1f}" y="{ly_bot - 13:.1f}" width="15" height="15" rx="3" fill="{col}"/>')
    parts.append(f'<text x="{lx_start + 102:.1f}" y="{ly_bot:.1f}" font-size="14" font-weight="800" fill="{label_color}">高</text>')
    parts.append("</svg>")
    return "".join(parts), n_weeks


def _svg_monthly_trend_wide(monthly: list[int], peak_col: str, bar_col: str, line_col: str, text_col: str, *, radius: int = 6) -> str:
    """Full-width 12-month trend chart crafted for 9:16 mobile clarity."""
    vals = (monthly + [0] * 12)[:12]
    peak = max(vals) if any(vals) else 1
    vw, vh = 920, 232
    top_y, bot_y = 38, 192
    step = (vw - 24) / 12
    gid = f"areaW_{peak_col.strip('#')}_{line_col.strip('#')}"
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">',
        f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{line_col}" stop-opacity="0.28"/>'
        f'<stop offset="100%" stop-color="{line_col}" stop-opacity="0.01"/></linearGradient></defs>',
    ]
    for frac in (0.33, 0.66, 1.0):
        gy = bot_y - (bot_y - top_y) * frac
        parts.append(f'<line x1="12" y1="{gy:.1f}" x2="{vw - 12}" y2="{gy:.1f}" stroke="{text_col}" stroke-opacity="0.16" stroke-dasharray="5 5"/>')

    pts: list[tuple[float, float]] = []
    for i, v in enumerate(vals):
        x1 = 12 + i * step + 10
        bw = step - 20
        bh = max(8, (bot_y - top_y) * (v / peak)) if v > 0 else 5
        is_pk = v == peak and v > 0
        col = peak_col if is_pk else (bar_col if v > 0 else "rgba(148,163,184,0.22)")
        parts.append(f'<rect x="{x1:.1f}" y="{bot_y - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{radius}" fill="{col}"/>')
        cx = x1 + bw / 2
        pts.append((cx, bot_y - bh - 7))
        if v > 0 and (is_pk or v >= peak * 0.25):
            parts.append(f'<text x="{cx:.1f}" y="{bot_y - bh - 17:.1f}" text-anchor="middle" font-size="{18 if is_pk else 15}" font-weight="900" fill="{peak_col if is_pk else text_col}">{v}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{bot_y + 28:.1f}" text-anchor="middle" font-size="17" font-weight="800" fill="{peak_col if is_pk else text_col}">{i + 1}月</text>')

    poly_d = " ".join(f"{'M' if idx == 0 else 'L'}{px:.1f},{py:.1f}" for idx, (px, py) in enumerate(pts))
    area_d = f"{poly_d} L{pts[-1][0]:.1f},{bot_y} L{pts[0][0]:.1f},{bot_y} Z"
    parts.append(f'<path d="{area_d}" fill="url(#{gid})"/>')
    parts.append(f'<path d="{poly_d}" fill="none" stroke="{line_col}" stroke-width="3.0" stroke-linejoin="round"/>')
    for px, py in pts:
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.8" fill="#fff" stroke="{line_col}" stroke-width="2.6"/>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_weekday_bars(weekdays: list[int], peak_col: str, bar_col: str, text_col: str, *, radius: int = 6) -> str:
    vals = (weekdays + [0] * 7)[:7]
    peak = max(vals) if any(vals) else 1
    vw, vh = 460, 256
    top_y, bot_y = 42, 214
    step = (vw - 20) / 7
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">']
    for i, v in enumerate(vals):
        x1 = 10 + i * step + 7
        bw = step - 14
        bh = max(10, (bot_y - top_y) * (v / peak)) if v > 0 else 6
        is_pk = v == peak and v > 0
        col = peak_col if is_pk else (bar_col if v > 0 else "rgba(148,163,184,0.22)")
        parts.append(f'<rect x="{x1:.1f}" y="{bot_y - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="{radius}" fill="{col}"/>')
        cx = x1 + bw / 2
        if v > 0:
            parts.append(f'<text x="{cx:.1f}" y="{bot_y - bh - 11:.1f}" text-anchor="middle" font-size="{18 if is_pk else 15}" font-weight="900" fill="{peak_col if is_pk else text_col}">{v}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{bot_y + 28:.1f}" text-anchor="middle" font-size="19" font-weight="800" fill="{peak_col if is_pk else text_col}">周{WEEKDAY_SHORT_ZH[i]}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_radar(axes: list[tuple[str, int]], stroke: str, fill_a: str, fill_b: str, grid_col: str, label_col: str, score_col: str) -> str:
    vw, vh = 440, 360
    cx, cy, r = 220.0, 184.0, 96.0
    n = len(axes) or 5
    angles = [-math.pi / 2 + i * (2 * math.pi / n) for i in range(n)]
    gid = f"rad_{stroke.strip('#')}_{fill_b.strip('#')}"
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">',
        f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="{fill_a}" stop-opacity="0.46"/>'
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
    parts.append(f'<polygon points="{poly_s}" fill="url(#{gid})" stroke="{stroke}" stroke-width="3.4" stroke-linejoin="round"/>')
    for px, py in vpts:
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5.8" fill="#fff" stroke="{stroke}" stroke-width="2.8"/>')

    offsets = [(0, -34, "middle"), (12, -4, "start"), (8, 22, "middle"), (-8, 22, "middle"), (-12, -4, "end")]
    for i, (a, (lbl, sc)) in enumerate(zip(angles, axes)):
        ox, oy, anc = offsets[i % 5]
        lx = cx + math.cos(a) * (r + 14) + ox
        ly = cy + math.sin(a) * (r + 14) + oy
        parts.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anc}" font-size="18" font-weight="800" fill="{label_col}">{_esc(lbl)}</text>')
        parts.append(f'<text x="{lx:.1f}" y="{ly + 21:.1f}" text-anchor="{anc}" font-size="17" font-weight="800" fill="{score_col}">{sc}分</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_polar_clock(hourly: list[int], peak_hour: int, mode: str = "editorial") -> str:
    vals = (hourly + [0] * 24)[:24]
    peak = max(vals) if any(vals) else 1
    vw, vh = 280, 280
    cx, cy, r = 140.0, 140.0, 102.0
    r_in = 40.0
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
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="21" font-weight="900" fill="#161614">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 18}" text-anchor="middle" font-size="13" font-weight="800" fill="#D94A27">专注高峰</text>')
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
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="21" font-weight="900" fill="#BA322A">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 18}" text-anchor="middle" font-size="13" font-weight="800" fill="#5C5850">铜版星盘</text>')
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
            parts.append(f'<line x1="{cx + math.cos(a) * (r_in + 4):.1f}" y1="{cy + math.sin(a) * (r_in + 4):.1f}" x2="{cx + math.cos(a) * ro:.1f}" y2="{cy + math.sin(a) * ro:.1f}" stroke="{col}" stroke-width="{6.2 if is_pk else 4.0}" stroke-linecap="round" stroke-opacity="{1.0 if is_pk else 0.80}"{glow}/>')
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="21" font-weight="900" fill="#39FF14">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 18}" text-anchor="middle" font-size="13" font-weight="800" fill="#38BDF8">峰值波峰</text>')
        tcol = "#8B949E"
    else:
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r_in - 2}" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="2"/>')
        for h, v in enumerate(vals):
            a = math.radians(-90 + h * 15)
            ro = r_in + 4 + (r - r_in - 4) * (0.18 + 0.82 * (v / peak)) if v > 0 else r_in + 8
            is_pk = h == peak_hour and v > 0
            col = "#2563EB" if is_pk else ("#4F46E5" if 18 <= h <= 23 else ("#0EA5E9" if 6 <= h <= 17 else "#10B981"))
            glow = ' style="filter:drop-shadow(0 0 5px #2563EB)"' if is_pk else ""
            parts.append(f'<line x1="{cx + math.cos(a) * (r_in + 4):.1f}" y1="{cy + math.sin(a) * (r_in + 4):.1f}" x2="{cx + math.cos(a) * ro:.1f}" y2="{cy + math.sin(a) * ro:.1f}" stroke="{col}" stroke-width="{6.8 if is_pk else 4.5}" stroke-linecap="round" stroke-opacity="{1.0 if is_pk else 0.82}"{glow}/>')
        parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="22" font-weight="900" fill="#0F172A">{peak_hour:02d}:00</text>')
        parts.append(f'<text x="{cx}" y="{cy + 18}" text-anchor="middle" font-size="13" font-weight="800" fill="#2563EB">极光高峰</text>')
        tcol = "#64748B"

    for hr, lbl in ((0, "00"), (6, "06"), (12, "12"), (18, "18")):
        a = math.radians(-90 + hr * 15)
        parts.append(f'<text x="{cx + math.cos(a) * (r + 20):.1f}" y="{cy + math.sin(a) * (r + 20) + 5:.1f}" text-anchor="middle" font-size="15" font-weight="800" fill="{tcol}">{lbl}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_orbital_constellation_dark(agents: list[dict[str, Any]], loc: str) -> str:
    vw, vh = 290, 240
    cx, cy, r = 145.0, 120.0, 90.0
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">',
        f'<rect x="1" y="1" width="{vw - 2}" height="{vh - 2}" fill="rgba(12,12,10,0.55)" stroke="rgba(229,183,105,0.44)" stroke-width="1.2"/>',
        f'<line x1="14" y1="{cy}" x2="{vw - 14}" y2="{cy}" stroke="rgba(229,183,105,0.22)" stroke-width="1"/>',
        f'<line x1="{cx}" y1="12" x2="{cx}" y2="{vh - 12}" stroke="rgba(229,183,105,0.22)" stroke-width="1"/>',
    ]
    for frac in (0.48, 0.74, 0.96):
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * frac:.1f}" fill="none" stroke="rgba(229,183,105,0.34)" stroke-width="1" stroke-dasharray="3 3"/>')
    if agents:
        cols = ["#D94A27", "#5B8DEF", "#34D399", "#E5B769", "#F472B6"]
        sats = agents[1:5]
        orbs = [(0.66, -34), (0.76, 34), (0.76, 146), (0.66, 214)]
        for i, item in enumerate(sats):
            of, deg = orbs[i]
            ang = math.radians(deg)
            sx, sy = cx + math.cos(ang) * r * of, cy + math.sin(ang) * r * of
            col = cols[i + 1]
            parts.append(f'<line x1="{cx}" y1="{cy}" x2="{sx:.1f}" y2="{sy:.1f}" stroke="{col}" stroke-width="1.6" stroke-opacity="0.7"/>')
            parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="14" fill="{col}" stroke="#141412" stroke-width="2"/>')
            parts.append(f'<text x="{sx:.1f}" y="{sy + 4.5:.1f}" text-anchor="middle" font-size="12.5" font-weight="900" fill="#141412">{i + 2}</text>')
            ly = sy + 25 if sy >= cy else sy - 18
            lbl = item["agent"].split()[0][:12] if len(item["agent"]) > 12 else item["agent"]
            parts.append(f'<text x="{sx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="12" font-weight="800" fill="#F6F1E8">{_esc(lbl)}</text>')
        top = agents[0]
        short = top["agent"].split()[0] if len(top["agent"]) > 8 else top["agent"]
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="34" fill="#D94A27" stroke="#E5B769" stroke-width="2.2"/>')
        parts.append(f'<text x="{cx}" y="{cy - 3}" text-anchor="middle" font-size="14" font-weight="900" fill="#F6F1E8">{_esc(short)}</text>')
        parts.append(f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-size="12.5" font-weight="800" fill="#FCE0D4">{_esc(_fmt(top["tokens"], loc))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_bubble_cluster_glass(agents: list[dict[str, Any]], loc: str) -> str:
    vw, vh = 370, 340
    cx, cy = 185.0, 168.0
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg"><defs>']
    grads = [
        ("bg0", "#3B82F6", "#1D4ED8", "#93C5FD"),
        ("bg1", "#6366F1", "#4338CA", "#A5B4FC"),
        ("bg2", "#10B981", "#047857", "#6EE7B7"),
        ("bg3", "#F59E0B", "#D97706", "#FDE68A"),
        ("bg4", "#0EA5E9", "#0369A1", "#7DD3FC"),
        ("bg5", "#EC4899", "#BE185D", "#F9A8D4"),
    ]
    for gid, c1, c2, _ in grads:
        parts.append(
            f'<linearGradient id="{gid}" x1="15%" y1="10%" x2="85%" y2="90%">'
            f'<stop offset="0%" stop-color="{c1}" stop-opacity="0.88"/>'
            f'<stop offset="100%" stop-color="{c2}" stop-opacity="0.95"/></linearGradient>'
        )
    parts.append("</defs>")
    top6 = agents[:6]
    tot_s = sum(a["sessions"] for a in top6) or 1
    layouts = [(-44, -14, 68), (68, -54, 48), (74, 44, 40), (-8, 88, 36), (-102, 70, 31), (104, 112, 27)]
    for i, item in enumerate(top6):
        ox, oy, br = layouts[i]
        bx, by = cx + ox, cy + oy
        pct = int(round(100 * item["sessions"] / tot_s))
        short = item["agent"].split()[0] if len(item["agent"]) > 11 else item["agent"]
        rim_col = grads[i % 6][3]
        parts.append(
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{br}" fill="url(#bg{i % 6})" '
            f'stroke="{rim_col}" stroke-opacity="0.72" stroke-width="1.6" '
            f'style="filter:drop-shadow(0 10px 18px rgba(15,23,42,0.14))"/>'
        )
        parts.append(
            f'<path d="M{bx - br * 0.56:.1f},{by - br * 0.42:.1f} A{br * 0.72:.1f},{br * 0.72:.1f} 0 0,1 {bx + br * 0.42:.1f},{by - br * 0.56:.1f}" '
            f'fill="none" stroke="#FFFFFF" stroke-opacity="0.48" stroke-width="2.4" stroke-linecap="round"/>'
        )
        if br >= 38:
            fsz = 19 if br > 55 else (11.5 if len(short) >= 10 else 14)
            parts.append(f'<text x="{bx:.1f}" y="{by - 3:.1f}" text-anchor="middle" font-size="{fsz}" font-weight="800" fill="#fff">{_esc(short)}</text>')
            parts.append(f'<text x="{bx:.1f}" y="{by + (19 if br > 55 else 15):.1f}" text-anchor="middle" font-size="{17.5 if br > 55 else 13.5}" font-weight="800" fill="#E0F2FE">{pct}%</text>')
        else:
            short_s = item["agent"].split()[0]
            parts.append(f'<text x="{bx:.1f}" y="{by - 2:.1f}" text-anchor="middle" font-size="11" font-weight="800" fill="#fff">{_esc(short_s[:7])}</text>')
            parts.append(f'<text x="{bx:.1f}" y="{by + 13:.1f}" text-anchor="middle" font-size="12" font-weight="800" fill="#E0F2FE">{pct}%</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_token_sankey_wide(in_t: int, cache_t: int, out_t: int, reason_t: int, loc: str) -> str:
    """Full-width dramatic Bezier Token Flow Sankey for 9:16 mobile view."""
    tot = max(1, in_t + cache_t + out_t + reason_t)
    rows = [
        ("缓存命中", cache_t, "#059669", "#34D399"),
        ("原始输入", in_t, "#2563EB", "#60A5FA"),
        ("模型输出", out_t, "#4F46E5", "#818CF8"),
        ("深度推理", reason_t, "#EA580C", "#FB923C"),
    ]
    vw, vh = 920, 260
    lx, rx = 32.0, 560.0
    parts = [f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg"><defs>']
    for i, (_, _, c1, c2) in enumerate(rows):
        parts.append(f'<linearGradient id="skW{i}" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="{c1}" stop-opacity="0.30"/><stop offset="100%" stop-color="{c2}" stop-opacity="0.76"/></linearGradient>')
    parts.append("</defs>")
    parts.append(f'<rect x="{lx - 14}" y="76" width="18" height="108" rx="9" fill="#0F172A"/>')
    for i, (lbl, val, c1, _) in enumerate(rows):
        frac = val / tot
        pct_s = _fmt_pct(val, tot)
        sy = 92.0 + i * 24.0
        ty = 34.0 + i * 64.0
        thick = max(10.0, min(32.0, 10.0 + 24.0 * frac))
        mx1, mx2 = lx + (rx - lx) * 0.45, lx + (rx - lx) * 0.55
        d = (
            f"M{lx + 6},{sy - thick / 2:.1f} C{mx1:.1f},{sy - thick / 2:.1f} {mx2:.1f},{ty - thick / 2:.1f} {rx - 10},{ty - thick / 2:.1f} "
            f"L{rx - 10},{ty + thick / 2:.1f} C{mx2:.1f},{ty + thick / 2:.1f} {mx1:.1f},{sy + thick / 2:.1f} {lx + 6},{sy + thick / 2:.1f} Z"
        )
        parts.append(f'<path d="{d}" fill="url(#skW{i})"/>')
        parts.append(f'<path d="M{lx + 6},{sy:.1f} C{mx1:.1f},{sy:.1f} {mx2:.1f},{ty:.1f} {rx - 10},{ty:.1f}" fill="none" stroke="{c1}" stroke-width="2.8"/>')
        parts.append(f'<rect x="{rx - 10}" y="{ty - thick / 2:.1f}" width="10" height="{thick:.1f}" rx="5" fill="{c1}"/>')
        parts.append(f'<text x="{rx + 18}" y="{ty + 7:.1f}" font-size="22" font-weight="800" fill="#0F172A">{lbl} ({pct_s})</text>')
        parts.append(f'<text x="{vw - 8}" y="{ty + 7:.1f}" text-anchor="end" font-size="24" font-weight="900" fill="{c1}">{_esc(_fmt(val, loc))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_cyber_hypercube(year: int) -> str:
    return (
        '<svg viewBox="0 0 200 184" width="218" height="198" xmlns="http://www.w3.org/2000/svg">'
        '<defs>'
        '<radialGradient id="tmCore" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="#39FF14" stop-opacity="0.58"/>'
        '<stop offset="55%" stop-color="#38BDF8" stop-opacity="0.18"/>'
        '<stop offset="100%" stop-color="#080D14" stop-opacity="0"/>'
        '</radialGradient>'
        '</defs>'
        '<circle cx="100" cy="88" r="74" fill="url(#tmCore)"/>'
        '<circle cx="100" cy="88" r="68" fill="none" stroke="#1E3A2F" stroke-width="1.2" stroke-dasharray="6 5"/>'
        '<circle cx="100" cy="88" r="52" fill="none" stroke="#1F364D" stroke-width="1"/>'
        '<line x1="18" y1="88" x2="36" y2="88" stroke="#38BDF8" stroke-width="1.4"/>'
        '<line x1="164" y1="88" x2="182" y2="88" stroke="#38BDF8" stroke-width="1.4"/>'
        '<line x1="100" y1="12" x2="100" y2="26" stroke="#39FF14" stroke-width="1.4"/>'
        '<line x1="100" y1="150" x2="100" y2="164" stroke="#39FF14" stroke-width="1.4"/>'
        '<polygon points="100,26 154,57 154,119 100,150 46,119 46,57" fill="rgba(57,255,20,0.06)" stroke="#39FF14" stroke-width="2.2" style="filter:drop-shadow(0 0 6px rgba(57,255,20,0.6))"/>'
        '<polyline points="46,57 100,88 154,57" fill="none" stroke="#39FF14" stroke-width="1.8" stroke-opacity="0.85"/>'
        '<line x1="100" y1="88" x2="100" y2="150" stroke="#39FF14" stroke-width="1.8" stroke-opacity="0.85"/>'
        '<polygon points="100,48 134,68 134,108 100,128 66,108 66,68" fill="rgba(56,189,248,0.12)" stroke="#38BDF8" stroke-width="1.8" style="filter:drop-shadow(0 0 5px rgba(56,189,248,0.55))"/>'
        '<line x1="100" y1="26" x2="100" y2="48" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="3 2"/>'
        '<line x1="154" y1="57" x2="134" y2="68" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="3 2"/>'
        '<line x1="154" y1="119" x2="134" y2="108" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="3 2"/>'
        '<line x1="100" y1="150" x2="100" y2="128" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="3 2"/>'
        '<line x1="46" y1="119" x2="66" y2="108" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="3 2"/>'
        '<line x1="46" y1="57" x2="66" y2="68" stroke="#38BDF8" stroke-width="1.2" stroke-dasharray="3 2"/>'
        '<circle cx="100" cy="88" r="10" fill="#39FF14" style="filter:drop-shadow(0 0 10px #39FF14)"/>'
        '<circle cx="100" cy="88" r="4.5" fill="#E6EDF3"/>'
        '<circle cx="100" cy="26" r="3.5" fill="#39FF14"/><circle cx="154" cy="57" r="3.5" fill="#38BDF8"/>'
        '<circle cx="154" cy="119" r="3.5" fill="#39FF14"/><circle cx="100" cy="150" r="3.5" fill="#38BDF8"/>'
        '<circle cx="46" cy="119" r="3.5" fill="#39FF14"/><circle cx="46" cy="57" r="3.5" fill="#38BDF8"/>'
        f'<text x="100" y="178" text-anchor="middle" font-family="monospace" font-size="13" font-weight="900" fill="#39FF14" letter-spacing="2">WRAPPED::{year}</text>'
        '</svg>'
    )


def _svg_copperplate_chronometer() -> str:
    ticks = []
    for i in range(24):
        a = math.radians(i * 15)
        r1 = 31 if i % 2 == 0 else 34
        ticks.append(f'<line x1="{50 + math.cos(a) * r1:.1f}" y1="{54 + math.sin(a) * r1:.1f}" x2="{50 + math.cos(a) * 38:.1f}" y2="{54 + math.sin(a) * 38:.1f}" stroke="#191917" stroke-width="{1.6 if i % 6 == 0 else 0.9}"/>')
    return (
        '<svg viewBox="0 0 100 104" width="98" height="100" xmlns="http://www.w3.org/2000/svg">'
        '<circle cx="50" cy="11" r="6" fill="none" stroke="#191917" stroke-width="2"/>'
        '<rect x="44" y="15" width="12" height="6" rx="1" fill="#191917"/>'
        '<circle cx="50" cy="54" r="42" fill="none" stroke="#191917" stroke-width="2.4"/>'
        '<circle cx="50" cy="54" r="38" fill="none" stroke="#191917" stroke-width="1.1"/>'
        '<circle cx="50" cy="54" r="24" fill="none" stroke="#BA322A" stroke-width="1" stroke-dasharray="2 2"/>'
        '<ellipse cx="50" cy="54" rx="34" ry="13" fill="none" stroke="#191917" stroke-width="0.9" transform="rotate(-28 50 54)"/>'
        '<ellipse cx="50" cy="54" rx="34" ry="13" fill="none" stroke="#224C86" stroke-width="0.9" transform="rotate(28 50 54)"/>'
        + "".join(ticks)
        + '<line x1="50" y1="54" x2="50" y2="29" stroke="#191917" stroke-width="2.4" stroke-linecap="round"/>'
        '<line x1="50" y1="54" x2="68" y2="63" stroke="#BA322A" stroke-width="2" stroke-linecap="round"/>'
        '<circle cx="50" cy="54" r="3.5" fill="#BA322A" stroke="#191917" stroke-width="1.2"/>'
        '</svg>'
    )


def _svg_activity_rings(cache_pct: int, streak_ratio: float, breadth_ratio: float) -> str:
    vw, vh = 190, 190
    cx, cy = 95.0, 95.0
    rings = [
        (80, 14, max(0.08, min(0.99, cache_pct / 100.0)), "#059669", "#D1FAE5"),
        (61, 14, max(0.08, min(0.99, streak_ratio)), "#2563EB", "#DBEAFE"),
        (42, 14, max(0.08, min(0.99, breadth_ratio)), "#4F46E5", "#E0E7FF"),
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
    parts.append(f'<text x="{cx}" y="{cy - 2}" text-anchor="middle" font-size="24" font-weight="900" fill="#0F172A">{cache_pct}%</text>')
    parts.append(f'<text x="{cx}" y="{cy + 18}" text-anchor="middle" font-size="14" font-weight="800" fill="#059669">三环</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_guilloche_band(ink: str = "#191917", accent: str = "#BA322A") -> str:
    vw, vh = 940, 28
    cy = vh / 2
    parts = [
        f'<svg viewBox="0 0 {vw} {vh}" width="100%" height="{vh}" xmlns="http://www.w3.org/2000/svg">',
        f'<line x1="0" y1="1" x2="{vw}" y2="1" stroke="{ink}" stroke-opacity="0.7" stroke-width="1.2"/>',
        f'<line x1="0" y1="{vh - 1}" x2="{vw}" y2="{vh - 1}" stroke="{ink}" stroke-opacity="0.7" stroke-width="1.2"/>',
    ]
    waves = [(0.042, 0.0, 10.0, ink, 0.55), (0.042, math.pi, 10.0, ink, 0.55), (0.084, 1.0, 6.5, accent, 0.65)]
    for freq, ph, amp, col, op in waves:
        d = " ".join(f"{'M' if i == 0 else 'L'}{i * 4},{cy + math.sin(i * 4 * freq + ph) * amp:.1f}" for i in range(vw // 4 + 1))
        parts.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-opacity="{op}" stroke-width="1.2"/>')
    for k in range(7):
        rx = (k + 0.5) * (vw / 7)
        parts.append(f'<circle cx="{rx:.1f}" cy="{cy}" r="8" fill="#FCFAF5" stroke="{ink}" stroke-width="1.2"/>')
        parts.append(f'<polygon points="{rx:.1f},{cy - 5} {rx + 5:.1f},{cy} {rx:.1f},{cy + 5} {rx - 5:.1f},{cy}" fill="{accent}"/>')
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
            parts.append(f'<polygon points="{x + 3},{vh - 3} {x + u / 2},3 {x + u - 3},{vh - 3}" fill="{col}"/>')
        elif k == 2:
            parts.append(f'<circle cx="{x + u / 2}" cy="{vh / 2}" r="7.5" fill="none" stroke="#161614" stroke-width="1.5"/><circle cx="{x + u / 2}" cy="{vh / 2}" r="3" fill="#D94A27"/>')
        elif k == 3:
            parts.append(f'<path d="M{x + 4},{vh - 3} L{x + 11},3 M{x + 11},{vh - 3} L{x + 18},3 M{x + 18},{vh - 3} L{x + 25},3" stroke="{col}" stroke-width="1.5"/>')
        elif k == 4:
            parts.append(f'<rect x="{x + 5}" y="4" width="{u - 10}" height="{vh - 8}" fill="{col}"/>')
        else:
            parts.append(f'<line x1="{x + u / 2}" y1="3" x2="{x + u / 2}" y2="{vh - 3}" stroke="#161614" stroke-width="1.3"/><line x1="{x + 4}" y1="{vh / 2}" x2="{x + u - 4}" y2="{vh / 2}" stroke="#161614" stroke-width="1.3"/>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_wax_seal(rank_code: str, year: int, size: int = 148) -> str:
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
        f'<svg viewBox="0 0 164 164" width="{size}" height="{size}" xmlns="http://www.w3.org/2000/svg" style="filter:drop-shadow(0 8px 14px rgba(156,42,18,0.34))">'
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
        wy = 18 + row * 13
        d = " ".join(f"{'M' if i == 0 else 'L'}{94 + i * 6},{wy + math.sin(i * 0.9) * 4.0:.1f}" for i in range(24))
        waves.append(f'<path d="{d}" fill="none" stroke="#224C86" stroke-opacity="0.72" stroke-width="1.6"/>')
    return (
        '<svg viewBox="0 0 242 90" width="232" height="86" xmlns="http://www.w3.org/2000/svg" style="transform:rotate(-5deg);opacity:0.86">'
        '<circle cx="45" cy="45" r="39" fill="none" stroke="#224C86" stroke-width="2.4"/>'
        '<circle cx="45" cy="45" r="32" fill="none" stroke="#224C86" stroke-opacity="0.6" stroke-width="1.1"/>'
        '<text x="45" y="32" text-anchor="middle" font-size="11" font-weight="800" fill="#224C86">本地核验</text>'
        f'<text x="45" y="52" text-anchor="middle" font-size="17" font-weight="900" fill="#224C86">{year}</text>'
        f'<text x="45" y="68" text-anchor="middle" font-size="10.5" font-weight="800" fill="#224C86">{agent_count:02d} 平台</text>'
        + "".join(waves)
        + "</svg>"
    )


def _svg_datamatrix(seed: int, size: int = 92, fill: str = "#191917") -> str:
    rnd = random.Random(seed + 997)
    cell = size / 11
    rects = []
    for r in range(11):
        for c in range(11):
            is_b = r == 10 or c == 0 or (r == 0 and c % 2 == 0) or (c == 10 and r % 2 == 0)
            if is_b or rnd.random() < 0.48:
                rects.append(f'<rect x="{c * cell:.1f}" y="{r * cell:.1f}" width="{cell - 0.4:.1f}" height="{cell - 0.4:.1f}" fill="{fill}"/>')
    return f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" xmlns="http://www.w3.org/2000/svg">{"".join(rects)}</svg>'


def _svg_barcode(seed: int, w: int = 880, h: int = 50) -> str:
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


def _render_radar_axis_bars(
    axes: list[tuple[str, int]],
    bar_cols: list[str],
    track_bg: str,
    label_col: str,
    *,
    radius: int = 99,
) -> str:
    rows = []
    for i, (lbl, sc) in enumerate(axes):
        c = bar_cols[i % len(bar_cols)]
        rows.append(
            f'<div style="display:flex;flex-direction:column;gap:6px">'
            f'<div style="display:flex;justify-content:space-between;align-items:baseline">'
            f'<span style="font-size:21px;font-weight:900;color:{label_col}">{_esc(lbl)}</span>'
            f'<span class="tnum" style="font-size:21px;font-weight:900;color:{c}">{sc} / 100</span></div>'
            f'<div style="height:13px;border-radius:{radius}px;background:{track_bg};overflow:hidden">'
            f'<div style="height:100%;width:{max(8, min(100, sc))}%;border-radius:{radius}px;background:{c}"></div></div></div>'
        )
    return f'<div style="display:flex;flex-direction:column;justify-content:space-between;gap:14px;height:100%">{"".join(rows)}</div>'


# ======================================================================
# Shared CSS (9:16 Mobile Full-Screen 1080x1920)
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
  width: 1080px; height: 1920px; position: relative; overflow: hidden;
  flex: 0 0 1920px; user-select: none;
}
.card > :not(.grain-overlay):not(.ed-crop):not(.ed-sticker):not(.rc-tape):not(.bt-float-chip) { flex-shrink: 0; }
.grain-overlay {
  position: absolute; inset: 0; pointer-events: none; z-index: 40;
  opacity: 0.05; mix-blend-mode: overlay;
}
.tnum { font-variant-numeric: tabular-nums; }
.unit {
  font-family: var(--font-sans); font-size: 0.42em; font-weight: 800;
  margin-left: 5px; opacity: 0.85; letter-spacing: 0;
}
.print-cutout {
  mix-blend-mode: multiply;
  filter: brightness(1.09) contrast(1.22);
  -webkit-mask-image: radial-gradient(ellipse 90% 90% at 50% 50%, #000 74%, transparent 100%);
  mask-image: radial-gradient(ellipse 90% 90% at 50% 50%, #000 74%, transparent 100%);
}

/* ================= THEME 1: EDITORIAL (9:16) ================= */
.card.ed {
  background-color: #F4F0E8;
  background-size: cover; background-position: center;
  color: #161614;
  padding: 34px 38px 30px;
  display: flex; flex-direction: column; gap: 18px;
}
.ed::before {
  content: ""; position: absolute; inset: 0; pointer-events: none;
  background: linear-gradient(rgba(244,240,232,0.28), rgba(244,240,232,0.34)),
              repeating-linear-gradient(90deg, rgba(22,22,20,0.028) 0 1px, transparent 1px 84px);
}
.ed > :not(.grain-overlay):not(.ed-crop):not(.ed-sticker) { position: relative; z-index: 2; }
.ed-crop { position: absolute; width: 20px; height: 20px; border-color: rgba(22,22,20,0.38); pointer-events: none; z-index: 15; }
.ed-crop.tl { top: 12px; left: 12px; border-top: 1.5px solid; border-left: 1.5px solid; }
.ed-crop.tr { top: 12px; right: 12px; border-top: 1.5px solid; border-right: 1.5px solid; }
.ed-crop.bl { bottom: 12px; left: 12px; border-bottom: 1.5px solid; border-left: 1.5px solid; }
.ed-crop.br { bottom: 12px; right: 12px; border-bottom: 1.5px solid; border-right: 1.5px solid; }
.ed-masthead {
  display: flex; align-items: center; justify-content: space-between;
  border-top: 3.5px solid #161614; border-bottom: 1.5px solid #C8C2B6;
  padding: 10px 0 9px;
}
.ed-brand { font-family: var(--font-serif); font-size: 25px; font-weight: 900; letter-spacing: 1px; display: flex; align-items: center; gap: 10px; }
.ed-cmyk { display: inline-flex; gap: 5px; }
.ed-cmyk i { display: inline-block; width: 12px; height: 12px; }
.ed-mid { font-size: 19px; font-weight: 700; color: #58534A; }
.ed-pg { font-size: 19px; font-weight: 800; color: #D94A27; }
.ed-hero {
  position: relative; background-color: #181816; background-size: cover; background-position: center;
  border: 2px solid #161614; color: #F6F1E8; overflow: hidden; flex-shrink: 0;
  box-shadow: 0 14px 32px rgba(22,22,20,0.20);
}
.ed-hero-scrim {
  position: absolute; inset: 0;
  background: linear-gradient(90deg, rgba(18,18,16,0.93) 0%, rgba(18,18,16,0.80) 54%, rgba(18,18,16,0.22) 86%, rgba(18,18,16,0.08) 100%);
}
.ed-hero-inner { position: relative; z-index: 2; padding: 28px 30px 0; }
.ed-watermark {
  position: absolute; right: 18px; bottom: -26px; font-size: 220px; font-weight: 900; line-height: 1;
  color: rgba(246,241,232,0.055); pointer-events: none; z-index: 1; font-family: var(--font-mono);
}
.ed-sticker {
  position: absolute; z-index: 20; padding: 9px 18px; font-size: 18px; font-weight: 900;
  border: 2px solid #161614; box-shadow: 4px 4px 0 #161614; letter-spacing: 0.4px;
}
.ed-panel {
  background: rgba(249,246,239,0.88); border: 1.5px solid #C8C2B6; position: relative;
}
.ed-panel.strong { border: 2px solid #161614; background: rgba(250,247,241,0.95); }
.ed-halftone {
  background-image: radial-gradient(rgba(22,22,20,0.14) 1.2px, transparent 1.2px);
  background-size: 7px 7px;
}
.ed-kpi-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.ed-kpi {
  background: rgba(249,246,239,0.92); border: 1.5px solid #C8C2B6;
  border-top: 7px solid var(--accent, #D94A27); padding: 26px 24px 24px;
  position: relative; overflow: hidden;
}
.ed-kpi-bgnum {
  position: absolute; right: 14px; bottom: -18px; font-size: 112px; font-weight: 900;
  color: rgba(22,22,20,0.045); font-family: var(--font-mono); pointer-events: none;
}
.ed-footer {
  margin-top: auto; border-top: 2.5px solid #161614; padding-top: 12px;
  display: flex; justify-content: space-between; align-items: center;
  font-size: 18px; font-weight: 700; color: #58534A;
}

/* ================= THEME 2: RECEIPT (9:16) ================= */
.card.rc {
  background-color: #DED8CC; background-size: cover; background-position: center;
  padding: 28px 32px; display: flex; justify-content: center; align-items: stretch;
}
.rc-tape {
  position: absolute; width: 162px; height: 42px; z-index: 25;
  background: rgba(245, 238, 214, 0.72);
  border-left: 2px dashed rgba(180,168,136,0.55); border-right: 2px dashed rgba(180,168,136,0.55);
  box-shadow: 0 3px 10px rgba(24,18,12,0.14); backdrop-filter: blur(2px);
}
.rc-tape.tl { top: 10px; left: 48px; transform: rotate(-16deg); }
.rc-tape.tr { top: 12px; right: 46px; transform: rotate(14deg); }
.rc-slip {
  position: relative; width: 100%; height: 100%;
  background-color: #FCFAF5;
  background-image:
    radial-gradient(ellipse at 50% 0%, rgba(255,255,255,0.6), transparent 60%),
    linear-gradient(180deg, rgba(235,228,214,0.16) 0%, transparent 18%, transparent 48%, rgba(40,34,26,0.05) 50%, rgba(255,255,255,0.42) 51%, transparent 54%, transparent 100%);
  box-shadow: 0 22px 46px rgba(28,22,15,0.32), 0 4px 12px rgba(28,22,15,0.16);
  padding: 30px 36px 26px;
  display: flex; flex-direction: column; gap: 15px; color: #191917;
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
    10% calc(100% - 8px), 8.5% 100%, 7% calc(100% - 8px), 5.5% 100%, 4% calc(100% - 8px), 2.5% 100%, 1% calc(100% - 8px), 0% 100%
  );
}
.rc-frieze { width: 100%; height: 28px; object-fit: cover; mix-blend-mode: multiply; opacity: 0.90; filter: brightness(1.06) contrast(1.16); }
.rc-double { border-top: 2px solid #191917; border-bottom: 1px solid #191917; height: 5px; }
.rc-dashed { border-top: 1.5px dashed #B8B0A2; }
.rc-dot-row { display: flex; align-items: baseline; gap: 8px; font-size: 21px; font-weight: 800; }
.rc-dot-leader { flex: 1; border-bottom: 2px dotted #B4ACA0; transform: translateY(-4px); }
.rc-stamp {
  position: absolute; border: 3px solid #BA322A; color: #BA322A; border-radius: 8px;
  padding: 6px 14px; font-weight: 900; text-align: center; pointer-events: none;
  background: rgba(252,250,245,0.72); opacity: 0.88;
  box-shadow: inset 0 0 0 2px #FCFAF5, inset 0 0 0 3.5px rgba(186,50,42,0.55);
  filter: url(#ink-rough);
}
.rc-stamp.blue { border-color: #224C86; color: #224C86; box-shadow: inset 0 0 0 2px #FCFAF5, inset 0 0 0 3.5px rgba(34,76,134,0.55); }
.rc-footer {
  margin-top: auto; border-top: 1.5px dashed #B4ACA0; padding-top: 10px;
  display: flex; justify-content: space-between; font-size: 17px; font-weight: 700; color: #646058;
}

/* ================= THEME 3: BENTO LIGHT (9:16) ================= */
.card.bt {
  background-color: #EEF2F8;
  background-size: cover; background-position: center;
  padding: 32px 36px 28px; display: flex; flex-direction: column; gap: 18px; color: #0F172A;
}
.bt::before {
  content: ""; position: absolute; inset: 0; pointer-events: none;
  background:
    radial-gradient(circle at 12% 8%, rgba(59,130,246,0.12), transparent 38%),
    radial-gradient(circle at 88% 92%, rgba(16,185,129,0.11), transparent 40%),
    linear-gradient(rgba(241,245,251,0.48), rgba(238,243,250,0.56)),
    radial-gradient(rgba(15,23,42,0.065) 1px, transparent 1px);
  background-size: 100% 100%, 100% 100%, 100% 100%, 20px 20px;
}
.bt > :not(.grain-overlay):not(.bt-float-chip) { position: relative; z-index: 2; }
.bt-header { display: flex; justify-content: space-between; align-items: center; }
.bt-pill-nav {
  display: flex; align-items: center; gap: 10px; padding: 8px 18px; border-radius: 99px;
  background: rgba(255,255,255,0.90); border: 1px solid rgba(203,213,225,0.92);
  box-shadow: 0 4px 12px rgba(15,23,42,0.06), inset 0 1px 0 #fff;
}
.bt-dot { width: 10px; height: 10px; border-radius: 50%; background: #CBD5E1; }
.bt-dot.on { background: #2563EB; box-shadow: 0 0 8px rgba(37,99,235,0.6); }
.bt-glass {
  background: rgba(255,255,255,0.87);
  backdrop-filter: blur(22px) saturate(160%);
  border: 1.5px solid rgba(255,255,255,0.96);
  border-radius: 28px;
  box-shadow: 0 14px 32px rgba(15,23,42,0.08), 0 2px 6px rgba(37,99,235,0.05), inset 0 1.5px 0 #FFFFFF;
  position: relative;
}
.bt-hero {
  border-radius: 30px; position: relative; overflow: hidden; color: #fff; flex-shrink: 0;
  box-shadow: 0 20px 44px rgba(15,23,42,0.28), inset 0 1px 0 rgba(255,255,255,0.28);
  border: 1.5px solid rgba(148,163,184,0.34);
  background-color: #0B1124; background-size: cover; background-position: center;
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
.bt-footer {
  margin-top: auto; display: flex; justify-content: space-between; align-items: center;
  font-size: 17px; font-weight: 700; color: #64748B; padding: 4px 4px 0;
}

/* ================= THEME 4: LINUX TERMINAL (9:16) ================= */
.card.tm {
  background:
    radial-gradient(circle at 15% 12%, rgba(57,255,20,0.09), transparent 42%),
    radial-gradient(circle at 86% 88%, rgba(56,189,248,0.10), transparent 45%),
    linear-gradient(160deg, #06090F 0%, #0A1018 55%, #070D14 100%);
  padding: 24px 24px; display: flex; flex-direction: column; color: #E6EDF3;
  font-family: var(--font-mono);
}
.card.tm::after {
  content: ""; position: absolute; inset: 0; pointer-events: none; z-index: 35;
  background: repeating-linear-gradient(0deg, rgba(255,255,255,0.022) 0 1px, transparent 1px 3px);
}
.tm-win {
  position: relative; z-index: 2; flex: 1; display: flex; flex-direction: column;
  background: rgba(11, 16, 24, 0.95);
  border: 1.5px solid #263549; border-radius: 16px; overflow: hidden;
  box-shadow: 0 24px 54px rgba(0,0,0,0.68), 0 0 0 1px rgba(57,255,20,0.09), inset 0 1px 0 rgba(255,255,255,0.07);
}
.tm-titlebar {
  height: 48px; background: #121A26; border-bottom: 1.5px solid #243245;
  padding: 0 20px; display: flex; align-items: center; justify-content: space-between; flex-shrink: 0;
}
.tm-dots { display: flex; gap: 9px; align-items: center; }
.tm-dots i { width: 14px; height: 14px; border-radius: 50%; display: inline-block; }
.tm-body {
  flex: 1; padding: 18px 22px 16px; display: flex; flex-direction: column; gap: 16px; overflow: hidden;
  background-image:
    linear-gradient(rgba(56,189,248,0.032) 1px, transparent 1px),
    linear-gradient(90deg, rgba(56,189,248,0.032) 1px, transparent 1px);
  background-size: 32px 32px;
}
.tm-body > * { flex-shrink: 0; }
.tm-prompt {
  font-size: 18.5px; font-weight: 800; display: flex; align-items: center; gap: 9px;
  background: rgba(18, 27, 40, 0.92); border: 1px solid #223044; border-radius: 9px; padding: 9px 16px;
}
.tm-box {
  position: relative; background: rgba(11, 17, 26, 0.92);
  border: 1.5px solid #1F2E42; border-radius: 11px; padding: 18px 18px 15px;
}
.tm-box.glow-g { background: rgba(14, 23, 34, 0.96); border-color: rgba(57,255,20,0.52); box-shadow: inset 0 0 26px rgba(57,255,20,0.05); }
.tm-box.glow-c { background: rgba(13, 21, 32, 0.95); border-color: rgba(56,189,248,0.50); box-shadow: inset 0 0 24px rgba(56,189,248,0.05); }
.tm-box-tag {
  position: absolute; top: -12px; left: 16px; background: #0B1018; padding: 0 9px;
  font-size: 15.5px; font-weight: 800; color: #38BDF8; letter-spacing: 0.4px;
}
.tm-box-tag.g { color: #39FF14; }
.tm-box-tag.y { color: #FBBF24; }
.tm-box-tag.m { color: #C084FC; }
.tm-bar-track {
  height: 12px; background: #162130; border: 1px solid #233348; border-radius: 3px; overflow: hidden;
}
.tm-statusbar {
  height: 42px; background: #0B111A; border-top: 1.5px solid #243245;
  display: flex; align-items: stretch; justify-content: space-between; font-size: 16px; font-weight: 800; flex-shrink: 0;
}
.tm-seg { display: flex; align-items: center; padding: 0 16px; gap: 8px; }
"""

GLOBAL_SVG_DEFS = (
    '<svg width="0" height="0" style="position:absolute" xmlns="http://www.w3.org/2000/svg">'
    '<defs>'
    '<filter id="ink-rough"><feTurbulence type="fractalNoise" baseFrequency="0.16" numOctaves="2" result="n"/>'
    '<feDisplacementMap in="SourceGraphic" in2="n" scale="1.35" xChannelSelector="R" yChannelSelector="G"/></filter>'
    '</defs></svg>'
)

GRAIN_SVG = (
    '<svg class="grain-overlay" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">'
    '<filter id="fg"><feTurbulence type="fractalNoise" baseFrequency="0.80" numOctaves="3" stitchTiles="stitch"/></filter>'
    '<rect width="100%" height="100%" filter="url(#fg)"/></svg>'
)


def _render_heatmap_with_sidecar(
    data: dict[str, Any],
    heat_cols: list[str],
    label_col: str,
    sidecar_items: list[tuple[str, str, str, str]],
    *,
    radius: int = 4,
    glow_col: str = "",
    card_bg: str,
    card_border: str,
    sub_col: str,
) -> str:
    svg_hm, _ = _svg_heatmap(
        data["daily_counts"], data["year"], heat_cols, label_col, radius=radius, glow_col=glow_col
    )
    cards = "".join(
        f'<div style="background:{card_bg};border:{card_border};border-radius:10px;padding:11px 14px;display:flex;justify-content:space-between;align-items:center">'
        f'<div><div style="font-size:15px;font-weight:800;color:{sub_col}">{_esc(k)}</div>'
        f'<div style="font-size:13.5px;font-weight:700;color:{sub_col};opacity:0.85;margin-top:2px">{_esc(sub)}</div></div>'
        f'<div class="tnum" style="font-size:28px;font-weight:900;color:{col}">{_esc(val)}</div></div>'
        for k, val, sub, col in sidecar_items
    )
    return (
        '<div style="display:grid;grid-template-columns:1fr 248px;gap:16px;align-items:center;height:224px">'
        f'<div style="height:224px">{svg_hm}</div>'
        f'<div style="display:flex;flex-direction:column;gap:10px">{cards}</div>'
        '</div>'
    )


# ======================================================================
# THEME 1: EDITORIAL (瑞士印艺典藏画报 · 9:16 手机全屏版)
# ======================================================================
def _ed_masthead(data: Mapping[str, Any], page: int, tag: str) -> str:
    return (
        '<div class="ed-crop tl"></div><div class="ed-crop tr"></div><div class="ed-crop bl"></div><div class="ed-crop br"></div>'
        '<div class="ed-masthead">'
        '<div class="ed-brand">智能体年鉴 <span class="ed-cmyk"><i style="background:#161614"></i><i style="background:#D94A27"></i><i style="background:#224E9C"></i><i style="background:#226E4C"></i><i style="background:#B68434"></i></span></div>'
        f'<div class="ed-mid">{data["year"]} 年度人物卷宗 · {_esc(tag)}</div>'
        f'<div class="ed-pg tnum">FIG.0{page} · 第 0{page}/04 联</div>'
        '</div>'
    )


def _build_ed_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]
    bg_paper = _asset_uri("gflow_ed_paper_bg.jpg")
    hero1 = _asset_uri("scene_editorial_hero.jpg")
    hero2 = _asset_uri_first("gflow_ed_p2_hero.jpg", "scene_editorial_rhythm.jpg", "scene_editorial_hero.jpg")
    hero3 = _asset_uri("scene_editorial_rhythm.jpg")
    hero4 = _asset_uri("scene_editorial_finale.jpg")
    motif1 = _asset_uri("motif_swiss_editorial.jpg")
    closing = _asset_uri_first("gflow_ed_closing_seal_art.jpg", "gflow_ed_red_seal.jpg", "motif_swiss_agents.jpg")

    # ---- Editorial P01 (9:16) ----
    kpis = [
        ("01", "协作场次", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次深度往返 · {data['agent_count']} 端协同", "#D94A27", "crown"),
        ("02", "问答往返", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 轮思想对话", "#161614", "layers"),
        ("03", "自动执行", f"{data['tool_calls']:,}", f"每条消息撬动 {data['tool_per_msg']}× 工具 · 约省 {data['saved_work_days']} 工作日" if data["tool_calls"] > 0 else "纯思辨高密对话流", "#224E9C", "terminal"),
        ("04", "在场天数", f"{data['active_days']:,}<span class='unit'>天</span>", f"跨度 {data['span_days']} 天 · 出勤率 {data['attendance_pct']}% · 连击 {data['streak_n']} 天", "#226E4C", "flame"),
    ]
    kpi_html = "".join(
        f'<div class="ed-kpi" style="--accent:{col};height:242px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div class="ed-kpi-bgnum">{num}</div>'
        f'<div style="display:flex;justify-content:space-between;align-items:center">'
        f'<span style="font-size:22px;font-weight:800;color:#58534A">{num} · {lbl}</span>'
        f'<span style="display:inline-flex;padding:8px;background:rgba(22,22,20,0.06)">{_svg_icon(ico, 24, col)}</span></div>'
        f'<div class="tnum" style="font-size:84px;font-weight:900;line-height:1.04;color:{col if num not in ("01","02") else "#161614"}">{val}</div>'
        f'<div style="font-size:19px;font-weight:700;color:#58534A">{sub}</div>'
        '</div>'
        for num, lbl, val, sub, col, ico in kpis
    )
    tag_cols = [("#F6E2DB", "#D94A27"), ("#E0EAF8", "#224E9C"), ("#DEEFE7", "#226E4C"), ("#F4ECDA", "#9E6D1F"), ("#ECE8E0", "#161614"), ("#F6E2DB", "#D94A27")]
    tags_html = "".join(
        f'<span style="background:{bg};color:{fg};border:1.5px solid {fg};padding:9px 18px;font-size:20px;font-weight:800">{_esc(t)}</span>'
        for t, (bg, fg) in zip(data["tags"], tag_cols)
    )
    story_lead = (
        f"从 {data['first_mmdd']} 启程至 {data['last_mmdd']}，你与 {data['agent_count']} 位本地智能体并肩 {data['active_days']} 天"
        + (f"——替你多干了 ≈ {data['saved_work_days']} 个工作日。" if data["saved_work_days"] > 0 else "，写下全年思考轨迹。")
    )
    p1 = (
        f'<div class="card ed" id="ed-01" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 1, "卷首概览")
        + f'<div class="ed-hero" style="height:560px;background-image:url(\'{hero1}\')">'
        '<div class="ed-hero-scrim"></div><div class="ed-watermark">01</div>'
        '<div class="ed-hero-inner" style="display:flex;flex-direction:column;height:calc(100% - 70px);justify-content:center">'
        '<div style="display:flex;gap:12px;align-items:center;margin-bottom:24px">'
        f'<span style="background:#D94A27;color:#F6F1E8;padding:8px 18px;font-size:19px;font-weight:900">{data["year"]} 年度卷宗 · 序</span>'
        f'<span style="border:1.5px solid #B68434;color:#E5B769;background:rgba(24,24,22,0.84);padding:7px 16px;font-size:19px;font-weight:800">LV.{data["rpg_level"]} · {data["rank_code"]}</span>'
        '</div>'
        '<div style="font-size:25px;font-weight:700;color:#D4CEC2">这一年，流经你指尖的思考尺度 · 全年累计处理 Token 总量</div>'
        f'<div class="tnum" style="font-size:162px;font-weight:900;line-height:1.02;letter-spacing:-3px;margin:14px 0 16px">{_esc(_fmt(data["tokens"], loc))}</div>'
        f'<div class="tnum" style="font-size:22px;font-weight:800;color:#F0A084">精确 {data["tokens"]:,} Token · 缓存命中 {data["cache_pct"]}% · {_esc(data["loyalty_tag"])}</div>'
        '</div>'
        '<div style="position:absolute;left:0;right:0;bottom:0;height:70px;background:rgba(14,14,12,0.92);border-top:3px solid #D94A27;padding:0 30px;display:flex;justify-content:space-between;align-items:center;z-index:3">'
        f'<span style="font-size:23px;font-weight:800;color:#F6F1E8">{_esc(data["analogy_line"])}</span>'
        f'<span class="tnum" style="font-size:20px;font-weight:900;color:#E5B769">{_esc(data["first_mmdd"])} → {_esc(data["last_mmdd"])}</span>'
        '</div></div>'
        f'<div class="ed-sticker" style="top:124px;right:52px;background:#F6F1E8;color:#D94A27;transform:rotate(3deg)">★ 出勤率 {data["attendance_pct"]}%</div>'
        f'<div class="ed-panel" style="padding:18px 24px;border-left:7px solid #161614;font-family:var(--font-serif);font-size:23px;font-weight:800;line-height:1.45;color:#161614">{_esc(story_lead)}</div>'
        + f'<div class="ed-kpi-grid">{kpi_html}</div>'
        # Mid-section 2-col highlight preview bar
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">'
        '<div class="ed-panel" style="padding:18px 22px;display:flex;justify-content:space-between;align-items:center">'
        '<div><div style="font-size:17px;font-weight:800;color:#58534A">缓存省算力估算</div>'
        f'<div style="font-size:16px;font-weight:700;color:#6E685E;margin-top:3px">命中 {data["cache_pct"]}% · 折合打 {data["cache_pay_fold"]} 折</div></div>'
        f'<div class="tnum" style="font-size:36px;font-weight:900;color:#D94A27">≈ {_esc(data["est_saved_str"])}</div></div>'
        '<div class="ed-panel" style="padding:18px 22px;display:flex;justify-content:space-between;align-items:center">'
        f'<div><div style="font-size:17px;font-weight:800;color:#58534A">专注生物钟 · {_esc(data["chrono_title"])}</div>'
        f'<div style="font-size:16px;font-weight:700;color:#6E685E;margin-top:3px">黄金窗 {_esc(data["golden_window"])} · {data["peak_weekday_zh"]}最忙</div></div>'
        f'<div class="tnum" style="font-size:36px;font-weight:900;color:#224E9C">{data["peak_hour"]:02d}:00</div></div>'
        '</div>'
        + f'<div>{_svg_bauhaus_ribbon()}</div>'
        + '<div class="ed-panel strong" style="padding:24px 26px;display:flex;justify-content:space-between;align-items:center;gap:20px;flex:1">'
        '<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;height:100%">'
        f'<div style="font-size:25px;font-weight:900;color:#D94A27">年度人格签 · {_esc(data["personality"])} <span style="color:#58534A;font-size:18px;font-weight:700">（{_esc(data["rank_title"])}）</span></div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:12px">{tags_html}</div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:15px;font-weight:700;color:#7A746A;letter-spacing:0.8px">EDITION {data["year"]} · LOCAL ARCHIVE · {data["agent_count"]} AGENTS · 0B UPLOAD</div>'
        '</div>'
        f'<img class="print-cutout" src="{motif1}" style="width:176px;height:176px;object-fit:contain;flex-shrink:0"/>'
        '</div>'
        '<div class="ed-footer"><span>本机孤本印制 · 零字节离境 · 瑞士印艺典藏卷</span><span style="color:#161614">下一页 → 02 灵魂搭档与兵器谱</span></div>'
        '</div>'
    )

    # ---- Editorial P02 (9:16 — Top 6 Agents + Models|DNA + Full-Width Tool Arsenal!) ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    bar_cols = ["#D94A27", "#161614", "#224E9C", "#226E4C", "#B68434", "#7C3AED"]
    agent_rows = "".join(
        '<div style="display:grid;grid-template-columns:38px 240px 1fr 144px;align-items:center;gap:14px;padding:12px 0;border-bottom:1px solid #D8D1C4">'
        f'<div class="tnum" style="width:36px;height:36px;background:{bar_cols[i % 6]};color:#F6F1E8;display:flex;align-items:center;justify-content:center;font-size:19px;font-weight:900">{i + 1}</div>'
        f'<div><div style="font-size:24px;font-weight:900;line-height:1.1">{_esc(item["agent"])}</div><div class="tnum" style="font-size:16.5px;font-weight:700;color:#6E685E;margin-top:3px">{item["sessions"]:,}次 ({int(round(100 * item["sessions"] / tot_s))}%) · {_esc(_fmt(item["tools"], loc))}工具</div></div>'
        f'<div class="ed-halftone" style="height:20px;border:1px solid #C8C2B6;overflow:hidden"><div style="height:100%;width:{max(4, round(100 * item["sessions"] / max_s, 1))}%;background:{bar_cols[i % 6]}"></div></div>'
        f'<div class="tnum" style="text-align:right;font-size:25px;font-weight:900;color:{bar_cols[i % 6]}">{_esc(_fmt(item["tokens"], loc))}</div>'
        '</div>'
        for i, item in enumerate(agents[:6])
    )
    mod_cards = "".join(
        f'<div style="background:{"#F8E5DE" if i==0 else "#FAF7F1"};border:1.5px solid {"#D94A27" if i==0 else "#161614"};padding:13px 15px;display:flex;justify-content:space-between;align-items:center">'
        f'<span style="font-family:var(--font-mono);font-size:19px;font-weight:800;color:{"#D94A27" if i==0 else "#161614"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(mod)}</span>'
        f'<span class="tnum" style="font-size:14px;font-weight:900;color:{"#D94A27" if i==0 else "#7A746A"};flex-shrink:0;margin-left:8px">#0{i + 1}</span></div>'
        for i, mod in enumerate(data["top_models"][:4])
    )
    ctopics = data["clean_topics"]
    tot_tp = sum(c for _, c, _ in ctopics) or 1
    max_tp = max((c for _, c, _ in ctopics), default=1) or 1
    tp_cols = ["#224E9C", "#D94A27", "#226E4C", "#9A9285"]
    topic_rows = "".join(
        f'<div style="display:grid;grid-template-columns:96px 1fr 62px;align-items:center;gap:12px">'
        f'<span style="font-size:20px;font-weight:800;color:{"#7A746A" if is_o else "#161614"}">{_esc(tl)}</span>'
        f'<div style="height:16px;background:#E2DCD0"><div style="height:100%;width:{max(6, round(100 * tc / max_tp, 1))}%;background:{"#A49D91" if is_o else tp_cols[i % 3]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:19px;font-weight:900;color:{"#7A746A" if is_o else tp_cols[i % 3]}">{_fmt_pct(tc, tot_tp)}</span></div>'
        for i, (tl, tc, is_o) in enumerate(ctopics)
    )
    tools = data["norm_tools"][:5]
    max_t = max((c for _, c in tools), default=1) or 1
    tool_rows = "".join(
        f'<div style="display:grid;grid-template-columns:220px 1fr 140px;align-items:center;gap:16px">'
        f'<span style="font-family:var(--font-mono);font-size:23px;font-weight:900;color:#161614"><span style="color:{bar_cols[i % 5]};margin-right:8px">0{i + 1}</span>{_esc(tn)}</span>'
        f'<div style="height:20px;background:#E2DCD0"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;background:{bar_cols[i % 5]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:22px;font-weight:900;color:{bar_cols[i % 5]}">{tc:,} 次</span></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    contrast_html = (
        f'<div style="margin-top:14px;padding:12px 16px;background:rgba(217,74,39,0.22);border-left:4px solid #E5B769;font-size:19px;font-weight:800;color:#F6F1E8">'
        f'重装核武：<span style="color:#E5B769">{_esc(data["heavy_agent"])}</span> 场均 {_esc(data["heavy_tok_per_sess"])} Token（主驾的 {data["heavy_ratio"]}× 密度）</div>'
        if data["has_heavy_contrast"]
        else f'<div style="margin-top:14px;padding:12px 16px;background:rgba(217,74,39,0.22);border-left:4px solid #E5B769;font-size:19px;font-weight:800;color:#F6F1E8">'
             f'最深一战：单次 {data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))} Token</div>'
    )
    top_tok_s = _fmt(agents[0]["tokens"], loc) if agents else "0"
    p2 = (
        f'<div class="card ed" id="ed-02" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 2, "阵营与兵器志")
        + f'<div class="ed-hero" style="height:286px;background-image:url(\'{hero2}\');background-position:right center;padding:22px 24px;display:flex;align-items:center;justify-content:space-between;gap:18px;border-left:10px solid #D94A27">'
        '<div class="ed-hero-scrim"></div><div class="ed-watermark" style="font-size:180px">02</div>'
        '<div style="flex:1;position:relative;z-index:2">'
        f'<div style="font-size:19px;font-weight:800;color:#E5B769;margin-bottom:6px">核心协作者 · {_esc(data["loyalty_tag"])}</div>'
        f'<div style="font-size:58px;font-weight:900;line-height:1.06">{_esc(data["top_agent"])}</div>'
        f'<div class="tnum" style="font-size:21px;font-weight:800;color:#F0A084;margin-top:8px">日常主驾 {data["top_agent_pct"]}% · {agents[0]["sessions"] if agents else 0:,} 次会话 · {_esc(top_tok_s)} Token</div>'
        + contrast_html
        + '</div>'
        f'<div style="width:288px;height:238px;flex-shrink:0;position:relative;z-index:2">{_svg_orbital_constellation_dark(agents, loc)}</div>'
        '</div>'
        '<div class="ed-panel" style="padding:18px 24px">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;border-bottom:2.5px solid #161614;padding-bottom:10px;margin-bottom:4px">'
        '<span style="font-size:25px;font-weight:900">全平台协作谱系（Top 6）</span><span style="font-size:18px;font-weight:700;color:#58534A">会话占比 / Token 总量</span></div>'
        + agent_rows
        + '</div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;height:368px">'
        '<div class="ed-panel" style="padding:18px 20px;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="font-size:23px;font-weight:900">常驻模型底座（前 4）</div>'
        f'<div style="display:flex;flex-direction:column;gap:12px">{mod_cards}</div></div>'
        '<div class="ed-panel" style="padding:18px 20px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:23px;font-weight:900">协作场景 DNA</span><span style="font-size:16.5px;font-weight:800;color:#224E9C">{_esc(data["lead_domain_str"])}</span></div>'
        f'<div style="display:flex;flex-direction:column;gap:16px">{topic_rows}</div>'
        f'<div style="padding-top:12px;border-top:1.5px dashed #C8C2B6;display:flex;justify-content:space-between;font-size:17px;font-weight:800;color:#58534A">'
        f'<span>最深单次对话</span><span class="tnum" style="color:#D94A27">{data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))}</span></div>'
        '</div></div>'
        # Full-width Tool Arsenal showcase (10x more readable on 9:16 phone!)
        '<div class="ed-panel strong" style="padding:20px 24px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #161614;padding-bottom:10px">'
        f'<span style="font-size:25px;font-weight:900">高频兵器志（Top 5）</span><span style="background:#DEEFE7;color:#226E4C;padding:5px 14px;font-size:17px;font-weight:900">命令行实干占 {data["shell_share_pct"]}%</span></div>'
        f'<div style="display:flex;flex-direction:column;justify-content:space-between;gap:18px;margin:10px 0">{tool_rows}</div>'
        '<div style="padding-top:12px;border-top:2px solid #161614;display:flex;justify-content:space-between;align-items:baseline">'
        f'<span style="font-size:19px;font-weight:900;color:#161614">全年累计自动执行 {_esc(_fmt(data["tool_calls"], loc))} 次（{data["tool_calls"]:,}）</span>'
        f'<span class="tnum" style="font-size:18.5px;font-weight:900;color:#D94A27">场均 {data["tools_per_session"]:.1f} 次 · {data["tool_per_msg"]}× 杠杆</span></div>'
        '</div>'
        '<div class="ed-footer"><span>本机孤本印制 · 零字节离境 · 瑞士印艺典藏卷</span><span style="color:#161614">下一页 → 03 昼夜节律与高光时刻</span></div>'
        '</div>'
    )

    # ---- Editorial P03 (9:16 — Full-Width Monthly + Wide Weekday|Clock + Wide Token Card!) ----
    tok_parts = [
        ("缓存命中", data["cached_tokens"], "#D94A27"),
        ("原始输入", data["input_tokens"], "#161614"),
        ("模型输出", data["output_tokens"], "#224E9C"),
        ("深度推理", data["reasoning_tokens"], "#226E4C"),
    ]
    tok_rows = "".join(
        f'<div style="display:grid;grid-template-columns:230px 1fr 140px;align-items:center;gap:16px">'
        f'<span style="font-size:21px;font-weight:800"><i style="display:inline-block;width:13px;height:13px;background:{c};margin-right:10px"></i>{l} ({_fmt_pct(v, data["tok_sum"])})</span>'
        f'<div style="height:18px;background:#E2DCD0"><div style="height:100%;width:{max(3, round(100 * v / data["tok_sum"], 1))}%;background:{c}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:23px;font-weight:900;color:{c}">{_esc(_fmt(v, loc))}</span></div>'
        for l, v, c in tok_parts
    )
    ed_heat_cols = ["#E2DCD0", "#F2BCA6", "#E88866", "#D94A27", "#922412"]
    ed_sidecar = [
        ("最长连击", f"{data['streak_n']} 天", f"占活跃日 {data['streak_share_pct']}%", "#D94A27"),
        ("全年出勤", f"{data['attendance_pct']}%", f"日均 {data['sessions_per_day']:.1f} 次", "#224E9C"),
        ("周末占比", f"{data['weekend_pct']}%", f"{data['peak_weekday_zh']}火力最强", "#226E4C"),
    ]
    peak_m = data["peak_month"] or 1
    mpeak = data["peak_month_cnt"]
    night_story = f"凌晨 {data['latest_night_time']} 仍在对坐（深夜占 {data['night_pct']}%）" if data["latest_night_time"] else "全年规律作息 · 零点前准时收工"
    p3 = (
        f'<div class="card ed" id="ed-03" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 3, "节律与高光纪事")
        + f'<div class="ed-hero" style="height:282px;background-image:url(\'{hero3}\');border-left:10px solid #224E9C;padding:22px 26px;display:grid;grid-template-columns:1.02fr 1.05fr;align-items:center;gap:22px">'
        '<div class="ed-hero-scrim" style="background:linear-gradient(90deg, rgba(18,18,16,0.92) 0%, rgba(18,18,16,0.68) 54%, rgba(18,18,16,0.34) 100%)"></div>'
        '<div class="ed-watermark" style="font-size:180px">03</div>'
        '<div style="position:relative;z-index:2">'
        f'<div style="font-size:19px;font-weight:800;color:#E5B769">{_esc(data["chrono_title"])} · 黄金 3 小时 {_esc(data["golden_window"])}</div>'
        f'<div class="tnum" style="font-size:108px;font-weight:900;line-height:1.02;margin:6px 0">{data["peak_hour"]:02d}:00</div>'
        f'<div style="font-size:19.5px;font-weight:800;color:#F0A084">专注峰值 · {data["peak_weekday_zh"]}最炽烈</div>'
        '</div>'
        '<div style="position:relative;z-index:2;background:rgba(16,16,14,0.88);border:1.5px solid rgba(229,183,105,0.52);padding:18px 20px;display:flex;flex-direction:column;gap:14px">'
        '<div style="font-size:17.5px;font-weight:900;color:#E5B769;letter-spacing:0.6px">年度记忆锚点 · 那一天与那个凌晨</div>'
        f'<div style="font-size:20px;font-weight:800;line-height:1.4"><span style="color:#F0A084">● 最炽烈一日：</span>{_esc(data["busiest_mmdd"])} 爆发 <b style="color:#E5B769">{data["max_daily"]} 次</b>（平日 {data["busiest_mult"]} 倍，约每 {data["busiest_interval_min"]} 分钟 1 次）</div>'
        f'<div style="border-top:1px dashed rgba(246,241,232,0.22);padding-top:11px;font-size:19.5px;font-weight:800"><span style="color:#7DD3FC">● 最晚灯光：</span>{_esc(night_story)}</div>'
        '</div></div>'
        '<div class="ed-panel" style="padding:18px 22px">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:8px">'
        f'<span style="font-size:24px;font-weight:900">年度每日协作热力图</span><span style="font-size:18.5px;font-weight:800;color:#D94A27">{data["first_mmdd"]} → {data["last_mmdd"]} · 活跃 {data["active_days"]} 天</span></div>'
        + _render_heatmap_with_sidecar(data, ed_heat_cols, "#58534A", ed_sidecar, radius=3, card_bg="#F2ECE1", card_border="1.2px solid #D4CCC0", sub_col="#58534A")
        + '</div>'
        # Full-width 12-Month Trend
        '<div class="ed-panel" style="padding:18px 22px;height:310px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:6px"><span style="font-size:24px;font-weight:900">12 个月活跃走势</span><span style="font-size:19px;font-weight:900;color:#D94A27">{peak_m}月冲刺 {mpeak}次（占全年 {data["peak_month_share_pct"]}%）</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_monthly_trend_wide(data["monthly"], "#D94A27", "#222220", "#224E9C", "#58534A", radius=3)}</div></div>'
        # Weekday + Large 24H Polar Clock
        '<div style="display:grid;grid-template-columns:1.1fr 0.9fr;gap:16px;height:356px">'
        '<div class="ed-panel" style="padding:18px 20px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:6px"><span style="font-size:24px;font-weight:900">星期偏好</span><span style="font-size:18.5px;font-weight:900;color:#224E9C">{data["peak_weekday_zh"]}最旺 · 周末 {data["weekend_pct"]}%</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_weekday_bars(data["weekdays"], "#224E9C", "#222220", "#58534A", radius=3)}</div></div>'
        '<div class="ed-panel" style="padding:16px 20px;display:flex;flex-direction:column;align-items:center">'
        '<div style="width:100%;font-size:24px;font-weight:900">24 小时玫瑰钟盘</div>'
        f'<div style="width:280px;height:280px;margin-top:4px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "editorial")}</div></div>'
        '</div>'
        # Full-width Token Breakdown & Cache Savings
        '<div class="ed-panel strong" style="padding:20px 24px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid #161614;padding-bottom:10px"><span style="font-size:25px;font-weight:900">Token 构成与缓存节流</span><span style="font-size:21px;font-weight:900;color:#D94A27">折合打 {data["cache_pay_fold"]} 折 · 省 ≈ {_esc(data["est_saved_str"])}</span></div>'
        f'<div style="display:flex;flex-direction:column;justify-content:space-between;gap:18px;margin:10px 0">{tok_rows}</div>'
        '<div style="font-size:15px;color:#6E685E;font-weight:700">* 按主流模型公开单价估算缓存节流，实际支出以个人订阅/套餐为准</div>'
        '</div>'
        '<div class="ed-footer"><span>本机孤本印制 · 零字节离境 · 瑞士印艺典藏卷</span><span style="color:#161614">下一页 → 04 年度封神与人物判词</span></div>'
        '</div>'
    )

    # ---- Editorial P04 (9:16 — Full-Width Radar+Bars + Full-Width 2x3 Badges + Grand Epilogue!) ----
    b_cols = ["#D94A27", "#224E9C", "#B68434", "#226E4C", "#D94A27", "#161614"]
    badge_cards = "".join(
        f'<div style="background:#FAF7F1;border:1.5px solid #C8C2B6;border-left:6px solid {b_cols[i]};padding:16px 18px;display:flex;flex-direction:column;justify-content:center;gap:7px">'
        f'<div style="display:flex;align-items:center;justify-content:space-between">'
        f'<div style="display:flex;align-items:center;gap:10px"><span style="display:inline-flex;padding:6px;background:#EFE9DC">{_svg_icon(k, 21, b_cols[i])}</span>'
        f'<span style="font-size:19px;font-weight:800;color:#58534A">{_esc(bt)}</span></div>'
        f'<span class="tnum" style="font-family:var(--font-mono);font-size:14px;font-weight:800;color:#9A9285">0{i + 1}</span></div>'
        f'<div class="tnum" style="font-size:28px;font-weight:900;color:{b_cols[i]};line-height:1.15;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bval)}</div>'
        f'<div style="font-size:16px;font-weight:700;color:#6E685E;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bsub)}</div></div>'
        for i, (k, bt, bval, bsub) in enumerate(data["theme_badges"]["Editorial"])
    )
    p4 = (
        f'<div class="card ed" id="ed-04" style="background-image:url(\'{bg_paper}\')">'
        + GRAIN_SVG + _ed_masthead(data, 4, "人物定格与判词")
        + f'<div class="ed-hero" style="height:290px;background-image:url(\'{hero4}\');padding:24px 28px;display:flex;justify-content:space-between;align-items:center">'
        '<div class="ed-hero-scrim"></div><div class="ed-watermark" style="font-size:186px">04</div>'
        '<div style="position:relative;z-index:2;max-width:675px">'
        f'<span style="background:#D94A27;color:#F6F1E8;padding:6px 16px;font-size:18px;font-weight:900">{data["year"]} 年度人物志 · 最终定格 · LV.{data["rpg_level"]}</span>'
        f'<div style="font-family:var(--font-serif);font-size:60px;font-weight:900;line-height:1.1;margin:14px 0 12px">{_esc(data["personality"])}</div>'
        f'<div style="font-size:22px;font-weight:800;color:#E5B769">{_esc(data["analogy_line"])}</div>'
        '</div>'
        '<div style="position:relative;z-index:2;width:228px;background:rgba(16,16,14,0.92);border:2.5px solid #E5B769;padding:16px;text-align:center">'
        '<div style="font-size:16px;font-weight:800;color:#E5B769">综合战力评级</div>'
        f'<div class="tnum" style="font-size:78px;font-weight:900;line-height:1.05;color:#D94A27;margin:6px 0">{_esc(data["rank_code"])}</div>'
        f'<div style="font-size:18px;font-weight:800;color:#F6F1E8">{_esc(data["rank_title"])}</div>'
        f'<div class="tnum" style="font-size:16.5px;font-weight:700;color:#C8C2B6;margin-top:4px">五维均分 {data["radar_avg"]}/100</div>'
        '</div></div>'
        # Full-Width RPG Radar + 5-Axis Bars
        '<div class="ed-panel" style="padding:18px 24px;height:426px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid #161614;padding-bottom:8px;margin-bottom:12px"><span style="font-size:25px;font-weight:900">五维能力雷达与明细评估</span><span class="tnum" style="font-size:20px;font-weight:900;color:#D94A27">综合均分 {data["radar_avg"]} / 100</span></div>'
        '<div style="display:grid;grid-template-columns:430px 1fr;gap:28px;align-items:center;flex:1;min-height:0">'
        f'<div style="height:336px">{_svg_radar(data["radar_axes"], "#D94A27", "#D94A27", "#B68434", "#9E9689", "#161614", "#224E9C")}</div>'
        f'{_render_radar_axis_bars(data["radar_axes"], ["#D94A27", "#224E9C", "#226E4C", "#B68434", "#161614"], "#E2DCD0", "#161614", radius=2)}'
        '</div></div>'
        # Full-Width 2x3 Big Achievements
        '<div class="ed-panel" style="padding:18px 22px;height:476px;display:flex;flex-direction:column">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:12px"><span style="font-size:25px;font-weight:900">年度六枚典藏徽章</span><span style="font-size:18.5px;font-weight:800;color:#226E4C">6/6 已镌刻</span></div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;flex:1">{badge_cards}</div></div>'
        # Grand Annual Epilogue Quote Card
        '<div class="ed-panel strong" style="padding:24px 28px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        '<div style="display:flex;justify-content:space-between;align-items:center;gap:24px;flex:1">'
        '<div style="flex:1">'
        '<div style="font-size:17px;font-weight:900;color:#D94A27;letter-spacing:1.4px;margin-bottom:14px">ANNUAL EPILOGUE · 年度人物判词</div>'
        f'<div style="font-family:var(--font-serif);font-size:29px;font-weight:900;line-height:1.58;color:#161614">{_esc(data["quotes"]["Editorial"])}</div>'
        '</div>'
        f'<div style="display:flex;flex-direction:column;align-items:center;gap:12px;flex-shrink:0"><div style="transform:rotate(-7deg)">{_svg_wax_seal(data["rank_code"], data["year"], 144)}</div>'
        f'<img src="{closing}" style="width:128px;height:128px;object-fit:contain;mix-blend-mode:multiply;filter:brightness(1.04) contrast(1.28)"/></div>'
        '</div>'
        '<div style="border-top:2px solid #161614;padding-top:14px;display:flex;justify-content:space-between;align-items:center">'
        '<span style="font-size:18px;font-weight:900;color:#226E4C">● 原始日志严格只读 · 0 字节云端上传 · 跳过密钥凭证</span>'
        f'<span class="tnum" style="font-family:var(--font-mono);font-size:16.5px;font-weight:800;color:#58534A">ARCHIVE-{data["year"]}-{data["sessions"]:05d}-{data["agent_count"]:02d}P</span>'
        '</div></div>'
        '<div class="ed-footer"><span>本机孤本印制 · 零字节离境 · 瑞士印艺典藏卷</span><span style="color:#161614">完 · 四联典藏全套</span></div>'
        '</div>'
    )
    return [p1, p2, p3, p4]


# ======================================================================
# THEME 2: RECEIPT (复古热敏分段票据 · 9:16 手机全屏版)
# ======================================================================
def _build_rc_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]
    desk = _asset_uri("gflow_rc_desk_bg.jpg")
    frieze = _asset_uri("scene_receipt_frieze.jpg")
    typewriter = _asset_uri("gflow_rc_typewriter_cut.jpg")
    toolkit = _asset_uri("gflow_rc_toolkit_stamp.jpg")
    clock_custom = _asset_uri("gflow_rc_clock_engraving.jpg")
    laurel = _asset_uri("gflow_rc_laurel_badge.jpg")

    def _wrap(page: int, label: str, body: str) -> str:
        return (
            f'<div class="card rc" id="rc-0{page}" style="background-image:url(\'{desk}\')">'
            + GRAIN_SVG
            + '<div class="rc-tape tl"></div><div class="rc-tape tr"></div>'
            + '<div class="rc-slip">'
            + f'<img class="rc-frieze" src="{frieze}"/>'
            + body
            + f'<div class="rc-footer"><span>24H 本地算力便利店 · 第 0{page}/04 联（{_esc(label)}）</span><span style="color:#191917">本地结账 · 0 字节上传</span></div>'
            + '</div></div>'
        )

    # ---- Receipt P01 (9:16) ----
    ledger = [
        ("01 进店总单数", f"{data['sessions']:,}<span class='unit'>单</span>", f"日均光顾 {data['sessions_per_day']:.1f} 单 · {data['agent_count']} 平台", "#191917"),
        ("02 柜台唠嗑条数", f"{data['messages']:,}<span class='unit'>条</span>", f"每单平均聊 {data['messages_per_session']:.1f} 轮", "#191917"),
        ("03 后厨跑腿次数", f"{data['tool_calls']:,}<span class='unit'>次</span>", f"替您省下 ≈ {data['saved_work_days']} 天手工搬砖" if data["saved_work_days"] > 0 else "纯思辨对谈无跑腿", "#224C86"),
        ("04 本年光顾天数", f"{data['active_days']:,}<span class='unit'>天</span>", f"出勤率 {data['attendance_pct']}% · 最高连签 {data['streak_n']} 天", "#206C4A"),
    ]
    led_html = "".join(
        f'<div style="padding:30px 20px;border-bottom:1.5px dashed #D0C9BC;border-right:{("1.5px dashed #D0C9BC" if i % 2 == 0 else "none")}">'
        f'<div style="font-size:21px;font-weight:800;color:#646058">{lbl}</div>'
        f'<div class="tnum" style="font-size:70px;font-weight:900;font-family:var(--font-mono);color:{col};line-height:1.08;margin:10px 0">{val}</div>'
        f'<div style="font-size:18.5px;font-weight:700;color:#7A746A">{_esc(sub)}</div></div>'
        for i, (lbl, val, sub, col) in enumerate(ledger)
    )
    rc_tags = "".join(
        f'<span style="border:1.5px solid {c};color:{c};background:{bg};padding:9px 17px;font-size:20px;font-weight:800;border-radius:4px">{_esc(t)}</span>'
        for t, (c, bg) in zip(data["tags"], [("#BA322A","#F7E8E6"),("#224C86","#E8EFF8"),("#206C4A","#E6F3EC"),("#191917","#F0ECE4"),("#BA322A","#F7E8E6"),("#224C86","#E8EFF8")])
    )
    p1 = _wrap(
        1, "开票总览",
        '<div style="display:flex;justify-content:space-between;align-items:center;padding:4px 4px">'
        f'<img class="print-cutout" src="{typewriter}" style="width:108px;height:108px;object-fit:contain"/>'
        '<div style="text-align:center">'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:15px;font-weight:800;color:#7A746A;letter-spacing:1.4px">STORE #{data["agent_count"]:02d}-LOCAL · TERM {data["year"]} · AUTH: OFFLINE</div>'
        '<div style="font-family:var(--font-serif);font-size:35px;font-weight:900;margin:6px 0">··· 本地算力便利店 · 年度总单 ···</div>'
        f'<div style="font-size:19px;font-weight:700;color:#646058">VIP 顾客 LV.{data["rpg_level"]} · 从 {data["first_mmdd"]} 光顾至 {data["last_mmdd"]}</div>'
        '</div>'
        f'<div style="width:102px;height:102px;border:3px solid #BA322A;border-radius:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#BA322A;transform:rotate(-12deg);box-shadow:inset 0 0 0 3px #FCFAF5, inset 0 0 0 4.5px rgba(186,50,42,0.5);filter:url(#ink-rough)">'
        f'<span style="font-size:13px;font-weight:800">战力评级</span><span style="font-size:30px;font-weight:900;font-family:var(--font-mono);line-height:1">{_esc(data["rank_code"])}</span><span style="font-size:12px;font-weight:800">本地核验</span></div>'
        '</div>'
        '<div style="background:#191917;color:#FCFAF5;padding:42px 28px 36px;text-align:center;position:relative;outline:1.5px dashed rgba(252,250,245,0.36);outline-offset:-10px">'
        '<div style="font-size:21px;font-weight:800;color:#C8C1B4;letter-spacing:1.5px">全年累计消费 Token 总量</div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:144px;font-weight:900;line-height:1.04;margin:10px 0 12px">{_esc(_fmt(data["tokens"], loc))}</div>'
        f'<div class="tnum" style="font-size:21px;font-weight:800;color:#F69E90">精确账面：{data["tokens"]:,} Token  |  会员缓存打 {data["cache_pay_fold"]} 折</div>'
        '</div>'
        f'<div style="background:#F2EDE4;border:1.5px solid #D0C9BC;padding:16px 20px;text-align:center;font-size:23px;font-weight:800">★ {_esc(data["analogy_line"])}</div>'
        + _svg_guilloche_band()
        + f'<div style="display:grid;grid-template-columns:1fr 1fr">{led_html}</div>'
        + '<div style="background:#F7F3EA;border:1.5px dashed #C0B8AA;padding:18px 22px;display:flex;flex-direction:column;gap:10px;font-size:20px;font-weight:800">'
        f'<div class="rc-dot-row"><span>🎟️ 会员缓存立减（打 {data["cache_pay_fold"]} 折）</span><span class="rc-dot-leader"></span><span style="color:#BA322A;font-family:var(--font-mono)">省 ≈ {_esc(data["est_saved_str"])}</span></div>'
        f'<div class="rc-dot-row"><span>⭐ 年度头号主食平台</span><span class="rc-dot-leader"></span><span style="color:#224C86">{_esc(data["top_agent"])} ({data["top_agent_pct"]}%)</span></div>'
        f'<div class="rc-dot-row"><span>⏰ 黄金爆单时间窗</span><span class="rc-dot-leader"></span><span style="color:#206C4A">{_esc(data["golden_window"])} · {data["peak_weekday_zh"]}</span></div>'
        '</div>'
        '<div class="rc-double"></div>'
        '<div style="flex:1;display:flex;flex-direction:column;justify-content:center;gap:16px">'
        f'<div style="font-size:24px;font-weight:900">顾客画像核发 · {_esc(data["personality"])} <span style="font-size:18px;color:#BA322A">（{_esc(data["loyalty_tag"])}）</span></div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:12px">{rc_tags}</div>'
        '</div>'
        + f'<img class="rc-frieze" src="{frieze}" style="height:28px"/>'
    )

    # ---- Receipt P02 (9:16 — Top 6 Agents + Models|DNA + Full-Width Kitchen Tools) ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    rc_ag_rows = "".join(
        '<div style="padding:11px 0;border-bottom:1px dashed #D8D1C4">'
        '<div class="rc-dot-row">'
        f'<span style="font-size:24px;font-weight:900">0{i + 1} {_esc(item["agent"])}</span>'
        '<span class="rc-dot-leader"></span>'
        f'<span class="tnum" style="font-size:20px;color:#646058">{item["sessions"]:,}单({int(round(100 * item["sessions"] / tot_s))}%)</span>'
        f'<span class="tnum" style="font-family:var(--font-mono);font-size:25px;font-weight:900;color:{"#BA322A" if i == 0 else "#191917"};min-width:110px;text-align:right">{_esc(_fmt(item["tokens"], loc))}</span>'
        '</div>'
        '<div style="display:flex;align-items:center;gap:14px;margin-top:6px">'
        f'<div style="flex:1;height:12px;background:#EAE4D8"><div style="height:100%;width:{max(5, round(100 * item["sessions"] / max_s, 1))}%;background:{"#BA322A" if i == 0 else "#191917"}"></div></div>'
        f'<span class="tnum" style="font-size:17px;font-weight:800;color:#224C86">{_esc(_fmt(item["tools"], loc))} 工具 · {_esc(_fmt(item["messages"], loc))} 消息</span>'
        '</div></div>'
        for i, item in enumerate(agents[:6])
    )
    mod_rows = "".join(
        f'<div class="rc-dot-row" style="font-size:19.5px;margin-bottom:13px"><span style="color:{"#BA322A" if i==0 else "#8C867C"};font-family:var(--font-mono)">[0{i+1}]</span>'
        f'<span style="font-family:var(--font-mono);font-weight:800">{_esc(m)}</span><span class="rc-dot-leader"></span></div>'
        for i, m in enumerate(data["top_models"][:4])
    )
    ctopics = data["clean_topics"]
    tot_tp = sum(c for _, c, _ in ctopics) or 1
    max_tp = max((c for _, c, _ in ctopics), default=1) or 1
    tp_rows = "".join(
        f'<div style="display:grid;grid-template-columns:92px 1fr 60px;align-items:center;gap:10px;margin-bottom:13px">'
        f'<span style="font-size:19.5px;font-weight:800;color:{"#7A746A" if is_o else "#191917"}">{_esc(tl)}</span>'
        f'<div style="height:14px;background:#EAE4D8"><div style="height:100%;width:{max(6, round(100 * tc / max_tp, 1))}%;background:{"#A49D91" if is_o else ("#224C86" if i==0 else "#191917")}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:18.5px;font-weight:800;color:{"#7A746A" if is_o else ("#224C86" if i==0 else "#5C5850")}">{_fmt_pct(tc, tot_tp)}</span></div>'
        for i, (tl, tc, is_o) in enumerate(ctopics)
    )
    tools = data["norm_tools"][:5]
    max_t = max((c for _, c in tools), default=1) or 1
    t_rows = "".join(
        f'<div style="margin-bottom:18px"><div class="rc-dot-row" style="font-size:22px">'
        f'<span style="font-family:var(--font-mono);font-weight:900">0{i + 1} {_esc(tn)}</span><span class="rc-dot-leader"></span>'
        f'<span class="tnum" style="font-family:var(--font-mono);color:{"#BA322A" if i==0 else "#224C86"}">{tc:,} 次</span></div>'
        f'<div style="height:15px;background:#EAE4D8;margin-top:6px"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;background:{"#BA322A" if i==0 else "#224C86"}"></div></div></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    rc_contrast = (
        f'常点主食：<b>{_esc(data["top_agent"])}</b>({data["top_agent_pct"]}%) ｜ 贵价硬菜：<b style="color:#BA322A">{_esc(data["heavy_agent"])}</b>（单单吃掉 {_esc(data["heavy_tok_per_sess"])} Token，{data["heavy_ratio"]}×！）'
        if data["has_heavy_contrast"]
        else f'头号主食：<b>{_esc(data["top_agent"])}</b>({data["top_agent_pct"]}%) ｜ 霸王餐记录：单次 {data["max_messages_session"]:,} 轮'
    )
    p2 = _wrap(
        2, "平台消费小票",
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        '<div><div style="font-size:18px;font-weight:800;color:#BA322A">点单明细 · 第 02/04 联</div>'
        '<div style="font-size:36px;font-weight:900;margin:4px 0">谁最常为您买单 · 算力小票</div>'
        f'<div style="font-size:18px;font-weight:700;color:#5C5850">{rc_contrast}</div></div>'
        f'<img class="print-cutout" src="{toolkit}" style="width:98px;height:98px;object-fit:contain"/></div>'
        '<div class="rc-double"></div>'
        f'<div>{rc_ag_rows}</div>'
        + _svg_guilloche_band("#224C86", "#BA322A")
        + '<div style="display:grid;grid-template-columns:1fr 1fr;gap:24px;height:352px">'
        '<div style="border-right:1.5px dashed #C8C1B4;padding-right:20px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div><div style="font-size:23px;font-weight:900;margin-bottom:14px">常用锅底（模型 Top 4）</div>{mod_rows}</div>'
        '<div style="background:#F4EFE5;border:1.2px dashed #B4ACA0;padding:12px 14px;display:flex;flex-direction:column;gap:6px">'
        '<div style="font-size:15.5px;font-weight:900;color:#BA322A">★ 霸王餐最深会话凭证</div>'
        f'<div class="rc-dot-row" style="font-size:16.5px"><span>最深单次</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">{data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))}</span></div>'
        '</div></div>'
        f'<div style="display:flex;flex-direction:column;justify-content:space-between">'
        f'<div><div style="font-size:23px;font-weight:900;margin-bottom:14px">任务场景 DNA</div>{tp_rows}</div>'
        f'<div style="font-size:16.5px;font-weight:800;color:#224C86;padding-top:10px;border-top:1px dashed #C8C1B4">核心主战场：{_esc(data["lead_domain_str"])}</div>'
        '</div></div>'
        '<div class="rc-dashed"></div>'
        '<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:24px;font-weight:900">后厨最忙工具（Top 5）</span><span style="font-size:18px;font-weight:900;color:#224C86">命令行占 {data["shell_share_pct"]}%</span></div>'
        f'<div style="margin:6px 0">{t_rows}</div>'
        '<div style="border-top:2px solid #191917;padding-top:12px;display:flex;flex-direction:column;gap:6px">'
        f'<div class="rc-dot-row" style="font-size:21px"><span>后厨跑腿小计</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono);color:#BA322A">{data["tool_calls"]:,} 次</span></div>'
        f'<div style="font-size:17px;font-weight:700;color:#646058">每单平均触发 {data["tools_per_session"]:.1f} 次工具 · 自动化杠杆 {data["tool_per_msg"]}×</div>'
        '</div></div>'
    )

    # ---- Receipt P03 (9:16) ----
    rc_heat = ["#EAE4D8", "#C2BBB0", "#7A7670", "#302E2C", "#BA322A"]
    rc_sidecar = [
        ("全勤连签", f"{data['streak_n']} 天", f"出勤率 {data['attendance_pct']}%", "#BA322A"),
        ("单日爆单", f"{data['max_daily']} 单", f"{data['busiest_mmdd']} ({data['busiest_mult']}×)", "#224C86"),
        ("周末光顾", f"{data['weekend_pct']}%", f"{data['peak_weekday_zh']}最忙", "#206C4A"),
    ]
    peak_m = data["peak_month"] or 1
    mpeak = data["peak_month_cnt"]
    rc_clock_html = (
        f'<img class="print-cutout" src="{clock_custom}" style="width:100px;height:100px;object-fit:contain"/>'
        if clock_custom
        else _svg_copperplate_chronometer()
    )
    night_warn = f"最晚宵夜单在凌晨 {data['latest_night_time']}，收银员劝您早点睡" if data["latest_night_time"] else "全年零点前准时打烊，堪称作息楷模"
    p3 = _wrap(
        3, "爆单与省钱账单",
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        '<div style="flex:1;padding-right:14px"><div style="font-size:18px;font-weight:800;color:#224C86">爆单预警 · 第 03/04 联（' + _esc(data["chrono_title"]) + '）</div>'
        f'<div style="font-size:36px;font-weight:900;margin:3px 0">高峰 {data["peak_hour"]:02d}:00 · 黄金窗 {_esc(data["golden_window"])}</div>'
        f'<div style="font-size:18px;font-weight:800;color:#BA322A;margin-top:4px">⚠️ {_esc(data["busiest_mmdd"])} 连下 {data["max_daily"]} 单（平日 {data["busiest_mult"]} 倍） · {_esc(night_warn)}</div></div>'
        f'{rc_clock_html}</div>'
        '<div class="rc-double"></div>'
        '<div><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:6px">'
        f'<span style="font-size:23px;font-weight:900">每日热敏打卡矩阵</span><span style="font-size:18px;font-weight:900;color:#BA322A">活跃 {data["active_days"]} 天 · 日均 {data["sessions_per_day"]:.1f} 单</span></div>'
        + _render_heatmap_with_sidecar(data, rc_heat, "#5C5850", rc_sidecar, radius=2, card_bg="#F4EFE5", card_border="1.2px dashed #C0B8AA", sub_col="#646058")
        + '</div>'
        '<div class="rc-dashed"></div>'
        '<div style="height:290px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px"><span style="font-size:23px;font-weight:900">12 个月下单走势</span><span style="font-size:18.5px;font-weight:900;color:#BA322A">{peak_m}月爆单 {mpeak}单（占全年 {data["peak_month_share_pct"]}%）</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_monthly_trend_wide(data["monthly"], "#BA322A", "#191917", "#224C86", "#5C5850", radius=2)}</div></div>'
        '<div class="rc-dashed"></div>'
        '<div style="display:grid;grid-template-columns:1.1fr 0.9fr;gap:20px;height:336px">'
        '<div style="display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px"><span style="font-size:23px;font-weight:900">星期偏好</span><span style="font-size:18px;font-weight:900;color:#224C86">{data["peak_weekday_zh"]}</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_weekday_bars(data["weekdays"], "#224C86", "#191917", "#5C5850", radius=2)}</div></div>'
        '<div style="border-left:1.5px dashed #C8C1B4;padding-left:18px;display:flex;flex-direction:column;align-items:center">'
        '<div style="width:100%;font-size:23px;font-weight:900">24H 铜版星盘</div>'
        f'<div style="width:274px;height:274px;margin-top:4px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "receipt")}</div></div>'
        '</div>'
        '<div class="rc-double"></div>'
        '<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;position:relative">'
        '<div style="font-size:24px;font-weight:900">Token 明细与会员缓存立减</div>'
        '<div style="display:flex;flex-direction:column;gap:13px;margin:8px 0">'
        f'<div class="rc-dot-row" style="font-size:21px"><span>缓存命中 ({_fmt_pct(data["cached_tokens"], data["tok_sum"])})</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">{_esc(_fmt(data["cached_tokens"], loc))}</span></div>'
        f'<div class="rc-dot-row" style="font-size:21px"><span>原始输入 ({_fmt_pct(data["input_tokens"], data["tok_sum"])})</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">{_esc(_fmt(data["input_tokens"], loc))}</span></div>'
        f'<div class="rc-dot-row" style="font-size:21px"><span>模型输出 ({_fmt_pct(data["output_tokens"], data["tok_sum"])})</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">{_esc(_fmt(data["output_tokens"], loc))}</span></div>'
        f'<div class="rc-dot-row" style="font-size:21px"><span>深度推理 ({_fmt_pct(data["reasoning_tokens"], data["tok_sum"])})</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">{_esc(_fmt(data["reasoning_tokens"], loc))}</span></div>'
        f'<div class="rc-dot-row" style="font-size:22px;color:#BA322A"><span>会员缓存立减（折合打 {data["cache_pay_fold"]} 折）</span><span class="rc-dot-leader"></span><span class="tnum" style="font-family:var(--font-mono)">-{_esc(data["est_saved_str"])}</span></div>'
        '</div>'
        '<div style="border-top:2.5px solid #191917;padding-top:12px;display:flex;justify-content:space-between;align-items:baseline">'
        f'<span style="font-size:25px;font-weight:900">年度总计 Token</span><span class="tnum" style="font-family:var(--font-mono);font-size:48px;font-weight:900">{_esc(_fmt(data["tokens"], loc))}</span></div>'
        f'<div class="rc-stamp blue" style="right:4px;top:-4px;transform:rotate(5deg);padding:6px 14px"><div style="font-size:17px;font-weight:900">省算力 {data["cache_pay_fold"]} 折</div></div>'
        '</div>'
    )

    # ---- Receipt P04 (9:16 — Full-Width Radar + 2x3 Badges + Witty Quote + Boarding Pass + Barcode) ----
    rc_badges = "".join(
        f'<div style="background:#F8F4EB;border:1.2px dashed #C8C1B4;padding:13px 15px;display:flex;align-items:center;gap:12px">'
        f'<span style="display:inline-flex;padding:8px;background:#EFE9DC;flex-shrink:0">{_svg_icon(k, 21, "#BA322A" if i in (0,2) else ("#224C86" if i in (1,4) else "#206C4A"))}</span>'
        f'<div style="min-width:0"><div style="font-size:17.5px;font-weight:800;color:#646058">{_esc(bt)}</div>'
        f'<div class="tnum" style="font-size:24px;font-weight:900;color:{"#BA322A" if i in (0,2) else ("#224C86" if i in (1,4) else "#206C4A")};white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bval)}</div>'
        f'<div style="font-size:14.5px;font-weight:700;color:#7A746A;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bsub)}</div></div></div>'
        for i, (k, bt, bval, bsub) in enumerate(data["theme_badges"]["Receipt"])
    )
    p4 = _wrap(
        4, "会员封单",
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        '<div style="display:flex;align-items:center;gap:16px">'
        f'<img class="print-cutout" src="{laurel}" style="width:104px;height:104px;object-fit:contain"/>'
        f'<div><div style="font-size:18px;font-weight:800;color:#646058">{data["year"]} 年度会员封单 · 盖章认证 · LV.{data["rpg_level"]}</div>'
        f'<div style="font-family:var(--font-serif);font-size:44px;font-weight:900;line-height:1.1;margin:4px 0">{_esc(data["personality"])}</div>'
        f'<div style="font-size:18px;font-weight:700;color:#646058">{data["sessions"]:,} 单 · {data["active_days"]} 天光顾 · 薅回缓存 ≈ {_esc(data["est_saved_str"])}</div></div></div>'
        '<div style="background:#191917;color:#FCFAF5;padding:12px 24px;text-align:center">'
        '<div style="font-size:14px;color:#C8C1B4;font-weight:700">会员评级</div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:52px;font-weight:900;color:#F69E90;line-height:1.02">{_esc(data["rank_code"])}</div>'
        f'<div class="tnum" style="font-size:15px;font-weight:800">均分 {data["radar_avg"]}</div></div>'
        '</div>'
        '<div class="rc-double"></div>'
        '<div style="height:404px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><span style="font-size:24px;font-weight:900">五维消费战力评估</span><span class="tnum" style="font-family:var(--font-mono);font-size:16px;font-weight:800;color:#BA322A">5-AXIS LOCAL AUDIT · {data["radar_avg"]}/100</span></div>'
        '<div style="display:grid;grid-template-columns:420px 1fr;gap:24px;align-items:center;flex:1;min-height:0">'
        f'<div style="height:344px">{_svg_radar(data["radar_axes"], "#BA322A", "#BA322A", "#224C86", "#A6A096", "#191917", "#224C86")}</div>'
        f'{_render_radar_axis_bars(data["radar_axes"], ["#BA322A", "#224C86", "#206C4A", "#191917", "#BA322A"], "#EAE4D8", "#191917", radius=2)}'
        '</div></div>'
        '<div class="rc-dashed"></div>'
        '<div style="height:434px;display:flex;flex-direction:column">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px"><span style="font-size:24px;font-weight:900">六枚会员核验徽章</span><span style="font-size:17.5px;font-weight:800;color:#206C4A">6/6 盖章通过</span></div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;flex:1">{rc_badges}</div></div>'
        # Witty Epilogue + Stamp/Postmark
        '<div style="background:#F6F1E6;border:1.5px dashed #B4ACA0;padding:22px 24px;flex:1;display:flex;justify-content:space-between;align-items:center;gap:18px">'
        f'<div style="flex:1;font-size:23px;font-weight:800;line-height:1.55;color:#191917">{_esc(data["quotes"]["Receipt"])}</div>'
        '<div style="display:flex;flex-direction:column;align-items:center;gap:8px;flex-shrink:0">'
        '<div class="rc-stamp" style="position:static;transform:rotate(4deg);padding:6px 14px"><div style="font-size:18px;font-weight:900">纯本地结账</div><div style="font-size:13px;font-weight:800">0 字节上传</div></div>'
        f'<div>{_svg_postmark(data["year"], data["agent_count"])}</div></div>'
        '</div>'
        # Boarding-Pass Ticket Stub
        '<div style="border:2px solid #191917;background:#FCFAF5;padding:15px 22px;position:relative;display:flex;align-items:center;gap:18px">'
        '<div style="position:absolute;left:-11px;top:50%;transform:translateY(-50%);width:20px;height:20px;border-radius:50%;background:#FCFAF5;border-right:2px solid #191917"></div>'
        '<div style="position:absolute;right:-11px;top:50%;transform:translateY(-50%);width:20px;height:20px;border-radius:50%;background:#FCFAF5;border-left:2px solid #191917"></div>'
        f'<div>{_svg_datamatrix(data["tokens"] + data["sessions"], 90)}</div>'
        '<div style="flex:1">'
        '<div style="font-size:20px;font-weight:900;color:#BA322A">年度纪念副券 · 凭此联明年继续白嫖缓存</div>'
        f'<div class="tnum" style="font-family:var(--font-mono);font-size:18px;font-weight:800;margin:4px 0">NO.{data["year"]}-{data["sessions"]:05d}-{data["agent_count"]:02d}P · GATE {data["peak_hour"]:02d}:00</div>'
        '<div style="font-size:15.5px;font-weight:700;color:#646058">仅本机只读统计 · 谢谢惠顾 · 永久留档</div></div>'
        f'<div style="background:#191917;color:#FCFAF5;padding:14px 20px;font-family:var(--font-mono);font-size:30px;font-weight:900">{_esc(data["rank_code"])}</div>'
        '</div>'
        f'<div style="margin-top:2px">{_svg_barcode(data["tokens"] + data["sessions"], 880, 48)}</div>'
    )
    return [p1, p2, p3, p4]


# ======================================================================
# THEME 3: BENTO LIGHT (极简瓷光工作台 · 9:16 手机全屏版)
# ======================================================================
def _build_bt_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]
    bg_studio = _asset_uri("gflow_bt_studio_bg.jpg")
    aurora1 = _asset_uri("scene_bento_aurora_mesh.jpg")
    aurora2 = _asset_uri_first("gflow_bt_p2_aurora_hero.jpg", "scene_bento_aurora_mesh.jpg")
    vault_img = _asset_uri_first("gflow_bt_vault_crystal.jpg", "gflow_bt_prism_cache.jpg", "gflow_bt_tools_sculpture.jpg")

    def _hdr(page: int, lbl: str) -> str:
        dots = "".join(f'<span class="bt-dot {"on" if i + 1 == page else ""}"></span>' for i in range(4))
        return (
            '<div class="bt-header">'
            f'<div style="display:flex;align-items:baseline;gap:14px"><span style="font-size:28px;font-weight:900">智能体年鉴</span>'
            f'<span style="font-size:19.5px;font-weight:700;color:#526278">{data["year"]} Keynote · {_esc(lbl)}</span></div>'
            f'<div class="bt-pill-nav">{dots}<span class="tnum" style="font-family:var(--font-mono);font-size:17.5px;font-weight:800;margin-left:4px">0{page}/04</span></div>'
            '</div>'
        )

    # ---- Bento P01 (9:16) ----
    tiles = [
        ("深度会话", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次心流", "#2563EB", "#EFF6FF", "crown", None),
        ("思想往返", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 轮对话", "#059669", "#ECFDF5", "layers", None),
        ("自动执行", f"{data['tool_calls']:,}", f"杠杆 {data['tool_per_msg']}× · 省约 {data['saved_work_hours']} 小时" if data["tool_calls"] > 0 else "纯思辨对话流", "#EA580C", "#FFF7ED", "terminal", None),
        ("活跃天数", f"{data['active_days']:,}<span class='unit'>天</span>", f"出勤率 {data['attendance_pct']}% · 连击 {data['streak_n']} 天", "#4F46E5", "#EEF2FF", "flame", data["attendance_pct"]),
    ]
    bt_kpis = []
    for cn, val, desc, c, pbg, ico, real_pct in tiles:
        if real_pct is not None:
            bar_html = (
                f'<div style="display:flex;align-items:center;gap:10px">'
                f'<div style="flex:1;height:10px;border-radius:99px;background:#E8EEF6;overflow:hidden"><div style="height:100%;width:{max(8, real_pct)}%;border-radius:99px;background:linear-gradient(90deg,{c},{c}AA)"></div></div>'
                f'<span class="tnum" style="font-size:17px;font-weight:800;color:{c}">{real_pct}%</span></div>'
            )
        else:
            bar_html = f'<div style="height:5px;border-radius:99px;background:linear-gradient(90deg,{c},{c}22);opacity:0.85"></div>'
        bt_kpis.append(
            '<div class="bt-glass" style="padding:26px 26px;display:flex;flex-direction:column;justify-content:space-between;height:262px">'
            '<div style="display:flex;justify-content:space-between;align-items:center">'
            f'<span style="background:{pbg};color:{c};padding:6px 16px;border-radius:99px;font-size:20px;font-weight:800">{cn}</span>'
            f'<span style="display:inline-flex;padding:10px;border-radius:16px;background:{pbg};box-shadow:0 4px 10px {c}22">{_svg_icon(ico, 25, c)}</span></div>'
            f'<div class="tnum" style="font-size:84px;font-weight:900;line-height:1.04">{val}</div>'
            f'<div style="font-size:19.5px;font-weight:700;color:#526278">{_esc(desc)}</div>'
            + bar_html
            + '</div>'
        )
    bt_tag_pal = [("#EFF6FF", "#2563EB"), ("#ECFDF5", "#059669"), ("#EEF2FF", "#4F46E5"), ("#FFF7ED", "#EA580C"), ("#E0F2FE", "#0284C7"), ("#F1F5F9", "#0F172A")]
    bt_tags = "".join(
        f'<span style="background:{bg};color:{fg};padding:10px 18px;border-radius:99px;font-size:20px;font-weight:800;border:1px solid {fg}22">{_esc(t)}</span>'
        for t, (bg, fg) in zip(data["tags"], bt_tag_pal)
    )
    s_rat = data["streak_n"] / max(1, data["active_days"])
    b_rat = min(1.0, data["agent_count"] / 7.0)
    p1 = (
        f'<div class="card bt" id="bt-01" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(1, "年度概览")
        + f'<div class="bt-hero" style="height:560px;padding:30px 32px;display:flex;flex-direction:column;justify-content:space-between;background-image:linear-gradient(95deg, rgba(8,14,32,0.90) 0%, rgba(10,16,36,0.68) 54%, rgba(10,16,36,0.12) 100%), url(\'{aurora1}\')">'
        '<div style="display:flex;justify-content:space-between;align-items:center">'
        '<div style="display:flex;gap:12px;align-items:center">'
        f'<span style="background:rgba(255,255,255,0.14);border:1px solid rgba(255,255,255,0.28);backdrop-filter:blur(10px);padding:8px 18px;border-radius:99px;font-size:18px;font-weight:800">{data["agent_count"]} 端算力协同</span>'
        f'<span style="background:rgba(99,102,241,0.34);border:1px solid rgba(165,180,252,0.5);color:#E0E7FF;padding:8px 18px;border-radius:99px;font-size:18px;font-weight:800">LV.{data["rpg_level"]} · {data["rank_code"]}</span>'
        '</div>'
        '<span style="display:inline-flex;align-items:center;gap:8px;background:rgba(16,185,129,0.22);border:1px solid rgba(52,211,153,0.52);color:#A7F3D0;padding:8px 18px;border-radius:99px;font-size:17.5px;font-weight:800">'
        '<i style="width:10px;height:10px;border-radius:50%;background:#34D399;box-shadow:0 0 8px #34D399"></i>本地离线 · 0B 上传</span>'
        '</div>'
        f'<div><div style="font-size:25px;font-weight:700;color:#CBD5E1">{data["year"]}，你的个人算力引擎全速运转</div>'
        f'<div class="tnum" style="font-size:162px;font-weight:900;line-height:1.02;letter-spacing:-3px;margin:12px 0 14px;text-shadow:0 6px 28px rgba(56,189,248,0.28)">{_esc(_fmt(data["tokens"], loc))}</div>'
        f'<div class="tnum" style="font-size:22px;font-weight:800;color:#7DD3FC">精确 {data["tokens"]:,} Token · 陪伴周期 {data["first_mmdd"]} → {data["last_mmdd"]}（跨度 {data["span_days"]} 天）</div></div>'
        '<div style="background:rgba(15,23,42,0.64);border:1px solid rgba(255,255,255,0.22);backdrop-filter:blur(14px);border-radius:20px;padding:18px 24px;display:flex;justify-content:space-between;align-items:center">'
        f'<span style="font-size:22.5px;font-weight:800">{_esc(data["analogy_line"])}</span>'
        f'<span style="font-size:19.5px;font-weight:800;color:#6EE7B7">自动化杠杆 {data["tool_per_msg"]}×</span>'
        '</div></div>'
        + f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">{"".join(bt_kpis)}</div>'
        # Mid Efficiency Highlight Strip
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">'
        '<div class="bt-glass" style="padding:20px 24px;display:flex;justify-content:space-between;align-items:center">'
        '<div><div style="font-size:18px;font-weight:800;color:#64748B">缓存估算节省</div>'
        f'<div style="font-size:16px;font-weight:700;color:#059669;margin-top:3px">命中 {data["cache_pct"]}% · 折合打 {data["cache_pay_fold"]} 折</div></div>'
        f'<div class="tnum" style="font-size:36px;font-weight:900;color:#059669">≈ {_esc(data["est_saved_str"])}</div></div>'
        '<div class="bt-glass" style="padding:20px 24px;display:flex;justify-content:space-between;align-items:center">'
        f'<div><div style="font-size:18px;font-weight:800;color:#64748B">心流峰值 · {_esc(data["chrono_title"])}</div>'
        f'<div style="font-size:16px;font-weight:700;color:#2563EB;margin-top:3px">黄金窗 {_esc(data["golden_window"])}</div></div>'
        f'<div class="tnum" style="font-size:36px;font-weight:900;color:#2563EB">{data["peak_hour"]:02d}:00</div></div>'
        '</div>'
        + '<div class="bt-glass" style="padding:26px 28px;flex:1;display:flex;justify-content:space-between;align-items:center;gap:22px">'
        '<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;height:100%">'
        f'<div style="font-size:26px;font-weight:900">年度效率标签 · <span style="color:#2563EB">{_esc(data["personality"])}</span></div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:12px">{bt_tags}</div>'
        f'<div style="font-size:16.5px;font-weight:700;color:#64748B">主力搭档 {_esc(data["top_agent"])} ({data["top_agent_pct"]}%) · 替你省下 ≈ {data["saved_work_days"]} 个工作日</div></div>'
        f'<div style="width:196px;height:196px;flex-shrink:0">{_svg_activity_rings(data["cache_pct"], s_rat, b_rat)}</div>'
        '</div>'
        '<div class="bt-footer"><span>Local-First · 0 字节云端足迹 · 瓷光工作台</span><span style="color:#2563EB">右滑查看 02 协作矩阵 →</span></div>'
        '</div>'
    )

    # ---- Bento P02 (9:16 — Dark Hero + Glass Bubbles & Top 6 + Models|DNA + Full-Width Tools) ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    bcols = ["#2563EB", "#4F46E5", "#059669", "#EA580C", "#0284C7", "#DB2777"]
    bt_ag_rows = "".join(
        f'<div style="margin-bottom:13px"><div style="display:flex;justify-content:space-between;align-items:baseline">'
        f'<span style="font-size:21px;font-weight:900"><i style="display:inline-block;width:12px;height:12px;border-radius:4px;background:{bcols[i % 6]};margin-right:9px"></i>{_esc(a["agent"])}</span>'
        f'<span class="tnum" style="font-size:20px;font-weight:900;color:{bcols[i % 6]}">{int(round(100 * a["sessions"] / tot_s))}% · {_esc(_fmt(a["tokens"], loc))}</span></div>'
        f'<div style="display:flex;align-items:center;gap:10px;margin-top:5px"><div style="flex:1;height:11px;border-radius:99px;background:#EEF2F8"><div style="height:100%;width:{max(6, round(100 * a["sessions"] / max_s, 1))}%;border-radius:99px;background:linear-gradient(90deg,{bcols[i % 6]},{bcols[i % 6]}BB)"></div></div>'
        f'<span class="tnum" style="font-size:16px;font-weight:700;color:#64748B;min-width:86px;text-align:right">{a["sessions"]:,}次</span></div></div>'
        for i, a in enumerate(agents[:6])
    )
    mod_pills = "".join(
        f'<div style="background:{bg};color:{fg};padding:13px 16px;border-radius:16px;display:flex;justify-content:space-between;align-items:center;border:1px solid {fg}20">'
        f'<span style="font-family:var(--font-mono);font-size:19px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(m)}</span>'
        f'<span class="tnum" style="font-family:var(--font-mono);font-size:15.5px;font-weight:900;opacity:0.8">#0{i + 1}</span></div>'
        for i, (m, (bg, fg)) in enumerate(zip(data["top_models"][:4], [("#EFF6FF","#2563EB"),("#EEF2FF","#4F46E5"),("#ECFDF5","#059669"),("#FFF7ED","#EA580C")]))
    )
    ctopics = data["clean_topics"]
    tot_tp = sum(c for _, c, _ in ctopics) or 1
    max_tp = max((c for _, c, _ in ctopics), default=1) or 1
    bt_tp_rows = "".join(
        f'<div style="display:grid;grid-template-columns:92px 1fr 60px;align-items:center;gap:12px">'
        f'<span style="font-size:20px;font-weight:800;color:{"#64748B" if is_o else "#0F172A"}">{_esc(tl)}</span>'
        f'<div style="height:15px;border-radius:99px;background:#EEF2F8"><div style="height:100%;width:{max(6, round(100 * tc / max_tp, 1))}%;border-radius:99px;background:{"#94A3B8" if is_o else bcols[i % 4]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:19px;font-weight:900;color:{"#64748B" if is_o else bcols[i % 4]}">{_fmt_pct(tc, tot_tp)}</span></div>'
        for i, (tl, tc, is_o) in enumerate(ctopics)
    )
    tools = data["norm_tools"][:5]
    max_t = max((c for _, c in tools), default=1) or 1
    bt_tool_rows = "".join(
        f'<div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:18px;padding:15px 20px;display:grid;grid-template-columns:220px 1fr 140px;align-items:center;gap:16px">'
        f'<span style="font-family:var(--font-mono);font-size:22px;font-weight:900"><span style="color:{bcols[i % 5]};margin-right:8px">0{i + 1}</span>{_esc(tn)}</span>'
        f'<div style="height:15px;border-radius:99px;background:#E2E8F0"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;border-radius:99px;background:linear-gradient(90deg,{bcols[i % 5]},{bcols[i % 5]}AA)"></div></div>'
        f'<span class="tnum" style="text-align:right;font-family:var(--font-mono);font-size:21px;font-weight:900;color:{bcols[i % 5]}">{tc:,} 次</span></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    bt_heavy_pill = (
        f'<span style="background:rgba(16,185,129,0.24);border:1px solid rgba(52,211,153,0.48);color:#A7F3D0;padding:7px 16px;border-radius:99px;font-size:17.5px;font-weight:800">重装核武 {_esc(data["heavy_agent"])} · {data["heavy_ratio"]}× 密度</span>'
        if data["has_heavy_contrast"]
        else f'<span style="background:rgba(16,185,129,0.24);border:1px solid rgba(52,211,153,0.48);color:#A7F3D0;padding:7px 16px;border-radius:99px;font-size:17.5px;font-weight:800">最深单次 {data["max_messages_session"]:,} 轮</span>'
    )
    p2 = (
        f'<div class="card bt" id="bt-02" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(2, "多智能体协作矩阵")
        + f'<div class="bt-hero" style="height:256px;padding:26px 30px;display:flex;flex-direction:column;justify-content:space-between;background-image:linear-gradient(95deg, rgba(8,14,32,0.92) 0%, rgba(12,20,44,0.74) 58%, rgba(12,20,44,0.18) 100%), url(\'{aurora2}\');background-position:right center">'
        '<div style="display:flex;gap:12px;align-items:center">'
        f'<span style="background:rgba(37,99,235,0.36);border:1px solid rgba(96,165,250,0.5);color:#DBEAFE;padding:7px 16px;border-radius:99px;font-size:17.5px;font-weight:800">主力引擎 · {_esc(data["loyalty_tag"])}</span>'
        + bt_heavy_pill
        + '</div>'
        '<div>'
        f'<div style="font-size:60px;font-weight:900;line-height:1.05">{_esc(data["top_agent"])}</div>'
        f'<div class="tnum" style="font-size:21px;font-weight:800;color:#7DD3FC;margin-top:8px">驱动 {data["top_agent_pct"]}% 日常流 · {agents[0]["sessions"] if agents else 0:,} 次会话 · {_esc(_fmt(agents[0]["tokens"], loc) if agents else "0")} Token</div>'
        '</div></div>'
        '<div class="bt-glass" style="padding:20px 24px;height:460px;display:grid;grid-template-columns:366px 1fr;gap:22px;align-items:center">'
        f'<div style="display:flex;flex-direction:column;align-items:center"><div style="width:360px;height:332px">{_svg_bubble_cluster_glass(agents, loc)}</div>'
        f'<div style="font-size:17px;font-weight:800;color:#64748B;margin-top:4px">引力占比 · 共 {data["sessions"]:,} 次本地会话</div></div>'
        f'<div>{bt_ag_rows}</div></div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;height:382px">'
        f'<div class="bt-glass" style="padding:18px 22px;display:flex;flex-direction:column;justify-content:space-between"><div style="font-size:23px;font-weight:900">核心模型引擎（Top 4）</div><div style="display:flex;flex-direction:column;gap:11px">{mod_pills}</div></div>'
        '<div class="bt-glass" style="padding:18px 22px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:center"><span style="font-size:23px;font-weight:900">协作场景 DNA</span><span style="background:#EFF6FF;color:#2563EB;padding:4px 12px;border-radius:99px;font-size:15.5px;font-weight:800">{_esc(data["lead_domain_str"])}</span></div>'
        f'<div style="display:flex;flex-direction:column;gap:16px">{bt_tp_rows}</div>'
        f'<div style="padding-top:11px;border-top:1px solid #E2E8F0;display:flex;justify-content:space-between;font-size:16.5px;font-weight:800;color:#64748B">'
        f'<span>最深单次心流</span><span class="tnum" style="color:#2563EB">{data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))}</span></div>'
        '</div></div>'
        '<div class="bt-glass" style="padding:20px 24px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:center"><span style="font-size:24px;font-weight:900">高频执行原语（Top 5）</span><span style="background:#ECFDF5;color:#059669;padding:5px 15px;border-radius:99px;font-size:17px;font-weight:800">命令行实干占 {data["shell_share_pct"]}%</span></div>'
        f'<div style="display:flex;flex-direction:column;gap:13px;margin:8px 0">{bt_tool_rows}</div>'
        f'<div style="padding-top:10px;border-top:1px solid #E2E8F0;display:flex;justify-content:space-between;font-size:18px;font-weight:800;color:#64748B">'
        f'<span>累计执行 {_esc(_fmt(data["tool_calls"], loc))} 次</span><span style="color:#059669">场均 {data["tools_per_session"]:.1f} 次 · 杠杆 {data["tool_per_msg"]}×</span></div>'
        '</div>'
        '<div class="bt-footer"><span>Local-First · 0 字节云端足迹 · 瓷光工作台</span><span style="color:#2563EB">右滑查看 03 黄金心流 →</span></div>'
        '</div>'
    )

    # ---- Bento P03 (9:16) ----
    bt_heat = ["#E8EDF5", "#A7F3D0", "#34D399", "#10B981", "#047857"]
    bt_sidecar = [
        ("最长连击", f"{data['streak_n']} 天", f"覆盖 {data['streak_share_pct']}% 活跃日", "#059669"),
        ("全年出勤", f"{data['attendance_pct']}%", f"日均 {data['sessions_per_day']:.1f} 次", "#2563EB"),
        ("周末心流", f"{data['weekend_pct']}%", f"{data['peak_weekday_zh']}最旺", "#4F46E5"),
    ]
    peak_m = data["peak_month"] or 1
    mpeak = data["peak_month_cnt"]
    bt_night_lbl = f"凌晨 {data['latest_night_time']}" if data["latest_night_time"] else "0 点前收工"
    bt_night_sub = f"深夜心流 {data['night_count']:,} 次 ({data['night_pct']}%)" if data["latest_night_time"] else "规律作息零熬夜"
    p3 = (
        f'<div class="card bt" id="bt-03" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(3, "黄金心流与节律")
        + f'<div class="bt-hero" style="height:278px;padding:24px 28px;display:grid;grid-template-columns:1.1fr 0.95fr 0.95fr;gap:16px;align-items:center;background-image:linear-gradient(115deg, rgba(9,19,38,0.92) 0%, rgba(13,27,53,0.78) 58%, rgba(10,36,56,0.42) 100%), url(\'{aurora2}\');background-position:left bottom">'
        '<div>'
        f'<div style="font-size:18px;font-weight:800;color:#6EE7B7">{_esc(data["chrono_title"])} · 黄金窗 {_esc(data["golden_window"])}</div>'
        f'<div class="tnum" style="font-size:106px;font-weight:900;line-height:1.02;margin:4px 0">{data["peak_hour"]:02d}:00</div>'
        f'<div style="font-size:19px;font-weight:800;color:#A5B4FC">峰值时刻 · {data["peak_weekday_zh"]}最强</div></div>'
        '<div style="background:rgba(15,23,42,0.64);border:1px solid rgba(125,211,252,0.36);backdrop-filter:blur(12px);border-radius:20px;padding:18px 20px">'
        '<div style="font-size:17px;font-weight:800;color:#7DD3FC">年度峰值日</div>'
        f'<div class="tnum" style="font-size:56px;font-weight:900;line-height:1.08;margin:6px 0">{data["max_daily"]:,}<span class="unit">次</span></div>'
        f'<div style="font-size:17px;font-weight:800;color:#6EE7B7">{_esc(data["busiest_mmdd"])} · 平日 {data["busiest_mult"]}× 常态</div></div>'
        '<div style="background:rgba(15,23,42,0.64);border:1px solid rgba(165,180,252,0.36);backdrop-filter:blur(12px);border-radius:20px;padding:18px 20px">'
        '<div style="font-size:17px;font-weight:800;color:#C7D2FE">最晚心流时刻</div>'
        f'<div class="tnum" style="font-size:44px;font-weight:900;line-height:1.18;margin:10px 0 8px;color:#F8FAFC">{_esc(bt_night_lbl)}</div>'
        f'<div style="font-size:16.5px;font-weight:700;color:#CBD5E1">{_esc(bt_night_sub)}</div></div>'
        '</div>'
        '<div class="bt-glass" style="padding:18px 22px">'
        '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">'
        f'<span style="font-size:24px;font-weight:900">年度每日协作热力图</span><span style="background:#ECFDF5;color:#059669;padding:5px 15px;border-radius:99px;font-size:17px;font-weight:800">活跃 {data["active_days"]} 天 · {data["first_mmdd"]} → {data["last_mmdd"]}</span></div>'
        + _render_heatmap_with_sidecar(data, bt_heat, "#526278", bt_sidecar, radius=4, glow_col="rgba(5,150,105,0.45)", card_bg="#F8FAFC", card_border="1.2px solid #E2E8F0", sub_col="#64748B")
        + '</div>'
        '<div class="bt-glass" style="padding:18px 22px;height:310px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px"><span style="font-size:24px;font-weight:900">12 个月活跃节奏</span><span style="background:#EFF6FF;color:#2563EB;padding:5px 15px;border-radius:99px;font-size:17.5px;font-weight:800">{peak_m}月 {mpeak}次（占全年 {data["peak_month_share_pct"]}%）</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_monthly_trend_wide(data["monthly"], "#2563EB", "#93C5FD", "#4F46E5", "#526278", radius=7)}</div></div>'
        '<div style="display:grid;grid-template-columns:1.1fr 0.9fr;gap:16px;height:354px">'
        '<div class="bt-glass" style="padding:18px 20px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:6px"><span style="font-size:24px;font-weight:900">星期偏好</span><span style="font-size:18.5px;font-weight:800;color:#4F46E5">{data["peak_weekday_zh"]}最旺 · 周末 {data["weekend_pct"]}%</span></div>'
        f'<div style="flex:1;min-height:0">{_svg_weekday_bars(data["weekdays"], "#4F46E5", "#C7D2FE", "#526278", radius=7)}</div></div>'
        '<div class="bt-glass" style="padding:16px 20px;display:flex;flex-direction:column;align-items:center">'
        '<div style="width:100%;font-size:24px;font-weight:900">24 小时极光光环钟</div>'
        f'<div style="width:280px;height:280px;margin-top:4px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "bento")}</div></div>'
        '</div>'
        '<div class="bt-glass" style="padding:20px 24px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        f'<div style="display:flex;justify-content:space-between;align-items:center"><div><div style="font-size:25px;font-weight:900">Token 流向与缓存节流</div><div style="font-size:17px;font-weight:700;color:#64748B;margin-top:3px">{data["cache_pct"]}% 上下文命中复用（{_esc(_fmt(data["cached_tokens"], loc))}）</div></div>'
        f'<span style="background:#ECFDF5;color:#059669;padding:8px 18px;border-radius:99px;font-size:19px;font-weight:900">打 {data["cache_pay_fold"]} 折 · 省 ≈ {_esc(data["est_saved_str"])}</span></div>'
        f'<div style="flex:1;min-height:0;display:flex;align-items:center;margin-top:6px">{_svg_token_sankey_wide(data["input_tokens"], data["cached_tokens"], data["output_tokens"], data["reasoning_tokens"], loc)}</div>'
        '</div>'
        '<div class="bt-footer"><span>Local-First · 0 字节云端足迹 · 瓷光工作台</span><span style="color:#2563EB">右滑查看 04 年度效率名片 →</span></div>'
        '</div>'
    )

    # ---- Bento P04 (9:16) ----
    b_styles = [("#2563EB","#EFF6FF"),("#059669","#ECFDF5"),("#EA580C","#FFF7ED"),("#4F46E5","#EEF2FF"),("#D97706","#FEF3C7"),("#0284C7","#E0F2FE")]
    bt_badges = "".join(
        f'<div style="background:#F8FAFC;border:1.2px solid #E2E8F0;border-radius:20px;padding:15px 18px;display:flex;flex-direction:column;justify-content:center;gap:6px">'
        f'<div style="display:flex;align-items:center;gap:10px"><span style="display:inline-flex;padding:7px;border-radius:12px;background:{bg}">{_svg_icon(k, 21, col)}</span>'
        f'<span style="font-size:18.5px;font-weight:800;color:#475569">{_esc(bt)}</span></div>'
        f'<div class="tnum" style="font-size:27px;font-weight:900;color:{col};line-height:1.15;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bval)}</div>'
        f'<div style="font-size:15.5px;font-weight:700;color:#64748B;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bsub)}</div></div>'
        for (k, bt, bval, bsub), (col, bg) in zip(data["theme_badges"]["BentoLight"], b_styles)
    )
    p4 = (
        f'<div class="card bt" id="bt-04" style="background-image:url(\'{bg_studio}\')">'
        + GRAIN_SVG + _hdr(4, "年度效率名片")
        + f'<div class="bt-hero" style="height:294px;padding:24px 28px;display:flex;justify-content:space-between;align-items:center;background-image:linear-gradient(120deg, rgba(16,14,38,0.92) 0%, rgba(23,21,59,0.78) 58%, rgba(28,26,66,0.34) 100%), url(\'{aurora2}\');background-position:right top">'
        '<div style="max-width:675px">'
        f'<span style="background:rgba(16,185,129,0.24);border:1px solid rgba(52,211,153,0.48);color:#A7F3D0;padding:6px 16px;border-radius:99px;font-size:18px;font-weight:800">{data["year"]} 年度效率名片 · LV.{data["rpg_level"]}</span>'
        f'<div style="font-size:58px;font-weight:900;line-height:1.1;margin:12px 0 10px">{_esc(data["personality"])}</div>'
        f'<div style="font-size:21.5px;font-weight:800;color:#C7D2FE">{_esc(data["analogy_line"])}</div>'
        '<div style="display:flex;gap:12px;margin-top:16px">'
        f'<span style="background:rgba(37,99,235,0.44);color:#DBEAFE;padding:6px 16px;border-radius:99px;font-size:18px;font-weight:800">Token {_esc(_fmt(data["tokens"], loc))}</span>'
        f'<span style="background:rgba(79,70,229,0.44);color:#E0E7FF;padding:6px 16px;border-radius:99px;font-size:18px;font-weight:800">省约 {_esc(data["saved_work_hours"])}h</span>'
        f'<span style="background:rgba(5,150,105,0.44);color:#D1FAE5;padding:6px 16px;border-radius:99px;font-size:18px;font-weight:800">缓存省 {_esc(data["est_saved_str"])}</span>'
        '</div></div>'
        '<div class="bt-holo-wrap" style="width:232px;height:232px"><div class="bt-holo-inner">'
        '<div style="font-size:16px;font-weight:800;color:#A5B4FC">全息战力评级</div>'
        f'<div class="tnum" style="font-size:78px;font-weight:900;line-height:1;background:linear-gradient(135deg,#A7F3D0,#7DD3FC,#E9D5FF);-webkit-background-clip:text;-webkit-text-fill-color:transparent">{_esc(data["rank_code"])}</div>'
        f'<div style="font-size:19px;font-weight:800;color:#fff">{_esc(data["rank_title"])}</div>'
        f'<div style="height:9px;border-radius:99px;background:rgba(255,255,255,0.14);overflow:hidden"><div style="height:100%;width:{data["radar_avg"]}%;background:linear-gradient(90deg,#34D399,#38BDF8)"></div></div>'
        '</div></div></div>'
        '<div class="bt-glass" style="padding:18px 24px;height:426px;display:flex;flex-direction:column">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px"><span style="font-size:25px;font-weight:900">五维能力雷达与评估明细</span><span style="background:#EFF6FF;color:#2563EB;padding:5px 15px;border-radius:99px;font-size:18px;font-weight:800">均分 {data["radar_avg"]} / 100</span></div>'
        '<div style="display:grid;grid-template-columns:430px 1fr;gap:28px;align-items:center;flex:1;min-height:0">'
        f'<div style="height:336px">{_svg_radar(data["radar_axes"], "#2563EB", "#4F46E5", "#0EA5E9", "#B8C4D8", "#0F172A", "#2563EB")}</div>'
        f'{_render_radar_axis_bars(data["radar_axes"], ["#2563EB", "#059669", "#4F46E5", "#EA580C", "#0284C7"], "#E8EEF6", "#0F172A", radius=99)}'
        '</div></div>'
        '<div class="bt-glass" style="padding:18px 22px;height:476px;display:flex;flex-direction:column">'
        '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:12px"><span style="font-size:25px;font-weight:900">年度成就徽章墙</span><span style="font-size:19px;font-weight:800;color:#059669">解锁 6/6</span></div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;flex:1">{bt_badges}</div></div>'
        '<div class="bt-glass" style="padding:24px 28px;flex:1;display:flex;justify-content:space-between;align-items:center;gap:24px">'
        '<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;height:100%">'
        '<div><div style="display:flex;align-items:center;gap:12px;margin-bottom:14px">'
        '<span style="background:#EFF6FF;color:#2563EB;padding:6px 15px;border-radius:99px;font-size:16px;font-weight:800">YEAR IN REVIEW · 年度效率宣言</span>'
        '<span style="background:#ECFDF5;color:#059669;padding:6px 15px;border-radius:99px;font-size:16px;font-weight:800">● 0 字节云端上传</span></div>'
        f'<div style="font-size:27px;font-weight:900;line-height:1.58;color:#0F172A">{_esc(data["quotes"]["BentoLight"])}</div></div>'
        '<div style="display:flex;gap:12px;flex-wrap:wrap">'
        f'<span style="background:#F1F5F9;color:#0F172A;padding:8px 16px;border-radius:99px;font-size:17px;font-weight:800">✦ {data["sessions"]:,} 次深度心流</span>'
        f'<span style="background:#ECFDF5;color:#059669;padding:8px 16px;border-radius:99px;font-size:17px;font-weight:800">✦ 缓存打 {data["cache_pay_fold"]} 折</span>'
        f'<span style="background:#EEF2FF;color:#4F46E5;padding:8px 16px;border-radius:99px;font-size:17px;font-weight:800">✦ 连续 {data["streak_n"]} 天不间断</span>'
        '</div>'
        '<div style="border-top:1px solid #E2E8F0;padding-top:12px;display:flex;justify-content:space-between;align-items:center;font-size:16.5px;font-weight:800;color:#64748B">'
        '<span>严格只读 · 自动跳过密钥 · 仅聚合统计无正文</span>'
        f'<span class="tnum" style="font-family:var(--font-mono);color:#2563EB">ARC-{data["year"]}-{data["sessions"]:05d}</span></div>'
        '</div>'
        '<div style="width:228px;height:228px;border-radius:26px;overflow:hidden;background:#FFFFFF;flex-shrink:0;display:flex;align-items:center;justify-content:center;border:1px solid #E2E8F0">'
        f'<img src="{vault_img}" style="width:100%;height:100%;object-fit:cover;transform:scale(1.42)"/></div>'
        '</div>'
        '<div class="bt-footer"><span>Local-First · 0 字节云端足迹 · 瓷光工作台典藏</span><span style="color:#059669">完 · 四联全套年报</span></div>'
        '</div>'
    )
    return [p1, p2, p3, p4]


# ======================================================================
# THEME 4: LINUX TERMINAL (极客终端命令行 · 9:16 手机全屏版)
# ======================================================================
def _build_tm_pages(data: dict[str, Any]) -> list[str]:
    loc = data["locale"]
    tm_emblem_img = _asset_uri("gflow_tm_cyber_emblem.jpg")

    def _tm_wrap(page: int, cmd: str, tab_name: str, body: str) -> str:
        tabs = [("01", "总览"), ("02", "阵营"), ("03", "节奏"), ("04", "收官")]
        tab_html = "".join(
            f'<span style="padding:0 14px;display:flex;align-items:center;{"background:#238636;color:#fff" if i + 1 == page else "color:#8B949E"}">{n}:{t}</span>'
            for i, (n, t) in enumerate(tabs)
        )
        return (
            f'<div class="card tm" id="tm-0{page}">'
            + GRAIN_SVG
            + '<div class="tm-win">'
            + '<div class="tm-titlebar">'
            '<div class="tm-dots"><i style="background:#FF5F56"></i><i style="background:#FFBD2E"></i><i style="background:#27C93F"></i>'
            f'<span style="margin-left:10px;font-size:17px;font-weight:800;color:#C9D1D9">root@local:~/agent-wrapped — zsh ({tab_name})</span></div>'
            f'<div style="display:flex;gap:14px;font-size:15.5px;font-weight:800"><span style="color:#39FF14">● OFFLINE</span><span style="color:#FBBF24">CACHE {data["cache_pct"]}%</span><span style="color:#38BDF8">0{page}/04</span></div>'
            '</div>'
            '<div class="tm-body">'
            f'<div class="tm-prompt"><span style="color:#39FF14">❯</span><span style="color:#38BDF8">agent-wrapped</span><span style="color:#E6EDF3">{_esc(cmd)}</span>'
            '<span style="display:inline-block;width:10px;height:20px;background:#39FF14;margin-left:2px;box-shadow:0 0 8px #39FF14"></span></div>'
            + body
            + '</div>'
            '<div class="tm-statusbar">'
            f'<div style="display:flex;align-items:stretch"><span class="tm-seg" style="background:#38BDF8;color:#06090F">NORMAL</span>{tab_html}</div>'
            f'<div style="display:flex;align-items:stretch"><span class="tm-seg" style="color:#8B949E">utf-8</span><span class="tm-seg" style="background:#182332;color:#39FF14">0B UPLOAD</span><span class="tm-seg" style="background:#FBBF24;color:#06090F">EXIT 0</span></div>'
            '</div></div></div>'
        )

    # ---- Terminal P01 (9:16) ----
    palette_blocks = "".join(
        f'<i style="display:inline-block;width:25px;height:14px;background:{c}"></i>'
        for c in ("#FF5F56", "#39FF14", "#FBBF24", "#38BDF8", "#C084FC", "#2DD4BF", "#E6EDF3", "#48566A")
    )
    kpis = [
        ("01", "SESSIONS // 会话总数", f"{data['sessions']:,}", f"日均 {data['sessions_per_day']:.1f} 次 · {data['agent_count']} 平台", "#39FF14", 92),
        ("02", "MESSAGES // 消息轮次", f"{data['messages']:,}", f"场均 {data['messages_per_session']:.1f} 条往返", "#38BDF8", 86),
        ("03", "AUTO_EXEC // 工具调用", f"{data['tool_calls']:,}", f"杠杆 {data['tool_per_msg']}× · 省 ≈ {data['saved_work_hours']}h" if data["tool_calls"] > 0 else "pure chat mode", "#FBBF24", 94),
        ("04", "UPTIME // 活跃天数", f"{data['active_days']:,}<span class='unit'>天</span>", f"出勤 {data['attendance_pct']}% · 连击 {data['streak_n']} 天", "#C084FC", data["attendance_pct"]),
    ]
    tm_kpis = "".join(
        f'<div class="tm-box" style="padding:30px 22px 24px;height:242px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<span class="tm-box-tag" style="color:{c}">[{num}] {lbl}</span>'
        f'<div class="tnum" style="font-size:80px;font-weight:900;color:{c};text-shadow:0 0 22px {c}44;line-height:1.04">{val}</div>'
        f'<div style="font-size:18.5px;font-weight:700;color:#8B949E;font-family:var(--font-sans)">{_esc(sub)}</div>'
        f'<div class="tm-bar-track" style="height:14px"><div style="height:100%;width:{max(8, pct)}%;background:linear-gradient(90deg,{c}88,{c})"></div></div>'
        '</div>'
        for num, lbl, val, sub, c, pct in kpis
    )
    tm_tags = "".join(
        f'<span style="background:rgba(56,189,248,0.12);border:1px solid {c};color:{c};padding:9px 17px;border-radius:7px;font-size:19px;font-weight:800;font-family:var(--font-sans)">{_esc(t)}</span>'
        for t, c in zip(data["tags"], ("#39FF14", "#38BDF8", "#FBBF24", "#C084FC", "#2DD4BF", "#FB7185"))
    )
    emblem_html = (
        f'<img src="{tm_emblem_img}" style="width:218px;height:198px;object-fit:contain;border-radius:8px"/>'
        if tm_emblem_img
        else _svg_cyber_hypercube(data["year"])
    )
    exp_filled = max(1, min(20, int(round(data["rpg_level"] / 5.0))))
    exp_bar = "█" * exp_filled + "░" * (20 - exp_filled)
    sudo_warn = (
        f'# WARN: 检测到凌晨 {data["latest_night_time"]} 仍在 commit 思考，建议执行 sudo sleep'
        if data["latest_night_time"]
        else '# INFO: 全年未触发深夜告警，生物钟 daemon 运行良好'
    )
    p1 = _tm_wrap(
        1, f" --year {data['year']} --offline --no-telemetry", "01:封面总览",
        '<div class="tm-box glow-g" style="padding:26px 24px 22px;margin-top:8px;display:grid;grid-template-columns:266px 1fr;gap:24px;align-items:center">'
        '<span class="tm-box-tag g">┌─ fastfetch // AGENT-WRAPPED ─┐</span>'
        '<div style="background:#080D14;border:1.5px solid #223449;border-radius:12px;padding:16px 12px 16px;text-align:center">'
        + emblem_html
        + f'<div style="font-size:18px;font-weight:900;color:#38BDF8;margin:8px 0 12px">LV.{data["rpg_level"]} · RANK {data["rank_code"]}</div>'
        f'<div style="display:flex;justify-content:center;gap:3px">{palette_blocks}</div>'
        '</div>'
        '<div>'
        '<div style="font-size:21px;font-weight:800;color:#8B949E;font-family:var(--font-sans)">全年累计处理 Token 总量 (TOTAL_TOKENS)</div>'
        f'<div class="tnum" style="font-size:140px;font-weight:900;line-height:1.02;color:#39FF14;text-shadow:0 0 32px rgba(57,255,20,0.42);margin:10px 0 14px">{_esc(_fmt(data["tokens"], loc))}</div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px 16px;font-size:18.5px;font-weight:700;font-family:var(--font-sans)">'
        f'<div><span style="color:#38BDF8">EXACT:</span> <span class="tnum">{data["tokens"]:,}</span></div>'
        f'<div><span style="color:#38BDF8">WINDOW:</span> {data["first_mmdd"]} → {data["last_mmdd"]}</div>'
        f'<div><span style="color:#38BDF8">UPTIME:</span> {data["active_days"]}d ({data["attendance_pct"]}%)</div>'
        f'<div><span style="color:#38BDF8">LEVERAGE:</span> <span style="color:#FBBF24">{data["tool_per_msg"]}× exec/msg</span></div>'
        '</div>'
        '<div style="margin-top:16px;padding:12px 16px;background:rgba(57,255,20,0.09);border-left:4px solid #39FF14;font-size:21px;font-weight:800;font-family:var(--font-sans);color:#E6EDF3">'
        f'{_esc(data["analogy_line"])}</div>'
        '</div></div>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:18px 16px;margin-top:8px">{tm_kpis}</div>'
        '<div class="tm-box glow-c" style="padding:26px 24px 22px;margin-top:8px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        '<span class="tm-box-tag">┌─ cat ~/.agent_persona.env ─┐</span>'
        '<div style="display:flex;flex-direction:column;gap:18px;font-size:20.5px;font-weight:800">'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">ARCHETYPE=</span><span style="color:#E6EDF3;font-family:var(--font-sans)">"{_esc(data["personality"])} :: {_esc(data["loyalty_tag"])}"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">MAIN_DAEMON=</span><span style="color:#39FF14;font-family:var(--font-sans)">"{_esc(data["top_agent"])} ({data["top_agent_pct"]}%) · {_esc(data["heavy_agent"])} ({data["heavy_ratio"]}× 密度)"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">GOLDEN_FLOW=</span><span style="color:#38BDF8;font-family:var(--font-sans)">"{_esc(data["chrono_title"])} · 黄金窗 {_esc(data["golden_window"])} ({data["peak_weekday_zh"]}峰值)"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">WORK_AUTOMATED=</span><span style="color:#FBBF24;font-family:var(--font-sans)">"≈ {data["saved_work_hours"]} 小时 ({data["saved_work_days"]} 工作日) · SHELL 占比 {data["shell_share_pct"]}%"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">CACHE_DISCOUNT=</span><span style="color:#2DD4BF;font-family:var(--font-sans)">"{data["cache_pct"]}% hit · 打 {data["cache_pay_fold"]} 折 (saved ≈ {_esc(data["est_saved_str"])})"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">DEEPEST_PROC=</span><span style="color:#E6EDF3;font-family:var(--font-sans)">"{data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))} ({_esc(data["max_tokens_agent"])})"</span></div>'
        f'<div><span style="color:#39FF14">$</span> <span style="color:#8B949E">EXP_GAUGE=</span><span style="color:#39FF14">[{exp_bar}]</span> <span style="color:#38BDF8">LV.{data["rpg_level"]} -> LV.{min(99, data["rpg_level"] + 1)}</span></div>'
        f'<div style="color:#C084FC;font-family:var(--font-sans);font-size:19.5px">{_esc(sudo_warn)}</div>'
        '</div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:11px;padding-top:16px;border-top:1px dashed #24354B">{tm_tags}</div>'
        '</div>'
    )

    # ---- Terminal P02 (9:16 — htop Top 6 + Models|DNA + Full-Width Tools) ----
    agents = data["agents"]
    tot_s = sum(a["sessions"] for a in agents) or 1
    max_s = max((a["sessions"] for a in agents), default=1) or 1
    t_cols = ["#39FF14", "#38BDF8", "#FBBF24", "#C084FC", "#2DD4BF", "#FB7185"]
    proc_rows = "".join(
        '<div style="display:grid;grid-template-columns:72px 226px 1fr 130px 134px;align-items:center;gap:12px;padding:13px 0;border-bottom:1px dashed #223044">'
        f'<span class="tnum" style="color:#8B949E;font-size:17.5px">100{i + 1}</span>'
        f'<div><div style="font-size:23px;font-weight:900;color:{t_cols[i % 6]}">{_esc(item["agent"])}</div><div class="tnum" style="font-size:15.5px;color:#8B949E;font-family:var(--font-sans)">{_esc(_fmt(item["tools"], loc))} 工具 · {_esc(_fmt(item["messages"], loc))} 消息</div></div>'
        f'<div class="tm-bar-track" style="height:16px"><div style="height:100%;width:{max(6, round(100 * item["sessions"] / max_s, 1))}%;background:linear-gradient(90deg,{t_cols[i % 6]}88,{t_cols[i % 6]})"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:19px;font-weight:800;color:#E6EDF3">{item["sessions"]:,} ({int(round(100 * item["sessions"] / tot_s))}%)</span>'
        f'<span class="tnum" style="text-align:right;font-size:23px;font-weight:900;color:{t_cols[i % 6]}">{_esc(_fmt(item["tokens"], loc))}</span>'
        '</div>'
        for i, item in enumerate(agents[:6])
    )
    mod_lines = "".join(
        f'<div style="display:flex;justify-content:space-between;align-items:center;padding:12px 14px;background:#0C131D;border:1px solid #223044;border-radius:7px">'
        f'<span style="font-size:18.5px;font-weight:800;color:{"#39FF14" if i==0 else "#E6EDF3"}"><span style="color:#8B949E;margin-right:8px">-rwx</span>{_esc(m)}</span>'
        f'<span style="font-size:15.5px;font-weight:900;color:{"#39FF14" if i==0 else "#38BDF8"}">#0{i + 1}</span></div>'
        for i, m in enumerate(data["top_models"][:4])
    )
    ctopics = data["clean_topics"]
    tot_tp = sum(c for _, c, _ in ctopics) or 1
    max_tp = max((c for _, c, _ in ctopics), default=1) or 1
    tp_lines = "".join(
        f'<div style="display:grid;grid-template-columns:92px 1fr 62px;align-items:center;gap:12px;font-family:var(--font-sans)">'
        f'<span style="font-size:20px;font-weight:800;color:{"#8B949E" if is_o else "#E6EDF3"}">{_esc(tl)}</span>'
        f'<div class="tm-bar-track" style="height:15px"><div style="height:100%;width:{max(6, round(100 * tc / max_tp, 1))}%;background:{"#4B5B6E" if is_o else t_cols[i % 4]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:19px;font-weight:900;color:{"#8B949E" if is_o else t_cols[i % 4]}">{_fmt_pct(tc, tot_tp)}</span></div>'
        for i, (tl, tc, is_o) in enumerate(ctopics)
    )
    tools = data["norm_tools"][:5]
    max_t = max((c for _, c in tools), default=1) or 1
    top1_tool_name = tools[0][0] if tools else "—"
    top1_tool_pct = _fmt_pct(tools[0][1], data["tool_calls"]) if tools else "0%"
    tool_lines = "".join(
        f'<div style="display:grid;grid-template-columns:230px 1fr 144px;align-items:center;gap:16px">'
        f'<span style="font-size:23px;font-weight:900;color:#E6EDF3"><span style="color:#39FF14">$ </span>{_esc(tn)}</span>'
        f'<div class="tm-bar-track" style="height:18px"><div style="height:100%;width:{max(5, round(100 * tc / max_t, 1))}%;background:{t_cols[i % 5]}"></div></div>'
        f'<span class="tnum" style="text-align:right;font-size:22px;font-weight:900;color:{t_cols[i % 5]}">{tc:,} 次</span></div>'
        for i, (tn, tc) in enumerate(tools)
    )
    tm_heavy_str = (
        f'HEAVY_WORKER: <b style="color:#FBBF24">{_esc(data["heavy_agent"])}</b> ({_esc(data["heavy_tok_per_sess"])}/sess · {data["heavy_ratio"]}×)'
        if data["has_heavy_contrast"]
        else f'DEEPEST_PROC: <b style="color:#FBBF24">{data["max_messages_session"]:,} 轮 · {_esc(_fmt(data["max_tokens_session"], loc))}</b>'
    )
    p2 = _tm_wrap(
        2, " ps --sort=-sessions --inspect-weapons", "02:阵营兵器",
        '<div class="tm-box glow-g" style="padding:20px 20px 16px;margin-top:8px">'
        '<span class="tm-box-tag g">┌─ htop // AGENT PROCESS TABLE (TOP 6 BY SESSIONS) ─┐</span>'
        '<div style="display:grid;grid-template-columns:72px 226px 1fr 130px 134px;gap:12px;font-size:15.5px;font-weight:900;color:#39FF14;background:rgba(57,255,20,0.14);border:1px solid rgba(57,255,20,0.42);padding:7px 10px;border-radius:5px;margin-bottom:6px">'
        '<span>PID</span><span>AGENT</span><span>CPU / LOAD</span><span style="text-align:right">SESS</span><span style="text-align:right">TOKENS</span></div>'
        + proc_rows
        + f'<div style="display:flex;justify-content:space-between;margin-top:12px;font-size:18px;font-weight:800;font-family:var(--font-sans);color:#8B949E">'
        f'<span>MAIN_DAEMON: <b style="color:#39FF14">{_esc(data["top_agent"])}</b> ({data["top_agent_pct"]}%)</span>'
        f'<span>{tm_heavy_str}</span></div>'
        '</div>'
        '<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;height:396px;margin-top:6px">'
        f'<div class="tm-box" style="padding:22px 18px 18px;display:flex;flex-direction:column;justify-content:space-between"><span class="tm-box-tag">┌─ ls -la /models ─┐</span><div style="display:flex;flex-direction:column;gap:12px">{mod_lines}</div></div>'
        '<div class="tm-box" style="padding:22px 18px 18px;display:flex;flex-direction:column;justify-content:space-between">'
        f'<span class="tm-box-tag m">┌─ cat topics.dna ({_esc(data["lead_domain_str"])}) ─┐</span>'
        f'<div style="display:flex;flex-direction:column;gap:18px">{tp_lines}</div>'
        '<div style="background:#080D14;border:1px solid #223044;border-radius:8px;padding:12px 14px;font-size:16px;font-weight:800;display:flex;justify-content:space-between">'
        f'<span style="color:#8B949E">MAX_PROC: <b style="color:#FBBF24">{data["max_messages_session"]:,} 轮</b></span>'
        f'<span style="color:#38BDF8">PEAK_MEM: <b style="color:#39FF14">{_esc(_fmt(data["max_tokens_session"], loc))}</b></span></div>'
        '</div></div>'
        '<div class="tm-box glow-c" style="padding:24px 22px 20px;margin-top:6px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        f'<span class="tm-box-tag y">┌─ history | top 5 tools (SHELL {data["shell_share_pct"]}%) ─┐</span>'
        f'<div style="display:flex;flex-direction:column;justify-content:space-evenly;flex:1;margin:8px 0">{tool_lines}</div>'
        '<div style="border-top:1px dashed #24354B;padding-top:14px;display:flex;justify-content:space-between;align-items:baseline;font-size:18px;font-weight:800">'
        f'<span style="color:#38BDF8">TOTAL_EXECUTIONS = <b style="color:#39FF14">{data["tool_calls"]:,}</b> ({_esc(_fmt(data["tool_calls"], loc))})</span>'
        f'<span style="color:#8B949E">TOP1 = <b style="color:#FBBF24">{_esc(top1_tool_name)} ({top1_tool_pct})</b> · {data["tools_per_session"]:.1f}/sess</span>'
        '</div></div>'
    )

    # ---- Terminal P03 (9:16) ----
    tm_heat = ["#141D28", "#0E4429", "#006D32", "#26A641", "#39D353"]
    tm_sidecar = [
        ("MAX_STREAK", f"{data['streak_n']}d", f"share {data['streak_share_pct']}%", "#39FF14"),
        ("ATTENDANCE", f"{data['attendance_pct']}%", f"avg {data['sessions_per_day']:.1f}/d", "#38BDF8"),
        ("WEEKEND_OPS", f"{data['weekend_pct']}%", f"peak {data['peak_weekday_zh']}", "#C084FC"),
    ]
    peak_m = data["peak_month"] or 1
    mpeak = data["peak_month_cnt"]
    df_parts = [
        ("/cache", "缓存命中", data["cached_tokens"], "#39FF14"),
        ("/input", "原始输入", data["input_tokens"], "#38BDF8"),
        ("/output", "模型输出", data["output_tokens"], "#C084FC"),
        ("/reason", "深度推理", data["reasoning_tokens"], "#FBBF24"),
    ]
    df_rows = "".join(
        f'<div style="display:grid;grid-template-columns:284px 1fr 140px;align-items:center;gap:14px">'
        f'<span style="font-size:19.5px;font-weight:800;white-space:nowrap"><span style="color:{c}">{mnt}</span> <span style="color:#8B949E;font-family:var(--font-sans)">{lbl} ({_fmt_pct(v, data["tok_sum"])})</span></span>'
        f'<div class="tm-bar-track" style="height:16px"><div style="height:100%;width:{max(3, round(100 * v / data["tok_sum"], 1))}%;background:{c}"></div></div>'
        f'<span class="tnum" style="text-align:right;color:{c};font-size:22px;font-weight:900">{_esc(_fmt(v, loc))}</span></div>'
        for mnt, lbl, v, c in df_parts
    )
    night_daemon = f"last_seen={data['latest_night_time']}" if data["latest_night_time"] else "nocturnal=0 (clean)"
    p3 = _tm_wrap(
        3, " rhythm --tz=local --spike-detect --df", "03:节奏效率",
        '<div class="tm-box glow-c" style="padding:20px 22px 18px;margin-top:6px;display:grid;grid-template-columns:1.05fr 0.98fr 0.97fr;gap:16px;align-items:center">'
        '<span class="tm-box-tag">┌─ btop // CIRCADIAN & SPIKE MONITOR ─┐</span>'
        f'<div><div style="font-size:17px;color:#38BDF8;font-weight:800">{_esc(data["chrono_title"])} · WIN {_esc(data["golden_window"])}</div>'
        f'<div class="tnum" style="font-size:96px;font-weight:900;line-height:1.02;color:#39FF14;text-shadow:0 0 26px rgba(57,255,20,0.35);margin:4px 0">{data["peak_hour"]:02d}:00</div>'
        f'<div style="font-size:18px;font-weight:800;color:#FBBF24;font-family:var(--font-sans)">峰值时区 · {data["peak_weekday_zh"]}最忙</div></div>'
        '<div style="background:#080D14;border:1px solid rgba(251,191,36,0.48);border-radius:10px;padding:15px 16px">'
        '<div style="font-size:15.5px;color:#FBBF24;font-weight:800">[SPIKE_ALERT]</div>'
        f'<div class="tnum" style="font-size:52px;font-weight:900;line-height:1.08;color:#E6EDF3;margin:4px 0">{data["max_daily"]:,}<span class="unit">次</span></div>'
        f'<div class="tnum" style="font-size:16.5px;font-weight:800;color:#39FF14">{_esc(data["busiest_mmdd"])} · {data["busiest_mult"]}× baseline</div></div>'
        '<div style="background:#080D14;border:1px solid rgba(192,132,252,0.48);border-radius:10px;padding:15px 16px">'
        '<div style="font-size:15.5px;color:#C084FC;font-weight:800">[NIGHT_DAEMON]</div>'
        f'<div class="tnum" style="font-size:44px;font-weight:900;line-height:1.18;color:#E6EDF3;margin:6px 0 4px">{_esc(data["latest_night_time"] or "00:00")}</div>'
        f'<div style="font-size:16px;font-weight:800;color:#38BDF8;font-family:var(--font-sans)">{_esc(night_daemon)} · 深夜 {data["night_pct"]}%</div></div>'
        '</div>'
        '<div class="tm-box glow-g" style="padding:18px 18px 14px;margin-top:4px">'
        f'<span class="tm-box-tag g">┌─ DAILY HEATMAP // {data["first_mmdd"]} → {data["last_mmdd"]} ({data["active_days"]}d) ─┐</span>'
        + _render_heatmap_with_sidecar(data, tm_heat, "#8B949E", tm_sidecar, radius=3, glow_col="rgba(57,211,83,0.55)", card_bg="#080D14", card_border="1px solid #223247", sub_col="#8B949E")
        + '</div>'
        '<div class="tm-box" style="padding:18px 16px 12px;height:294px;display:flex;flex-direction:column;margin-top:4px">'
        f'<span class="tm-box-tag">┌─ MONTHLY ({peak_m}月 {mpeak}次 · 占全年 {data["peak_month_share_pct"]}%) ─┐</span>'
        f'<div style="flex:1;min-height:0">{_svg_monthly_trend_wide(data["monthly"], "#39FF14", "#1F6FEB", "#38BDF8", "#8B949E", radius=4)}</div></div>'
        '<div style="display:grid;grid-template-columns:1.1fr 0.9fr;gap:16px;height:344px;margin-top:4px">'
        '<div class="tm-box" style="padding:18px 16px 12px;display:flex;flex-direction:column">'
        f'<span class="tm-box-tag m">┌─ WEEKDAY ({data["peak_weekday_zh"]}最忙 · 周末 {data["weekend_pct"]}%) ─┐</span>'
        f'<div style="flex:1;min-height:0">{_svg_weekday_bars(data["weekdays"], "#C084FC", "#24354B", "#8B949E", radius=4)}</div></div>'
        '<div class="tm-box" style="padding:18px 16px 12px;display:flex;flex-direction:column;align-items:center">'
        '<span class="tm-box-tag g">┌─ 24H OSCILLOSCOPE ─┐</span>'
        f'<div style="width:274px;height:274px;margin-top:6px">{_svg_polar_clock(data["hourly"], data["peak_hour"], "terminal")}</div></div>'
        '</div>'
        '<div class="tm-box glow-g" style="padding:20px 22px 18px;margin-top:4px;flex:1;display:flex;flex-direction:column;justify-content:space-between">'
        f'<span class="tm-box-tag y">┌─ df -h /tokens (DISCOUNT {data["cache_discount_pct"]}%) ─┐</span>'
        f'<div style="display:flex;flex-direction:column;justify-content:space-between;gap:18px;margin:10px 0">{df_rows}</div>'
        f'<div style="border-top:1px dashed #24354B;padding-top:12px;display:flex;justify-content:space-between;font-size:18px;font-weight:800">'
        f'<span style="color:#8B949E">CACHE_SAVED ≈ <b style="color:#39FF14">{_esc(data["est_saved_str"])}</b></span>'
        f'<span style="color:#FBBF24">PAY_RATE = 折合打 {data["cache_pay_fold"]} 折</span></div>'
        '</div>'
    )

    # ---- Terminal P04 (9:16) ----
    tm_bcols = ["#39FF14", "#38BDF8", "#FBBF24", "#C084FC", "#2DD4BF", "#FB7185"]
    tm_badges = "".join(
        f'<div style="background:#080D14;border:1px solid #24354B;border-left:5px solid {tm_bcols[i]};border-radius:9px;padding:14px 16px;display:flex;flex-direction:column;justify-content:center;gap:6px">'
        f'<div style="display:flex;align-items:center;justify-content:space-between">'
        f'<span style="color:{tm_bcols[i]};font-size:15.5px;font-weight:900">[{_esc(bt)}]</span>'
        f'<span style="color:#48566A;font-size:13.5px;font-weight:800">[0{i + 1}]</span></div>'
        f'<div class="tnum" style="font-size:25px;font-weight:900;color:#E6EDF3;font-family:var(--font-sans);line-height:1.15;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bval)}</div>'
        f'<div style="font-size:15px;font-weight:700;color:#8B949E;font-family:var(--font-sans);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{_esc(bsub)}</div></div>'
        for i, (_, bt, bval, bsub) in enumerate(data["theme_badges"]["Terminal"])
    )
    sha_hex = f"{abs(hash((data['tokens'], data['sessions'], data['year']))):016x}"
    p4 = _tm_wrap(
        4, " sign --profile --verify --export", "04:年度收官",
        '<div class="tm-box glow-g" style="padding:22px 26px 20px;margin-top:6px;display:flex;justify-content:space-between;align-items:center">'
        '<span class="tm-box-tag g">┌─ USER_SIGNATURE // ANNUAL PROFILE ─┐</span>'
        '<div style="max-width:655px;font-family:var(--font-sans)">'
        f'<div style="font-size:18px;font-weight:800;color:#38BDF8;font-family:var(--font-mono)">ROLE_CLASS :: LV.{data["rpg_level"]} · {data["year"]} · {_esc(data["loyalty_tag"])}</div>'
        f'<div style="font-size:56px;font-weight:900;color:#E6EDF3;line-height:1.1;margin:10px 0">{_esc(data["personality"])}</div>'
        f'<div style="font-size:21.5px;font-weight:800;color:#39FF14">{_esc(data["analogy_line"])}</div>'
        '</div>'
        '<div style="width:226px;background:#080E15;border:2px solid #39FF14;border-radius:14px;padding:15px 16px;text-align:center;box-shadow:0 0 26px rgba(57,255,20,0.24)">'
        '<div style="font-size:15px;font-weight:800;color:#38BDF8">SYSTEM RANK</div>'
        f'<div class="tnum" style="font-size:74px;font-weight:900;line-height:1.02;color:#39FF14;text-shadow:0 0 20px rgba(57,255,20,0.5);margin:5px 0">{_esc(data["rank_code"])}</div>'
        f'<div style="font-size:18px;font-weight:800;color:#E6EDF3;font-family:var(--font-sans)">{_esc(data["rank_title"])}</div>'
        f'<div class="tm-bar-track" style="height:9px;margin-top:9px"><div style="height:100%;width:{data["radar_avg"]}%;background:linear-gradient(90deg,#38BDF8,#39FF14)"></div></div>'
        '</div></div>'
        '<div class="tm-box" style="padding:20px 22px 16px;height:414px;display:flex;flex-direction:column;margin-top:4px">'
        f'<span class="tm-box-tag">┌─ RADAR & 5-AXIS BENCHMARK // AVG {data["radar_avg"]}/100 ─┐</span>'
        '<div style="display:grid;grid-template-columns:420px 1fr;gap:28px;align-items:center;flex:1;min-height:0">'
        f'<div style="height:338px">{_svg_radar(data["radar_axes"], "#39FF14", "#39FF14", "#38BDF8", "#304258", "#E6EDF3", "#38BDF8")}</div>'
        f'{_render_radar_axis_bars(data["radar_axes"], ["#39FF14", "#38BDF8", "#FBBF24", "#C084FC", "#2DD4BF"], "#182332", "#E6EDF3", radius=3)}'
        '</div></div>'
        '<div class="tm-box" style="padding:20px 18px 16px;height:452px;display:flex;flex-direction:column;margin-top:4px">'
        '<span class="tm-box-tag y">┌─ ls /achievements/ (6/6 UNLOCKED) ─┐</span>'
        f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;flex:1;margin-top:6px">{tm_badges}</div></div>'
        '<div class="tm-box glow-c" style="padding:24px 24px 20px;margin-top:4px;flex:1;display:flex;justify-content:space-between;align-items:center;gap:22px">'
        '<span class="tm-box-tag g">┌─ gpg --verify && sha256sum privacy.manifest ─┐</span>'
        '<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;height:100%">'
        '<div style="background:#080D14;border-left:5px solid #39FF14;padding:18px 20px;border-radius:0 10px 10px 0">'
        '<div style="font-size:15.5px;color:#38BDF8;font-weight:800;margin-bottom:8px">$ echo "$ANNUAL_VERDICT"</div>'
        f'<div style="font-size:23.5px;font-weight:800;color:#E6EDF3;font-family:var(--font-sans);line-height:1.54">{_esc(data["quotes"]["Terminal"])}</div>'
        '</div>'
        '<div style="display:flex;gap:20px;font-size:17.5px;font-weight:800;color:#8B949E">'
        f'<span>TOKENS=<b style="color:#39FF14">{_esc(_fmt(data["tokens"], loc))}</b></span>'
        f'<span>SESS=<b style="color:#38BDF8">{data["sessions"]:,}</b></span>'
        f'<span>TOOLS=<b style="color:#FBBF24">{_esc(_fmt(data["tool_calls"], loc))}</b></span>'
        f'<span>SAVED=<b style="color:#2DD4BF">≈{_esc(data["est_saved_str"])}</b></span></div>'
        '<div style="font-size:16px;line-height:1.72;font-weight:800">'
        '<div><span style="color:#39FF14">[PASS]</span> READ_ONLY=1 (0444) · OFFLINE=1 · UPLOAD=<b style="color:#39FF14">0B</b> · SECRET_FILTER=ON</div>'
        f'<div style="color:#8B949E">SHA256: <span style="color:#38BDF8">{sha_hex}</span>  ARCHIVE: <span style="color:#FBBF24">ARC-{data["year"]}-{data["sessions"]:05d}-{data["agent_count"]:02d}P</span>  [<span style="color:#39FF14">OK</span>]</div>'
        '</div></div>'
        '<div style="display:flex;flex-direction:column;align-items:center;gap:10px;background:#070B11;border:1.5px solid #263549;padding:16px;border-radius:12px;flex-shrink:0">'
        f'{_svg_datamatrix(data["tokens"] + data["sessions"], 144, "#39FF14")}'
        f'<span style="font-size:15px;color:#38BDF8;font-weight:800">VERIFIED // {data["year"]}</span></div>'
        '</div>'
    )
    return [p1, p2, p3, p4]


def build_deck_html(report: Mapping[str, Any], themes: tuple[str, ...] = THEMES) -> str:
    """Build a 100% offline standalone HTML document containing all selected 9:16 mobile theme decks."""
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
        f'<title>智能体年鉴 {data["year"]} · Agent Wrapped (9:16 手机全屏版)</title>'
        f'<style>{BASE_CSS}</style></head><body>'
        + GLOBAL_SVG_DEFS
        + f'<div class="deck-stage">{"".join(rows_html)}</div></body></html>'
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
    """Export all 4 themes x 4 pages via HTML/CSS/SVG (9:16 1080x1920) + local Chromium, falling back to Pillow."""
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
                        f'body{{margin:0;padding:0;overflow:hidden;}}</style></head><body>{GLOBAL_SVG_DEFS}{page_html}</body></html>'
                    )
                    if not _render_single_via_browser_cli(single_doc, target_path, browser_bin):
                        ok_all = False
                        break
                if not ok_all:
                    break
            rendered = ok_all

    if not rendered:
        return pil_series.export_all_card_series(report, out, stem=stem, themes=themes)

    for theme, t_paths in paths_by_theme.items():
        pil_series.export_theme_strip(t_paths, theme, out / f"{stem}_{theme.lower()}_strip.png")
    pil_series._export_contact_sheet(paths_by_theme, out / f"{stem}_series_contact_sheet.png")
    return paths_by_theme
