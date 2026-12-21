from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any


@dataclass
class Conversation:
    source_agent: str
    source_file: str
    conversation_id: str
    title: str = "Untitled conversation"
    created_at: str = ""
    updated_at: str = ""
    model: str = "Unknown"
    message_count: int = 0
    user_message_count: int = 0
    assistant_message_count: int = 0
    input_text: str = ""
    output_text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    token_is_exact: bool = False
    project_name: str = ""
    tool_calls: int = 0
    code_blocks: int = 0
    attachment_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AdapterResult:
    conversations: list[Conversation] = field(default_factory=list)
    error: str = ""
    status: str = "parsed"


class BaseAdapter:
    agent_name = "Other / Generic"

    def can_handle(self, path, preview=None) -> bool:
        raise NotImplementedError

    def parse(self, path) -> AdapterResult:
        raise NotImplementedError

    @staticmethod
    def iso_from(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, (int, float)):
            if value > 10_000_000_000:
                value = value / 1000
            try:
                return datetime.fromtimestamp(value, timezone.utc).isoformat()
            except (ValueError, OSError, OverflowError):
                return ""
        return str(value).strip().replace("Z", "+00:00")

    @staticmethod
    def count_code(text: str) -> int:
        return text.count(chr(96) * 3) // 2

    @staticmethod
    def safe_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        return str(value)
