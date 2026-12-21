from __future__ import annotations


def personality(summary: dict) -> str:
    agents = summary.get("agent_count", 0)
    active_days = summary.get("active_days", 0)
    code = summary.get("topics", {}).get("编程", 0)
    late = summary.get("late_night_ratio", 0)
    longest = summary.get("max_tokens", 0)
    if agents >= 4:
        return "多 Agent 指挥官"
    if late >= 0.3 and active_days >= 10:
        return "深夜研究员"
    if code >= max(3, summary.get("conversation_count", 0) * 0.35):
        return "代码修复师"
    if longest >= 100_000:
        return "论文攻坚者"
    if summary.get("conversation_count", 0) >= 50:
        return "AI 重度用户"
    if summary.get("topic_count", 0) >= 5:
        return "全栈构建者"
    return "灵感捕手"
