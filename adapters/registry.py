from __future__ import annotations

from pathlib import Path

from .antigravity import AntigravityAdapter
from .base import BaseAdapter, DetectionResult
from .chatgpt import ChatGPTAdapter
from .claude_code import ClaudeCodeAdapter
from .codex_cli import CodexCLIAdapter
from .copilot import GitHubCopilotAdapter
from .cursor import CursorAdapter
from .gemini_cli import GeminiCLIAdapter
from .generic_json import GenericJSONAdapter
from .markdown_adapter import MarkdownAdapter
from .opencode import OpenCodeAdapter
from .pi_agent import PiAgentAdapter
from .placeholders import PlaceholderAdapter, pending_platform_adapters
from .sqlite_adapter import SQLiteAdapter
from .standard_jsonl import StandardHarnessAdapter


def supported_adapters() -> list[BaseAdapter]:
    """Only adapters backed by real, tested format parsers."""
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


def pending_adapters() -> list[BaseAdapter]:
    """Adapters awaiting real sample verification or format implementation."""
    return [GeminiCLIAdapter(), *pending_platform_adapters()]


def all_agent_adapters() -> list[BaseAdapter]:
    return [*supported_adapters(), *pending_adapters()]


def default_adapters() -> list[BaseAdapter]:
    """Default production adapters used during automatic discovery and parsing.

    Unknown formats are intentionally NOT misclassified by generic fallback;
    they are recorded as unparsed (pending adaptation).
    """
    return [*supported_adapters(), GeminiCLIAdapter()]


def fallback_adapters() -> list[BaseAdapter]:
    return [GenericJSONAdapter(), MarkdownAdapter(), SQLiteAdapter()]


def detect_adapter(
    path: Path,
    adapters: list[BaseAdapter] | None = None,
    preview: bytes | None = None,
) -> tuple[BaseAdapter | None, DetectionResult]:
    """Select the highest-confidence matching adapter using content/structure inspection."""
    candidates = adapters if adapters is not None else default_adapters()
    best_adapter: BaseAdapter | None = None
    best_result = DetectionResult(False, "Unknown", 0.0, "未知格式，已记录为待适配")

    if preview is None and path.is_file() and not path.name.lower().endswith(".zst"):
        try:
            with path.open("rb") as fh:
                preview = fh.read(32768)
        except OSError:
            preview = b""

    for adapter in candidates:
        try:
            res = adapter.detect(path, preview=preview)
        except Exception:
            continue
        if res.matched and res.confidence > best_result.confidence:
            best_adapter = adapter
            best_result = res
    return best_adapter, best_result
