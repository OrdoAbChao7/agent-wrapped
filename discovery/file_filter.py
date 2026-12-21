from __future__ import annotations

import os
from pathlib import Path

SUPPORTED_EXTENSIONS = {
    ".json",
    ".jsonl",
    ".zst",
    ".vscdb",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".zip",
    ".md",
    ".markdown",
    ".txt",
    ".log",
}

SENSITIVE_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".kdbx",
    ".jks",
    ".ppk",
    ".keystore",
    ".ovpn",
    ".crt",
}

# Directory names that must NEVER be descended into (privacy & safety boundary)
SENSITIVE_DIRS = {
    ".ssh",
    "ssh",
    ".gnupg",
    "gnupg",
    ".aws",
    ".kube",
    ".secrets",
    "secrets",
    "keychains",
    "credentials",
    # Browser cookie / cache / profile dirs
    "cookies",
    "network",
    "local storage",
    "session storage",
    "indexeddb",
    "webstorage",
    "gpuCache".lower(),
    "code cache",
    "dawnwebgpucache",
    "dawngraphitecache",
    "chrome",
    "google chrome",
    "chromium",
    "edge",
    "microsoft edge",
    "bravesoftware",
    "firefox",
    "mozilla",
    "opera",
    "safari",
    # Password managers
    "1password",
    "bitwarden",
    "keepass",
    "keepassxc",
    "lastpass",
    "dashlane",
    "enpass",
    "nordpass",
    "proton pass",
    "roboform",
    "vault",
}

# Substring markers checked purely on path segments / file names (never reading file contents)
SENSITIVE_MARKERS = (
    "password",
    "passwd",
    "credential",
    "credentials",
    "secret",
    "apikey",
    "api_key",
    "api-key",
    "token",
    "cookie",
    "cookies",
    "private_key",
    "privatekey",
    "private-key",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "known_hosts",
    "authorized_keys",
    "keychain",
    "keystore",
    "login data",
    "web data",
    "local state",
    "auth.json",
    "auth_token",
    ".env",
)

IGNORED_COMPONENTS = {
    "skills",
    "references",
    "shared-references",
    "templates",
    "node_modules",
    ".git",
    "venv",
    ".venv",
    "__pycache__",
    "cache",
    "caches",
    "cacheddata",
    "cachedextensions",
    "temp",
    "tmp",
    "crashpad",
    "logs",
    "blob_storage",
    "extensions",
    "bin",
    "dist",
    "build",
}

DISCOVERY_HINTS = (
    "chat",
    "chatsessions",
    "conversation",
    "conversations",
    "session",
    "sessions",
    "rollout",
    "history",
    "transcript",
    "message",
    "messages",
    "claude",
    "codex",
    "cursor",
    "copilot",
    "gemini",
    "chatgpt",
    "openai",
    "state.vscdb",
    "projects",
)


def is_sensitive(path: Path) -> bool:
    """Strictly path- and filename-based privacy check. Never reads file contents."""
    suffix = path.suffix.lower()
    if suffix in SENSITIVE_EXTENSIONS:
        return True
    lowered_parts = [part.lower() for part in path.parts]
    name = path.name.lower()

    # Exact sensitive directory match
    for part in lowered_parts:
        if part in SENSITIVE_DIRS:
            return True

    # Special case: allow known safe filenames like token_usage_fixture.jsonl only if not a credential file?
    # No: rule explicitly says skip files containing token, secret, credential, password, private_key!
    for part in lowered_parts:
        if any(marker in part for marker in SENSITIVE_MARKERS):
            return True
    if any(marker in name for marker in SENSITIVE_MARKERS):
        return True
    return False


def is_ignored_dir(dir_name: str) -> bool:
    low = dir_name.lower()
    if low in IGNORED_COMPONENTS or low in SENSITIVE_DIRS:
        return True
    return any(marker in low for marker in SENSITIVE_MARKERS)


def is_within_root(path: Path, root: Path) -> bool:
    """Prevent symlinks or junctions from escaping the approved scan root."""
    try:
        resolved_root = root.resolve(strict=True)
        resolved_path = path.resolve(strict=True)
        resolved_path.relative_to(resolved_root)
        return True
    except (OSError, ValueError):
        return False


def is_safe_scan_target(path: Path) -> bool:
    """Check that path is a regular non-symlink, non-sensitive file."""
    try:
        if path.is_symlink():
            return False
        if not path.is_file():
            return False
    except OSError:
        return False
    return not is_sensitive(path)


def is_too_broad_root(path: Path) -> bool:
    """Prevent accidental scanning of the entire user home directory or filesystem root."""
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        return True
    home = Path.home().resolve()
    if resolved == home:
        return True
    if resolved.parent == resolved:  # Filesystem root e.g. C:\ or /
        return True
    # Also guard AppData / AppData/Roaming / AppData/Local directly
    for env_key in ("APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        env_val = os.environ.get(env_key)
        if env_val:
            try:
                if resolved == Path(env_val).resolve():
                    return True
            except OSError:
                pass
    return False


def looks_like_agent_file(path: Path) -> bool:
    if is_sensitive(path):
        return False
    name_low = path.name.lower()
    if name_low.endswith(".backup") or name_low.endswith(".bak") or name_low.endswith("-wal") or name_low.endswith("-shm"):
        return False
    # Allow .jsonl.zst specifically
    suffix = path.suffix.lower()
    if name_low.endswith(".jsonl.zst"):
        pass
    elif suffix not in SUPPORTED_EXTENSIONS:
        return False
    if any(part.lower() in IGNORED_COMPONENTS for part in path.parts[:-1]):
        return False
    lowered = str(path).lower()
    return any(hint in lowered for hint in DISCOVERY_HINTS)


def is_supported_file(path: Path) -> bool:
    if is_sensitive(path):
        return False
    name_low = path.name.lower()
    if name_low.endswith(".jsonl.zst"):
        return True
    return path.suffix.lower() in SUPPORTED_EXTENSIONS
