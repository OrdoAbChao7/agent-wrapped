from __future__ import annotations

from pathlib import Path

SUPPORTED_EXTENSIONS = {".json", ".jsonl", ".sqlite", ".sqlite3", ".db", ".md", ".markdown", ".txt", ".log"}
SENSITIVE_PARTS = {"password", "passwd", "credential", "credentials", "secret", "apikey", "api_key", "token", "cookie", "cookies", "ssh", "private_key", ".env"}
DISCOVERY_HINTS = ("chat", "conversation", "session", "history", "transcript", "message", "messages", "logs", "copilot", "cursor", "claude", "gemini", "openai", "agent")
IGNORED_COMPONENTS = {"skills", "references", "shared-references", "templates", "node_modules", ".git", "venv", ".venv", "cache", "temp"}


def is_sensitive(path: Path) -> bool:
    parts = {part.lower() for part in path.parts}
    name = path.name.lower()
    return any(part in SENSITIVE_PARTS or any(marker in part for marker in SENSITIVE_PARTS) for part in parts | {name})


def looks_like_agent_file(path: Path) -> bool:
    if is_sensitive(path) or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return False
    if any(part.lower() in IGNORED_COMPONENTS for part in path.parts):
        return False
    lowered = str(path).lower()
    return any(hint in lowered for hint in DISCOVERY_HINTS)


def is_supported_file(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS and not is_sensitive(path)
