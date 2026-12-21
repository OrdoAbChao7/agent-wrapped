from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Iterable

from .achievements import achievements
from .personality import personality
from .topic_classifier import classify


def _date(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def build_report(conversations: Iterable[dict], year: int | None = None) -> dict:
    rows = list(conversations)
    if year:
        filtered = [r for r in rows if (_date(r.get("created_at", "")) or _date(r.get("updated_at", ""))) and (_date(r.get("created_at", "")) or _date(r.get("updated_at", ""))).year == year]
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
    late_night = 0
    max_tokens = 0
    longest_title = ""
    first: tuple[datetime, str] | None = None
    for row in rows:
        token = int(row.get("total_tokens", 0) or 0)
        total_tokens += token
        max_tokens = max(max_tokens, token)
        if len(row.get("title", "")) > len(longest_title):
            longest_title = row.get("title", "")
        agent = row.get("source_agent", "Other / Generic")
        tokens[agent] += token
        dt = _date(row.get("created_at", "")) or _date(row.get("updated_at", ""))
        if dt:
            monthly[dt.strftime("%Y-%m")] += 1
            weekdays[dt.strftime("%A")] += 1
            hours[dt.hour] += 1
            dates[dt.date().isoformat()] += 1
            if dt.hour < 6:
                late_night += 1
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
        "agent_count": len(agents), "conversation_count": len(rows), "total_tokens": total_tokens,
        "active_days": len(dates), "top_agent": agents.most_common(1)[0][0] if agents else "暂无",
        "top_agent_count": agents.most_common(1)[0][1] if agents else 0,
        "agents": dict(agents), "tokens_by_agent": dict(tokens), "monthly": dict(sorted(monthly.items())),
        "weekdays": dict(weekdays), "hours": dict(sorted(hours.items())), "topics": dict(topic_counts),
        "agent_topics": {k: dict(v) for k, v in agent_topics.items()}, "late_night_count": late_night,
        "late_night_ratio": late_night / len(rows) if rows else 0, "max_tokens": max_tokens,
        "max_daily_conversations": max(dates.values(), default=0), "longest_streak": longest_streak,
        "busiest_date": dates.most_common(1)[0][0] if dates else "暂无", "longest_title": longest_title,
        "first_agent": first[1] if first else "", "project_count": sum(1 for r in rows if r.get("project_name")),
    }
    summary["topic_count"] = len(topic_counts)
    summary["personality"] = personality(summary)
    summary["achievements"] = achievements(summary)
    summary["headline"] = f"{summary['personality']}，在 {summary['active_days']} 个活跃日里与 {summary['agent_count']} 个 Agent 一起完成了 {summary['conversation_count']} 次思考。"
    return summary
