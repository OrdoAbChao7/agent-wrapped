from __future__ import annotations

from pathlib import Path

from .base import AdapterResult
from .generic_json import GenericJSONAdapter
from .placeholders import PlaceholderAdapter


PLATFORM_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Claude", ("claude", "anthropic")),
    ("Gemini", ("gemini", "google")),
    ("Cursor", ("cursor",)),
    ("Windsurf", ("windsurf", "codeium")),
    ("Cline", ("cline",)),
    ("Roo Code", ("roo",)),
    ("VS Code Copilot", ("copilot", "github")),
    ("OpenCode", ("opencode",)),
    ("Kimi", ("kimi", "moonshot")),
    ("豆包", ("doubao", "bytedance")),
    ("通义千问", ("qwen", "tongyi")),
    ("DeepSeek", ("deepseek",)),
)


class PlatformJSONAdapter(GenericJSONAdapter):
    def __init__(self, agent_name: str, hints: tuple[str, ...]):
        self.agent_name = agent_name
        self.hints = hints

    def can_handle(self, path: Path, preview: bytes | None = None) -> bool:
        return super().can_handle(path, preview) and any(hint in str(path).lower() for hint in self.hints)

    def parse(self, path: Path) -> AdapterResult:
        result = super().parse(path)
        for conversation in result.conversations:
            conversation.source_agent = self.agent_name
        return result


def platform_adapters() -> list[PlatformJSONAdapter]:
    return [PlatformJSONAdapter(agent_name, hints) for agent_name, hints in PLATFORM_SPECS]


def placeholder_adapters() -> list[PlaceholderAdapter]:
    return [PlaceholderAdapter(agent_name) for agent_name, _ in PLATFORM_SPECS]
