from __future__ import annotations

from pathlib import Path

from .antigravity import AntigravityAdapter
from .base import AdapterResult, BaseAdapter, DetectionResult
from .chatgpt import ChatGPTAdapter
from .claude_code import ClaudeCodeAdapter
from .codex_cli import CodexCLIAdapter
from .copilot import GitHubCopilotAdapter
from .cursor import CursorAdapter
from .gemini_cli import GeminiCLIAdapter
from .generic_json import GenericJSONAdapter
from .opencode import OpenCodeAdapter
from .pi_agent import PiAgentAdapter
from .placeholders import PENDING_PLATFORM_SPECS, PlaceholderAdapter, pending_platform_adapters
from .standard_jsonl import StandardHarnessAdapter

# Kept for backward compatibility with existing references
PLATFORM_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Claude Code", ("claude", "anthropic")),
    ("Codex CLI", ("codex",)),
    ("Gemini CLI", ("gemini",)),
    ("Cursor", ("cursor",)),
    ("GitHub Copilot", ("copilot", "chatsessions")),
    ("Windsurf", ("windsurf", "codeium")),
    ("Cline", ("cline",)),
    ("Roo Code", ("roo",)),
    ("OpenCode", ("opencode",)),
    ("Antigravity", ("antigravity",)),
    ("Pi Agent", (".pi", "pi-agent")),
    ("Kimi", ("kimi", "moonshot")),
    ("豆包", ("doubao", "bytedance")),
    ("通义千问", ("qwen", "tongyi")),
    ("DeepSeek", ("deepseek",)),
)


class PlatformJSONAdapter(GenericJSONAdapter):
    """Legacy generic platform JSON adapter kept for backward compatibility; not used for auto-claiming platforms."""

    supported = False

    def __init__(self, agent_name: str, hints: tuple[str, ...]):
        self.agent_name = agent_name
        self.adapter_name = f"legacy_{agent_name.lower().replace(' ', '_')}"
        self.hints = hints

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        base = super().detect(path, preview)
        if base.matched and any(hint in str(path).lower() for hint in self.hints):
            return DetectionResult(True, self.agent_name, 0.5, "legacy path+json match", base.file_format)
        return DetectionResult(False, self.agent_name, 0.0, "未匹配")

    def parse(self, path: Path) -> AdapterResult:
        result = super().parse(path)
        for session in result.sessions:
            session.source_agent = self.agent_name
        for conversation in result.conversations:
            conversation.source_agent = self.agent_name
        return result


def real_adapters() -> list[BaseAdapter]:
    """Phase 1 verified adapters (only adapters backed by real format parsing and fixtures)."""
    return [
        ClaudeCodeAdapter(),
        CodexCLIAdapter(),
        CursorAdapter(),
        GitHubCopilotAdapter(),
        OpenCodeAdapter(),
        AntigravityAdapter(),
        PiAgentAdapter(),
        StandardHarnessAdapter(),
        ChatGPTAdapter(),
    ]


def platform_adapters() -> list[BaseAdapter]:
    """All real adapters plus pending-verification adapters."""
    return [*real_adapters(), GeminiCLIAdapter()]


def placeholder_adapters() -> list[PlaceholderAdapter]:
    return pending_platform_adapters()
