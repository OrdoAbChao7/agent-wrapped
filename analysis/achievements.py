from __future__ import annotations


def achievements(summary: dict) -> list[str]:
    badges: list[str] = []
    if summary.get("agent_count", 0) >= 10:
        badges.append("使用过 10 个 Agent")
    if summary.get("active_days", 0) >= 30:
        badges.append("连续使用 30 天")
    if summary.get("max_daily_conversations", 0) >= 50:
        badges.append("单日对话超过 50 次")
    if summary.get("max_tokens", 0) >= 100_000:
        badges.append("单次对话超过 10 万 Token")
    if summary.get("topics", {}).get("编程", 0) > 0:
        badges.append("代码类对话最多")
    if summary.get("late_night_count", 0) > 0:
        badges.append("深夜使用者")
    if summary.get("project_count", 0) > 0:
        badges.append("项目协作")
    if summary.get("longest_title"):
        badges.append("最长对话记录")
    if summary.get("first_agent"):
        badges.append(f"第一个使用的 Agent · {summary['first_agent']}")
    return badges or ["完成第一次本地扫描"]
