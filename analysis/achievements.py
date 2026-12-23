from __future__ import annotations


def achievements(summary: dict) -> list[str]:
    badges: list[str] = []
    if summary.get("agent_count", 0) >= 10:
        badges.append("驾驭 10 个以上智能体平台")
    if summary.get("longest_streak", 0) >= 30:
        badges.append(f"最长连续协作 {summary['longest_streak']} 天不间断")
    elif summary.get("active_days", 0) >= 30:
        badges.append(f"全年累计活跃 {summary['active_days']} 个工作日")
    if summary.get("max_daily_conversations", 0) >= 50:
        badges.append(f"单日最高并发对话 {summary['max_daily_conversations']} 次")
    if summary.get("max_tokens", 0) >= 100_000:
        badges.append("单次深度会话突破十万 Token")
    if summary.get("topics", {}).get("编程", 0) > 0:
        badges.append("编程与工程任务占比最高")
    if summary.get("late_night_count", 0) > 0:
        badges.append("深夜专注灵感记录者")
    if summary.get("project_count", 0) > 0:
        badges.append("跨项目深度协作归档")
    if summary.get("longest_title"):
        badges.append("保留完整长会话主题档案")
    if summary.get("first_agent"):
        badges.append(f"年度首位协作搭档 · {summary['first_agent']}")
    return badges or ["完成第一次本地扫描"]
