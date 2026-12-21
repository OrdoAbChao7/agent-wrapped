from __future__ import annotations

import os
import sys
from pathlib import Path


def _existing(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        try:
            key = str(path.expanduser().resolve()).lower()
        except OSError:
            continue
        if key not in seen and path.exists() and path.is_dir():
            seen.add(key)
            result.append(path)
    return result


def known_agent_paths() -> list[Path]:
    home = Path.home()
    paths = [home / ".config", home / ".local" / "share", home / ".cache"]
    if sys.platform.startswith("win"):
        appdata = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        app_names = (
            "ChatGPT", "OpenAI", "Claude", "Anthropic", "Cursor", "Windsurf",
            "Cline", "Roo-Code", "Roo", "OpenCode", "Kimi", "Doubao",
            "Qwen", "DeepSeek", "Google",
        )
        paths = [base / name for base in (appdata, local) for name in app_names]
        paths.extend([
            appdata / "Code" / "User",
            local / "Code" / "User",
            appdata / "Cursor" / "User",
            local / "Cursor" / "User",
            appdata / "Windsurf" / "User",
            local / "Windsurf" / "User",
        ])
    elif sys.platform == "darwin":
        paths = [home / "Library" / "Application Support", home / "Library" / "Logs", home / "Library" / "Caches"]
    # Broad workspaces such as Documents and Projects are added only after
    # explicit user confirmation from the discovery page.
    paths.extend([home / ".cursor", home / ".claude", home / ".gemini", home / ".config" / "Code"])
    return _existing(paths)


AGENT_HINTS: dict[str, tuple[str, ...]] = {
    "ChatGPT": ("chatgpt", "openai"), "Claude": ("claude", "anthropic"), "Gemini": ("gemini", "google"),
    "Cursor": ("cursor",), "Windsurf": ("windsurf", "codeium"), "Cline": ("cline",), "Roo Code": ("roo",),
    "VS Code Copilot": ("copilot", "github"), "OpenCode": ("opencode",), "Kimi": ("kimi", "moonshot"),
    "豆包": ("doubao", "bytedance"), "通义千问": ("qwen", "tongyi"), "DeepSeek": ("deepseek",),
}
