from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Iterable

from .achievements import achievements
from .personality import personality
from .topic_classifier import classify


def _date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    # Convert timezone-aware timestamps (e.g. UTC +00:00) into the user's local timezone
    # so active dates, 24h peak hours, and late-night ratios match local wall-clock time.
    if dt.tzinfo is not None:
        return dt.astimezone()
    return dt


def build_analytics(
    sessions: Iterable[dict[str, Any]],
    last_scanned_at: str = "",
    scan_states: Iterable[dict[str, Any]] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Core analytics engine built directly from event-level SQLite session summaries."""
    rows = list(sessions)
    if start_date or end_date:
        filtered = []
        for r in rows:
            ts = str(r.get("created_at") or r.get("updated_at") or "")
            dt = _date(ts)
            day = dt.date().isoformat() if dt else (ts[:10] if len(ts) >= 10 else "")
            if start_date and day and day < start_date:
                continue
            if end_date and day and day > end_date:
                continue
            if (start_date or end_date) and not day:
                continue
            filtered.append(r)
        rows = filtered

    active_dates: set[str] = set()
    sessions_by_agent: Counter[str] = Counter()
    messages_by_agent: Counter[str] = Counter()
    tokens_by_agent: Counter[str] = Counter()
    input_tokens_by_agent: Counter[str] = Counter()
    output_tokens_by_agent: Counter[str] = Counter()
    cached_tokens_by_agent: Counter[str] = Counter()
    reasoning_tokens_by_agent: Counter[str] = Counter()
    tools_by_agent: Counter[str] = Counter()
    exact_sessions_by_agent: Counter[str] = Counter()
    models_by_agent: dict[str, Counter[str]] = defaultdict(Counter)
    status_counts: Counter[str] = Counter()

    total_messages = 0
    total_tokens = 0
    total_input_tokens = 0
    total_output_tokens = 0
    total_cached_tokens = 0
    total_reasoning_tokens = 0
    total_tool_calls = 0

    for row in rows:
        agent = str(row.get("source_agent") or "Other / Generic")
        msg_cnt = int(row.get("message_count") or 0)
        in_tok = int(row.get("input_tokens") or 0)
        out_tok = int(row.get("output_tokens") or 0)
        cached_tok = int(row.get("cached_input_tokens") or 0)
        reason_tok = int(row.get("reasoning_tokens") or 0)
        tot_tok = int(row.get("total_tokens") or (in_tok + out_tok))
        tc_cnt = int(row.get("tool_call_count", row.get("tool_calls", 0)) or 0)
        model = str(row.get("model") or "Unknown")
        status = str(row.get("parse_status") or "parsed")

        sessions_by_agent[agent] += 1
        messages_by_agent[agent] += msg_cnt
        tokens_by_agent[agent] += tot_tok
        input_tokens_by_agent[agent] += in_tok
        output_tokens_by_agent[agent] += out_tok
        cached_tokens_by_agent[agent] += cached_tok
        reasoning_tokens_by_agent[agent] += reason_tok
        tools_by_agent[agent] += tc_cnt
        if row.get("accuracy_level") == "exact" or row.get("token_is_exact"):
            exact_sessions_by_agent[agent] += 1
        if model and model != "Unknown":
            models_by_agent[agent][model] += 1
        status_counts[status] += 1

        total_messages += msg_cnt
        total_tokens += tot_tok
        total_input_tokens += in_tok
        total_output_tokens += out_tok
        total_cached_tokens += cached_tok
        total_reasoning_tokens += reason_tok
        total_tool_calls += tc_cnt

        dt = _date(str(row.get("created_at") or "")) or _date(str(row.get("updated_at") or ""))
        if dt:
            active_dates.add(dt.date().isoformat())

    agent_comparison: list[dict[str, Any]] = []
    for agent, sess_cnt in sessions_by_agent.most_common():
        top_models = [m for m, _ in models_by_agent[agent].most_common(3)]
        agent_comparison.append(
            {
                "agent": agent,
                "session_count": sess_cnt,
                "message_count": messages_by_agent[agent],
                "input_tokens": input_tokens_by_agent[agent],
                "output_tokens": output_tokens_by_agent[agent],
                "cached_input_tokens": cached_tokens_by_agent[agent],
                "reasoning_tokens": reasoning_tokens_by_agent[agent],
                "total_tokens": tokens_by_agent[agent],
                "tool_call_count": tools_by_agent[agent],
                "exact_token_sessions": exact_sessions_by_agent[agent],
                "top_models": top_models,
            }
        )

    scan_status_counts: Counter[str] = Counter()
    for st in (scan_states or []):
        scan_status_counts[str(st.get("status") or "unknown")] += 1

    return {
        "session_count": len(rows),
        "conversation_count": len(rows),
        "message_count": total_messages,
        "active_days": len(active_dates),
        "agent_count": len(sessions_by_agent),
        "total_tokens": total_tokens,
        "input_tokens": total_input_tokens,
        "output_tokens": total_output_tokens,
        "cached_input_tokens": total_cached_tokens,
        "reasoning_tokens": total_reasoning_tokens,
        "tool_call_count": total_tool_calls,
        "last_scanned_at": last_scanned_at,
        "agents": dict(sessions_by_agent),
        "messages_by_agent": dict(messages_by_agent),
        "tokens_by_agent": dict(tokens_by_agent),
        "tools_by_agent": dict(tools_by_agent),
        "agent_comparison": agent_comparison,
        "session_status_counts": dict(status_counts),
        "scan_status_counts": dict(scan_status_counts),
        "start_date": start_date or "",
        "end_date": end_date or "",
    }


def build_report(conversations: Iterable[dict], year: int | None = None) -> dict:
    """Backward-compatible report builder preserved for existing callers and legacy card modules."""
    rows = list(conversations)
    if year:
        filtered = [
            r
            for r in rows
            if (_date(r.get("created_at", "")) or _date(r.get("updated_at", "")))
            and (_date(r.get("created_at", "")) or _date(r.get("updated_at", ""))).year == year
        ]
        rows = filtered or rows
    agents = Counter(r.get("source_agent", "Other / Generic") for r in rows)
    tokens = Counter()
    monthly = Counter()
    weekdays = Counter()
    hours = Counter()
    topic_counts = Counter()
    agent_topics: dict[str, Counter] = defaultdict(Counter)
    dates = Counter()
    total_tokens = 0
    total_messages = 0
    total_tool_calls = 0
    late_night = 0
    max_tokens = 0
    max_tokens_agent = ""
    max_messages_session = 0
    latest_night_min = -1
    latest_night_time = ""
    longest_title = ""
    first: tuple[datetime, str] | None = None
    for row in rows:
        token = int(row.get("total_tokens", 0) or 0)
        msg_c = int(row.get("message_count", 0) or 0)
        total_tokens += token
        total_messages += msg_c
        total_tool_calls += int(row.get("tool_calls", row.get("tool_call_count", 0)) or 0)
        agent = row.get("source_agent", "Other / Generic")
        if token >= max_tokens:
            max_tokens = token
            max_tokens_agent = agent
        if msg_c > max_messages_session:
            max_messages_session = msg_c
        if len(row.get("title", "")) > len(longest_title):
            longest_title = row.get("title", "")
        tokens[agent] += token
        dt = _date(row.get("created_at", "")) or _date(row.get("updated_at", ""))
        if dt:
            monthly[dt.strftime("%Y-%m")] += 1
            weekdays[dt.strftime("%A")] += 1
            hours[dt.hour] += 1
            dates[dt.date().isoformat()] += 1
            if dt.hour < 6:
                late_night += 1
                mins = dt.hour * 60 + dt.minute
                if mins > latest_night_min:
                    latest_night_min = mins
                    latest_night_time = dt.strftime("%H:%M")
            if first is None or dt < first[0]:
                first = (dt, agent)
        topic, _ = classify(f"{row.get('title', '')}\n{row.get('input_text', '')[:2000]}")
        topic_counts[topic] += 1
        agent_topics[agent][topic] += 1
    active_dates = sorted(dates)
    longest_streak = 0
    current = 0
    previous = None
    for item in active_dates:
        day = datetime.fromisoformat(item).date()
        if previous and (day - previous).days == 1:
            current += 1
        else:
            current = 1
        longest_streak = max(longest_streak, current)
        previous = day
    summary = {
        "year": year or datetime.now().year,
        "agent_count": len(agents),
        "conversation_count": len(rows),
        "session_count": len(rows),
        "message_count": total_messages,
        "tool_call_count": total_tool_calls,
        "total_tokens": total_tokens,
        "active_days": len(dates),
        "top_agent": agents.most_common(1)[0][0] if agents else "暂无",
        "top_agent_count": agents.most_common(1)[0][1] if agents else 0,
        "agents": dict(agents),
        "tokens_by_agent": dict(tokens),
        "monthly": dict(sorted(monthly.items())),
        "daily_counts": dict(sorted(dates.items())),
        "weekdays": dict(weekdays),
        "hours": dict(sorted(hours.items())),
        "topics": dict(topic_counts),
        "agent_topics": {k: dict(v) for k, v in agent_topics.items()},
        "late_night_count": late_night,
        "late_night_ratio": late_night / len(rows) if rows else 0,
        "max_tokens": max_tokens,
        "max_tokens_agent": max_tokens_agent,
        "max_messages_session": max_messages_session,
        "latest_night_time": latest_night_time,
        "max_daily_conversations": max(dates.values(), default=0),
        "longest_streak": longest_streak,
        "busiest_date": dates.most_common(1)[0][0] if dates else "暂无",
        "longest_title": longest_title,
        "first_agent": first[1] if first else "",
        "project_count": sum(1 for r in rows if r.get("project_name")),
    }
    summary["topic_count"] = len(topic_counts)
    summary["personality"] = personality(summary)
    summary["achievements"] = achievements(summary)
    summary["headline"] = (
        f"{summary['personality']}，在 {summary['active_days']} 个活跃日里与 "
        f"{summary['agent_count']} 个 Agent 一起完成了 {summary['conversation_count']} 次思考。"
    )
    return summary
