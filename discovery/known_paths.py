from __future__ import annotations

from pathlib import Path

from adapters.registry import all_agent_adapters, supported_adapters
from discovery.file_filter import is_sensitive, is_too_broad_root


def _existing_safe(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        try:
            expanded = path.expanduser()
            if expanded.is_symlink() or is_sensitive(expanded) or is_too_broad_root(expanded):
                continue
            if not expanded.exists() or not expanded.is_dir():
                continue
            key = str(expanded.resolve()).lower()
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            result.append(expanded)
    return result


def known_agent_paths(include_pending: bool = True) -> list[Path]:
    """Return existing, scoped Agent data directories only (never the entire home directory)."""
    adapters = all_agent_adapters() if include_pending else supported_adapters()
    paths: list[Path] = []
    for adapter in adapters:
        paths.extend(adapter.data_dirs())
    return _existing_safe(paths)


def known_agent_dir_map(include_pending: bool = True) -> list[tuple[str, str, bool, Path]]:
    """Return list of (agent_name, adapter_name, supported, directory) for existing directories."""
    adapters = all_agent_adapters() if include_pending else supported_adapters()
    seen: set[tuple[str, str]] = set()
    items: list[tuple[str, str, bool, Path]] = []
    for adapter in adapters:
        for directory in _existing_safe(adapter.data_dirs()):
            key = (adapter.agent_name, str(directory.resolve()).lower())
            if key not in seen:
                seen.add(key)
                items.append((adapter.agent_name, adapter.adapter_name, adapter.supported, directory))
    return items


AGENT_HINTS: dict[str, tuple[str, ...]] = {
    "Claude Code": ("claude", "anthropic"),
    "Codex CLI": ("codex",),
    "Gemini CLI": ("gemini",),
    "Cursor": ("cursor",),
    "GitHub Copilot": ("copilot", "chatsessions"),
    "ChatGPT": ("chatgpt", "openai", "conversations.json"),
    "Windsurf": ("windsurf", "codeium"),
    "Cline": ("cline",),
    "Roo Code": ("roo",),
    "OpenCode": ("opencode",),
    "Antigravity": ("antigravity",),
    "Pi Agent": (".pi", "pi-agent"),
    "Custom Harness": ("agent-wrapped", "harness"),
    "Kimi": ("kimi", "moonshot"),
    "豆包": ("doubao", "bytedance"),
    "通义千问": ("qwen", "tongyi"),
    "DeepSeek": ("deepseek",),
}
