from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_root() -> Path:
    """Return project/resource root, supporting both source checkouts and PyInstaller bundles."""
    frozen_base = getattr(sys, "_MEIPASS", None)
    if frozen_base:
        return Path(frozen_base)
    return Path(__file__).resolve().parents[1]


def user_data_dir(app_name: str = "AgentWrapped") -> Path:
    """Return a writable, OS-standard per-user data directory."""
    home = Path.home()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        return base / app_name
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / app_name
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else (home / ".local" / "share")
    return base / "agent-wrapped"


def default_db_path(explicit: str | Path | None = None) -> Path:
    """Resolve the SQLite index path safely across dev checkouts and packaged installs.

    Priority:
      1. Explicit `--db` / `db_path` argument
      2. `AGENT_WRAPPED_DB` environment variable
      3. Existing writable `agent_wrapped.db` in source checkout root (backward compatibility)
      4. OS-standard per-user data directory (always writable even if app is installed read-only)
    """
    if explicit:
        path = Path(explicit).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    env_db = os.environ.get("AGENT_WRAPPED_DB", "").strip()
    if env_db:
        path = Path(env_db).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    if not getattr(sys, "frozen", False):
        local_dev_db = resource_root() / "agent_wrapped.db"
        if local_dev_db.exists() and os.access(local_dev_db.parent, os.W_OK):
            return local_dev_db

    data_dir = user_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "agent_wrapped.db"
