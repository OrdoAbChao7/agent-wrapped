from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

from adapters.base import AdapterResult, BaseAdapter
from adapters.registry import all_agent_adapters, default_adapters, detect_adapter
from storage.database import Database
from .file_filter import (
    is_ignored_dir,
    is_safe_scan_target,
    is_sensitive,
    is_supported_file,
    is_too_broad_root,
    is_within_root,
    looks_like_agent_file,
)
from .known_paths import known_agent_dir_map


@dataclass
class DiscoveredSource:
    agent_name: str
    directory: str
    file_count: int = 0
    parseable_count: int = 0
    latest_mtime: str = ""
    needs_confirmation: bool = True
    skipped: bool = False
    supported: bool = True
    adapter_name: str = ""
    files: list[str] = field(default_factory=list)
    unparsed: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ScanSummary:
    scanned_dirs: list[str] = field(default_factory=list)
    total_files: int = 0
    parsed_files: int = 0
    partial_files: int = 0
    skipped_unchanged: int = 0
    unparsed_files: int = 0
    error_files: int = 0
    deleted_files: int = 0
    sessions_saved: int = 0
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class DiscoveryScanner:
    def __init__(
        self,
        custom_paths: Iterable[str | Path] | None = None,
        excluded: Iterable[str | Path] | None = None,
        adapters: list[BaseAdapter] | None = None,
    ):
        self.custom_paths = [Path(p).expanduser() for p in (custom_paths or [])]
        self.excluded = self._normalize_excluded(excluded or [])
        self.adapters = adapters if adapters is not None else default_adapters()

    @staticmethod
    def _normalize_excluded(excluded: Iterable[str | Path]) -> set[str]:
        result: set[str] = set()
        for item in excluded:
            try:
                p = Path(item).expanduser()
                result.add(str(p).lower())
                if p.exists():
                    result.add(str(p.resolve()).lower())
            except OSError:
                result.add(str(item).lower())
        return result

    def _is_excluded(self, path: Path) -> bool:
        raw = str(path).lower()
        if raw in self.excluded:
            return True
        try:
            resolved = str(path.resolve()).lower()
        except OSError:
            return False
        for ex in self.excluded:
            if resolved == ex or resolved.startswith(ex.rstrip("\\/") + os.sep):
                return True
        return False

    def _safe_walk_files(self, root: Path, limit: int = 10000) -> list[Path]:
        primary: list[Path] = []
        secondary: list[Path] = []
        primary_exts = {".jsonl", ".zst", ".vscdb", ".sqlite", ".sqlite3", ".db", ".json", ".zip"}
        if is_sensitive(root) or root.is_symlink() or is_too_broad_root(root):
            return primary
        try:
            for current, dirs, files in os.walk(root, followlinks=False):
                current_path = Path(current)
                if self._is_excluded(current_path) or is_sensitive(current_path):
                    dirs[:] = []
                    continue
                cur_name_low = current_path.name.lower()
                kept_dirs: list[str] = []
                for d in dirs:
                    child = current_path / d
                    if child.is_symlink() or self._is_excluded(child):
                        continue
                    # Preserve encoded project slugs under Claude Code `projects/` or Pi Agent `sessions/`
                    d_low = d.lower()
                    is_slug = (
                        cur_name_low == "projects"
                        and (d_low.startswith("-") or (len(d_low) >= 3 and d_low[0].isalpha() and d_low[1:3] == "--"))
                    ) or (
                        cur_name_low == "sessions" and d_low.startswith("--") and d_low.endswith("--") and len(d_low) > 4
                    )
                    if not is_slug and is_ignored_dir(d):
                        continue
                    kept_dirs.append(d)
                dirs[:] = kept_dirs
                for name in files:
                    candidate = current_path / name
                    if not is_safe_scan_target(candidate):
                        continue
                    if not is_within_root(candidate, root):
                        continue
                    if self._is_excluded(candidate):
                        continue
                    low_name = name.lower()
                    if low_name.endswith(".jsonl.zst") or candidate.suffix.lower() in primary_exts:
                        primary.append(candidate)
                        if len(primary) >= limit:
                            return primary
                    elif len(secondary) < limit and (is_supported_file(candidate) or looks_like_agent_file(candidate)):
                        secondary.append(candidate)
        except (OSError, PermissionError):
            pass
        remaining = max(0, limit - len(primary))
        return primary + secondary[:remaining]

    def discover(self, progress: Callable[[str], None] | None = None) -> list[DiscoveredSource]:
        sources: list[DiscoveredSource] = []

        if self.custom_paths:
            for root in self.custom_paths:
                if progress:
                    progress(f"正在检查自定义路径 {root}")
                if not root.exists():
                    continue
                if root.is_file():
                    if is_safe_scan_target(root) and not self._is_excluded(root):
                        adapter, det = detect_adapter(root, self.adapters)
                        agent_name = adapter.agent_name if adapter else "待适配 / 未知格式"
                        sources.append(
                            DiscoveredSource(
                                agent_name=agent_name,
                                directory=str(root.parent),
                                file_count=1,
                                parseable_count=1 if (adapter and adapter.supported) else 0,
                                latest_mtime=datetime.fromtimestamp(root.stat().st_mtime, timezone.utc).isoformat(),
                                supported=bool(adapter and adapter.supported),
                                adapter_name=adapter.adapter_name if adapter else "",
                                files=[str(root)],
                            )
                        )
                    continue

                if is_too_broad_root(root):
                    if progress:
                        progress(f"安全跳过过宽目录（不扫描整个用户目录或磁盘根目录）: {root}")
                    continue

                files = self._safe_walk_files(root)
                parseable = 0
                detected_agents: set[str] = set()
                for f in files:
                    adapter, _ = detect_adapter(f, self.adapters)
                    if adapter and adapter.supported:
                        parseable += 1
                        detected_agents.add(adapter.agent_name)
                latest = max((f.stat().st_mtime for f in files if f.exists()), default=0)
                label = ", ".join(sorted(detected_agents)) if detected_agents else "自定义目录"
                sources.append(
                    DiscoveredSource(
                        agent_name=label,
                        directory=str(root),
                        file_count=len(files),
                        parseable_count=parseable,
                        latest_mtime=datetime.fromtimestamp(latest, timezone.utc).isoformat() if latest else "",
                        supported=parseable > 0,
                        adapter_name="custom",
                        files=[str(f) for f in files],
                    )
                )
            return sources

        # Auto-discovery from known scoped Agent data directories
        adapter_by_name = {a.adapter_name: a for a in all_agent_adapters()}
        for agent_name, adapter_name, is_supported, directory in known_agent_dir_map(include_pending=True):
            if self._is_excluded(directory):
                continue
            if progress:
                progress(f"正在检查 [{agent_name}] {directory}")
            adapter = adapter_by_name.get(adapter_name)
            files: list[Path] = []
            if adapter is not None and adapter.supported:
                try:
                    raw_candidates = adapter._iter_candidate_files(directory, self.excluded)
                    for cand in raw_candidates:
                        if is_safe_scan_target(cand) and is_within_root(cand, directory) and not self._is_excluded(cand):
                            files.append(cand)
                except OSError:
                    files = []
            else:
                files = self._safe_walk_files(directory, limit=200)

            if not files and not is_supported:
                # Still surface existing pending platform directory with 0 parseable count so user sees it
                pass
            latest = max((f.stat().st_mtime for f in files if f.exists()), default=0)
            sources.append(
                DiscoveredSource(
                    agent_name=agent_name,
                    directory=str(directory),
                    file_count=len(files),
                    parseable_count=len(files) if is_supported else 0,
                    latest_mtime=datetime.fromtimestamp(latest, timezone.utc).isoformat() if latest else "",
                    needs_confirmation=True,
                    skipped=not is_supported,
                    supported=is_supported,
                    adapter_name=adapter_name,
                    files=[str(f) for f in files],
                )
            )
        return sources


class ScanPipeline:
    """Incremental scan runner that coordinates adapters, privacy guards, and SQLite persistence."""

    def __init__(
        self,
        db: Database,
        adapters: list[BaseAdapter] | None = None,
        excluded: Iterable[str | Path] | None = None,
    ):
        self.db = db
        self.adapters = adapters if adapters is not None else default_adapters()
        self.excluded = DiscoveryScanner._normalize_excluded(excluded or [])

    def scan_file(
        self,
        path: Path,
        force: bool = False,
        fallback_agent_hint: str = "",
    ) -> tuple[str, AdapterResult | None]:
        """Scan and incrementally persist a single file. Returns (outcome, result)."""
        if not path.exists() or not is_safe_scan_target(path):
            return "skipped", None

        adapter, detection = detect_adapter(path, self.adapters)
        if adapter is None:
            reason = (
                f"检测到 {fallback_agent_hint} 目录文件，但格式未匹配已知适配器（已记录待适配）"
                if fallback_agent_hint
                else detection.reason or "未知格式，已记录为待适配"
            )
            changed, sha = self.db.needs_rescan(path, adapter_name="unparsed", parser_version="0")
            if not force and not changed:
                return "unchanged", None
            self.db.record_scan(
                source_file=path,
                status="unparsed",
                error=reason,
                adapter_name="unparsed",
                parser_version="0",
                sha256=sha,
            )
            return "unparsed", AdapterResult(status="unparsed", error=reason)

        changed, sha = self.db.needs_rescan(
            path,
            adapter_name=adapter.adapter_name,
            parser_version=adapter.parser_version,
        )
        if not force and not changed:
            return "unchanged", None

        try:
            result = adapter.parse(path)
        except Exception as exc:  # Never let a single file crash the scan
            result = AdapterResult(
                status="error",
                error=f"适配器 {adapter.adapter_name} 运行异常: {exc}",
                adapter_name=adapter.adapter_name,
                parser_version=adapter.parser_version,
            )

        self.db.save_adapter_result(
            source_file=path,
            result=result,
            adapter_name=adapter.adapter_name,
            parser_version=adapter.parser_version,
            sha256=sha,
        )
        return result.status, result

    def scan_sources(
        self,
        sources: Iterable[DiscoveredSource],
        force: bool = False,
        progress: Callable[[str], None] | None = None,
        stop_event: object | None = None,
    ) -> ScanSummary:
        summary = ScanSummary()
        active_sources = [s for s in sources if not s.skipped]
        summary.scanned_dirs = sorted({s.directory for s in active_sources})

        seen_files: list[Path] = []
        file_entries: list[tuple[Path, str]] = []
        for src in active_sources:
            root_path = Path(src.directory)
            for fname in src.files:
                fpath = Path(fname)
                if root_path.exists() and root_path.is_dir() and not is_within_root(fpath, root_path):
                    continue
                if is_sensitive(fpath) or fpath.is_symlink():
                    continue
                file_entries.append((fpath, src.agent_name))

        # Deduplicate files across overlapping sources
        unique_entries: list[tuple[Path, str]] = []
        seen_keys: set[str] = set()
        for fpath, hint in file_entries:
            try:
                key = str(fpath.resolve()).lower()
            except OSError:
                continue
            if key not in seen_keys:
                seen_keys.add(key)
                unique_entries.append((fpath, hint))

        summary.total_files = len(unique_entries)
        for idx, (fpath, hint) in enumerate(unique_entries, start=1):
            if stop_event is not None and getattr(stop_event, "is_set", lambda: False)():
                if progress:
                    progress("扫描已暂停，已完成部分已安全保存到本地 SQLite。")
                break
            seen_files.append(fpath)
            if progress:
                progress(f"[{idx}/{summary.total_files}] {fpath.name}")

            outcome, res = self.scan_file(fpath, force=force, fallback_agent_hint=hint)
            if outcome == "unchanged":
                summary.skipped_unchanged += 1
            elif outcome == "parsed":
                summary.parsed_files += 1
                summary.sessions_saved += len(res.sessions) if res else 0
            elif outcome == "partial":
                summary.partial_files += 1
                summary.sessions_saved += len(res.sessions) if res else 0
                if res and res.error:
                    summary.errors.append(f"{fpath.name}: {res.error}")
            elif outcome == "unparsed":
                summary.unparsed_files += 1
                if res and res.error:
                    summary.errors.append(f"{fpath.name}: {res.error}")
            elif outcome == "error":
                summary.error_files += 1
                if res and res.error:
                    summary.errors.append(f"{fpath.name}: {res.error}")

        # Mark previously scanned files that were deleted from disk as stale/deleted
        if not (stop_event is not None and getattr(stop_event, "is_set", lambda: False)()):
            summary.deleted_files = self.db.mark_missing_files_stale(summary.scanned_dirs, seen_files)
            self.db.set_setting("last_scan_dirs", summary.scanned_dirs)
            self.db.set_setting("last_scan_at", datetime.now(timezone.utc).isoformat())

        return summary
