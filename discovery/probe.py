from __future__ import annotations

import io
import json
import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from adapters.registry import default_adapters, detect_adapter
from discovery.file_filter import is_safe_scan_target, is_sensitive, is_too_broad_root

SQLITE_HEADER = b"SQLite format 3\x00"
TOKEN_KEY_HINTS = ("token", "usage", "cache", "reason", "prompt", "completion", "cost")

PENDING_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Cline", ("cline", "saoudrizwan.claude-dev", "api_conversation_history")),
    ("Roo Code", ("roo", "rooveterinaryinc")),
    ("Windsurf", ("windsurf", "codeium")),
    ("Gemini CLI", (".gemini", "tmp", "chats")),
    ("Trae CN", ("trae", "modulardata")),
    ("OpenHarness", ("openharness", "harness")),
    ("Zed", ("zed", "threads.db")),
    ("Qoder", ("qoder",)),
)


@dataclass
class ProbeReport:
    file_name: str
    file_size: int
    file_kind: str  # jsonl | jsonl_zst | json | sqlite | zip | unknown | blocked
    matched_adapter: str | None = None
    matched_agent: str | None = None
    confidence: float = 0.0
    detection_reason: str = ""
    top_level_keys: list[str] = field(default_factory=list)
    record_types: list[str] = field(default_factory=list)
    usage_keys: list[str] = field(default_factory=list)
    sqlite_tables: dict[str, list[str]] = field(default_factory=dict)
    suggested_framework: str = ""
    recommendation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _collect_usage_keys(obj: Any, out: set[str], depth: int = 0) -> None:
    """Recursively collect ONLY key names related to token usage (never values or text)."""
    if depth > 4:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k)
            kl = ks.lower()
            if any(h in kl for h in TOKEN_KEY_HINTS):
                out.add(ks)
            if isinstance(v, (dict, list)):
                _collect_usage_keys(v, out, depth + 1)
    elif isinstance(obj, list):
        for item in obj[:5]:
            if isinstance(item, dict):
                _collect_usage_keys(item, out, depth + 1)


def _guess_pending_framework(path: Path, keys: set[str], tables: set[str]) -> str:
    haystack = " ".join([str(path).lower(), *(k.lower() for k in keys), *(t.lower() for t in tables)])
    for name, markers in PENDING_HINTS:
        if any(m in haystack for m in markers):
            return name
    return ""


def _open_sqlite_readonly(path: Path) -> sqlite3.Connection:
    uri = path.resolve().as_uri()
    try:
        con = sqlite3.connect(f"{uri}?mode=ro", uri=True, timeout=2.0)
        con.execute("PRAGMA query_only = ON")
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        return con
    except sqlite3.OperationalError:
        con = sqlite3.connect(f"{uri}?mode=ro&immutable=1", uri=True, timeout=2.0)
        con.execute("PRAGMA query_only = ON")
        return con


def probe_file(path: Path) -> ProbeReport:
    """Inspect a file's structural schema in strict read-only, privacy-safe mode.

    NEVER outputs message contents, prompts, file values, or sensitive files.
    """
    if not path.exists() or not path.is_file():
        return ProbeReport(
            file_name=path.name,
            file_size=0,
            file_kind="unknown",
            recommendation="文件不存在或不是普通文件。",
        )
    if is_sensitive(path) or not is_safe_scan_target(path):
        return ProbeReport(
            file_name=path.name,
            file_size=0,
            file_kind="blocked",
            recommendation="已按隐私安全边界拦截（敏感路径或符号链接），不会读取任何内容。",
        )

    size = path.stat().st_size
    adapter, det = detect_adapter(path, default_adapters())
    matched_adapter = adapter.adapter_name if adapter else None
    matched_agent = det.agent_name if (adapter and det.matched) else None

    low = path.name.lower()
    top_keys: set[str] = set()
    rec_types: set[str] = set()
    usage_keys: set[str] = set()
    sqlite_tables: dict[str, list[str]] = {}
    file_kind = "unknown"

    try:
        with path.open("rb") as fh:
            head = fh.read(32)
    except OSError as exc:
        return ProbeReport(
            file_name=path.name,
            file_size=size,
            file_kind="unknown",
            recommendation=f"只读打开失败: {exc}",
        )

    if head.startswith(SQLITE_HEADER) or path.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".vscdb"}:
        file_kind = "sqlite"
        if head.startswith(SQLITE_HEADER):
            con: sqlite3.Connection | None = None
            try:
                con = _open_sqlite_readonly(path)
                tbls = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                for t in tbls[:20]:
                    cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")').fetchall()]
                    sqlite_tables[t] = cols[:25]
                    for c in cols:
                        if any(h in c.lower() for h in TOKEN_KEY_HINTS):
                            usage_keys.add(f"{t}.{c}")
            except sqlite3.Error:
                pass
            finally:
                if con is not None:
                    con.close()
        else:
            return ProbeReport(
                file_name=path.name,
                file_size=size,
                file_kind="sqlite_encrypted_or_non_sqlite",
                matched_adapter=matched_adapter,
                matched_agent=matched_agent,
                confidence=det.confidence if adapter else 0.0,
                detection_reason=det.reason,
                suggested_framework=_guess_pending_framework(path, top_keys, set()),
                recommendation="该文件虽带 .db/.sqlite 后缀但不含明文 SQLite 文件头（可能为加密库或私有二进制），按安全边界跳过。",
            )
    elif low.endswith(".jsonl.zst"):
        file_kind = "jsonl_zst"
        try:
            import zstandard as zstd

            with path.open("rb") as raw_fh:
                with zstd.ZstdDecompressor().stream_reader(raw_fh) as reader:
                    stream = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
                    for _ in range(40):
                        line = stream.readline()
                        if not line:
                            break
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(obj, dict):
                            top_keys.update(str(k) for k in obj.keys())
                            for tk in ("type", "kind", "event"):
                                if isinstance(obj.get(tk), str):
                                    rec_types.add(obj[tk][:40])
                            _collect_usage_keys(obj, usage_keys)
        except Exception:
            pass
    elif path.suffix.lower() == ".jsonl":
        file_kind = "jsonl"
        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for idx, line in enumerate(fh):
                    if idx >= 40:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(obj, dict):
                        top_keys.update(str(k) for k in obj.keys())
                        for tk in ("type", "kind", "event"):
                            if isinstance(obj.get(tk), str):
                                rec_types.add(obj[tk][:40])
                        _collect_usage_keys(obj, usage_keys)
        except OSError:
            pass
    elif path.suffix.lower() == ".json":
        file_kind = "json"
        try:
            raw_txt = path.read_bytes()[:262144].decode("utf-8", errors="ignore")
            obj = json.loads(raw_txt)
            if isinstance(obj, dict):
                top_keys.update(str(k) for k in obj.keys())
                _collect_usage_keys(obj, usage_keys)
            elif isinstance(obj, list) and obj and isinstance(obj[0], dict):
                top_keys.update(str(k) for k in obj[0].keys())
                _collect_usage_keys(obj[0], usage_keys)
        except (OSError, json.JSONDecodeError):
            pass
    elif path.suffix.lower() == ".zip":
        file_kind = "zip"

    suggested = _guess_pending_framework(path, top_keys, set(sqlite_tables.keys()))
    if matched_adapter and adapter and adapter.supported:
        rec = f"已被正式适配器 `{matched_adapter}` ({matched_agent}, 置信度 {det.confidence:.2f}) 准确识别，可直接扫描。"
    elif suggested:
        rec = (
            f"疑似未适配框架 `{suggested}`。若为你自建 Harness，建议输出 `agent-wrapped/v1` 标准 JSONL；"
            "若为热门框架，可基于上方结构签名新增专属适配器与脱敏 fixture。"
        )
    else:
        rec = (
            "未命中任何已知适配器（已安全保持 unparsed，避免误报）。"
            "若为自建 Agent/Harness，推荐按 `agent-wrapped/v1` 标准协议写入 `~/.agent-wrapped/logs/*.jsonl`。"
        )

    return ProbeReport(
        file_name=path.name,
        file_size=size,
        file_kind=file_kind,
        matched_adapter=matched_adapter,
        matched_agent=matched_agent,
        confidence=round(det.confidence, 3) if adapter else 0.0,
        detection_reason=det.reason,
        top_level_keys=sorted(top_keys)[:30],
        record_types=sorted(rec_types)[:20],
        usage_keys=sorted(usage_keys)[:25],
        sqlite_tables=sqlite_tables,
        suggested_framework=suggested,
        recommendation=rec,
    )


def probe_target(target: Path, limit: int = 20) -> list[ProbeReport]:
    """Probe a single file or up to `limit` safe candidate files under a scoped directory."""
    if target.is_file():
        return [probe_file(target)]
    if not target.exists() or not target.is_dir() or is_too_broad_root(target) or is_sensitive(target):
        return []
    reports: list[ProbeReport] = []
    for cand in sorted(target.rglob("*")):
        if len(reports) >= limit:
            break
        if not cand.is_file() or cand.is_symlink():
            continue
        if cand.suffix.lower() not in {".jsonl", ".json", ".zst", ".db", ".sqlite", ".sqlite3", ".vscdb", ".zip"}:
            continue
        if not is_safe_scan_target(cand):
            continue
        reports.append(probe_file(cand))
    return reports
