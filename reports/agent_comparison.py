def agent_comparison(summary):
    return sorted(summary.get("agents", {}).items(), key=lambda item: item[1], reverse=True)
