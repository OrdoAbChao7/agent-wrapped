from __future__ import annotations

import os
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from .file_filter import IGNORED_COMPONENTS, looks_like_agent_file, is_supported_file
from .known_paths import AGENT_HINTS, known_agent_paths


@dataclass
class DiscoveredSource:
    agent_name: str
    directory: str
    file_count: int = 0
    parseable_count: int = 0
    latest_mtime: str = ""
    needs_confirmation: bool = True
    skipped: bool = False
    files: list[str] | None = None
    unparsed: list[dict] | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class DiscoveryScanner:
    def __init__(self, custom_paths: Iterable[str | Path] | None = None, excluded: Iterable[str | Path] | None = None):
        self.custom_paths = [Path(p).expanduser() for p in (custom_paths or [])]
        self.excluded = {str(Path(p).expanduser()).lower() for p in (excluded or [])}

    def _agent_for_path(self, path: Path) -> str:
        text = str(path).lower()
        for agent, hints in AGENT_HINTS.items():
            if any(hint in text for hint in hints):
                return agent
        return "Other / Generic"

    def _safe_files(self, root: Path, limit: int = 5000) -> list[Path]:
        result: list[Path] = []
        try:
            for current, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d.lower() not in IGNORED_COMPONENTS]
                if str(Path(current)).lower() in self.excluded:
                    dirs[:] = []
                    continue
                for name in files:
                    path = Path(current) / name
                    if looks_like_agent_file(path):
                        result.append(path)
                        if len(result) >= limit:
                            return result
        except (OSError, PermissionError):
            return result
        return result

    def discover(self, progress: Callable[[str], None] | None = None) -> list[DiscoveredSource]:
        roots = self.custom_paths if self.custom_paths else known_agent_paths()
        grouped: dict[tuple[str, str], list[Path]] = {}
        for root in roots:
            if progress:
                progress(f"正在检查 {root}")
            if not root.exists() or not root.is_dir():
                continue
            for file in self._safe_files(root):
                agent = self._agent_for_path(file)
                grouped.setdefault((agent, str(root)), []).append(file)
        result: list[DiscoveredSource] = []
        for (agent, directory), files in sorted(grouped.items(), key=lambda item: (item[0][0], item[0][1])):
            latest = max((f.stat().st_mtime for f in files if f.exists()), default=0)
            result.append(DiscoveredSource(
                agent_name=agent, directory=directory, file_count=len(files),
                parseable_count=sum(1 for f in files if is_supported_file(f)),
                latest_mtime=datetime.fromtimestamp(latest, timezone.utc).isoformat() if latest else "",
                files=[str(f) for f in files], unparsed=[]
            ))
        return result
