from __future__ import annotations

from .base import AdapterResult, BaseAdapter


class PlaceholderAdapter(BaseAdapter):
    def __init__(self, agent_name: str):
        self.agent_name = agent_name

    def can_handle(self, path, preview=None) -> bool:
        return False

    def parse(self, path) -> AdapterResult:
        return AdapterResult(status="unparsed", error="该 Agent 的本地格式待适配，已安全跳过")
