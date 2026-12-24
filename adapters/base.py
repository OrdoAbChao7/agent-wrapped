from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from analysis.tokenizer import estimate_tokens


@dataclass
class DetectionResult:
    matched: bool
    agent_name: str
    confidence: float = 0.0
    reason: str = ""
    file_format: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Session:
    source_agent: str
    session_id: str
    title: str = "Untitled session"
    project_name: str = ""
    project_path: str = ""
    source_file: str = ""
    created_at: str = ""
    updated_at: str = ""
    model: str = "Unknown"
    parser_version: str = "2.0.0"
    parse_status: str = "parsed"
    parse_error: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Message:
    session_id: str
    sequence: int
    role: str
    content: str
    timestamp: str = ""
    model: str = ""
    message_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Usage:
    session_id: str
    message_id: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cache_creation_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    accuracy_level: str = "estimated"  # exact | partial | estimated

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ToolCall:
    session_id: str
    timestamp: str = ""
    tool_name: str = ""
    input_summary: str = ""
    output_summary: str = ""
    success: bool | None = None
    call_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NormalizedEvents:
    messages: list[Message] = field(default_factory=list)
    usages: list[Usage] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    session_updates: dict[str, Any] = field(default_factory=dict)


@dataclass
class Conversation:
    """Aggregated conversation model kept for backward compatibility and reporting."""

    source_agent: str
    source_file: str
    conversation_id: str
    title: str = "Untitled conversation"
    created_at: str = ""
    updated_at: str = ""
    model: str = "Unknown"
    message_count: int = 0
    user_message_count: int = 0
    assistant_message_count: int = 0
    input_text: str = ""
    output_text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    token_is_exact: bool = False
    project_name: str = ""
    tool_calls: int = 0
    code_blocks: int = 0
    attachment_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AdapterResult:
    sessions: list[Session] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)
    usages: list[Usage] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    conversations: list[Conversation] = field(default_factory=list)
    error: str = ""
    status: str = "parsed"  # parsed | partial | unparsed | error
    warnings: list[str] = field(default_factory=list)
    adapter_name: str = ""
    parser_version: str = ""

    def __post_init__(self) -> None:
        if self.sessions and not self.conversations:
            self.conversations = self.build_conversations()
        elif self.conversations and not self.sessions:
            self._populate_events_from_conversations()

    def build_conversations(self) -> list[Conversation]:
        msgs_by_session: dict[str, list[Message]] = {}
        for msg in self.messages:
            msgs_by_session.setdefault(msg.session_id, []).append(msg)
        usages_by_session: dict[str, list[Usage]] = {}
        for usage in self.usages:
            usages_by_session.setdefault(usage.session_id, []).append(usage)
        tools_by_session: dict[str, list[ToolCall]] = {}
        for tc in self.tool_calls:
            tools_by_session.setdefault(tc.session_id, []).append(tc)

        conversations: list[Conversation] = []
        for session in self.sessions:
            s_msgs = sorted(msgs_by_session.get(session.session_id, []), key=lambda m: m.sequence)
            s_usages = usages_by_session.get(session.session_id, [])
            s_tools = tools_by_session.get(session.session_id, [])

            input_parts = [m.content for m in s_msgs if m.role == "user" and m.content]
            output_parts = [m.content for m in s_msgs if m.role in {"assistant", "tool"} and m.content]
            input_text = "\n".join(input_parts)
            output_text = "\n".join(output_parts)

            in_tok = sum(u.input_tokens for u in s_usages)
            out_tok = sum(u.output_tokens for u in s_usages)
            cached_tok = sum(u.cached_input_tokens for u in s_usages)
            cache_create_tok = sum(u.cache_creation_tokens for u in s_usages)
            reason_tok = sum(u.reasoning_tokens for u in s_usages)
            tot_tok = sum(u.total_tokens for u in s_usages)
            exact = bool(s_usages) and any(u.accuracy_level == "exact" for u in s_usages)
            accuracy = "exact" if exact else ("partial" if any(u.accuracy_level == "partial" for u in s_usages) else "estimated")

            if not s_usages and (input_text or output_text):
                in_tok = estimate_tokens(input_text)
                out_tok = estimate_tokens(output_text)
                tot_tok = in_tok + out_tok
                exact = False
                accuracy = "estimated"

            meta = dict(session.metadata)
            meta.update(
                {
                    "project_path": session.project_path,
                    "parser_version": session.parser_version,
                    "accuracy_level": accuracy,
                    "token_method": "source_usage" if exact else "local_estimate",
                    "cached_input_tokens": cached_tok,
                    "cache_creation_tokens": cache_create_tok,
                    "reasoning_tokens": reason_tok,
                }
            )
            conversations.append(
                Conversation(
                    source_agent=session.source_agent,
                    source_file=session.source_file,
                    conversation_id=session.session_id,
                    title=session.title or "Untitled session",
                    created_at=session.created_at,
                    updated_at=session.updated_at or session.created_at,
                    model=session.model or "Unknown",
                    message_count=len(s_msgs),
                    user_message_count=sum(1 for m in s_msgs if m.role == "user"),
                    assistant_message_count=sum(1 for m in s_msgs if m.role == "assistant"),
                    input_text=input_text,
                    output_text=output_text,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    total_tokens=tot_tok,
                    token_is_exact=exact,
                    project_name=session.project_name,
                    tool_calls=len(s_tools),
                    code_blocks=BaseAdapter.count_code(input_text + "\n" + output_text),
                    attachment_count=int(session.metadata.get("attachment_count", 0) or 0),
                    metadata=meta,
                )
            )
        return conversations

    def _populate_events_from_conversations(self) -> None:
        for conv in self.conversations:
            self.sessions.append(
                Session(
                    source_agent=conv.source_agent,
                    session_id=conv.conversation_id,
                    title=conv.title,
                    project_name=conv.project_name,
                    project_path=str(conv.metadata.get("project_path", "")),
                    source_file=conv.source_file,
                    created_at=conv.created_at,
                    updated_at=conv.updated_at or conv.created_at,
                    model=conv.model,
                    parser_version=self.parser_version or "1.0.0",
                    parse_status=self.status,
                    parse_error=self.error,
                    metadata=dict(conv.metadata),
                )
            )
            seq = 0
            if conv.input_text:
                seq += 1
                self.messages.append(
                    Message(
                        session_id=conv.conversation_id,
                        sequence=seq,
                        role="user",
                        content=conv.input_text,
                        timestamp=conv.created_at,
                        model=conv.model,
                    )
                )
            if conv.output_text:
                seq += 1
                self.messages.append(
                    Message(
                        session_id=conv.conversation_id,
                        sequence=seq,
                        role="assistant",
                        content=conv.output_text,
                        timestamp=conv.updated_at or conv.created_at,
                        model=conv.model,
                    )
                )
            if conv.total_tokens or conv.input_tokens or conv.output_tokens:
                self.usages.append(
                    Usage(
                        session_id=conv.conversation_id,
                        message_id="session_total",
                        input_tokens=conv.input_tokens,
                        output_tokens=conv.output_tokens,
                        total_tokens=conv.total_tokens or (conv.input_tokens + conv.output_tokens),
                        accuracy_level="exact" if conv.token_is_exact else "estimated",
                    )
                )


class BaseAdapter:
    agent_name: str = "Other / Generic"
    adapter_name: str = "generic"
    parser_version: str = "2.0.0"
    supported: bool = False

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        raise NotImplementedError

    def can_handle(self, path: Path | str, preview: bytes | None = None) -> bool:
        return self.detect(Path(path), preview).matched

    def data_dirs(self) -> list[Path]:
        return []

    def is_available(self) -> bool:
        for directory in self.data_dirs():
            try:
                if directory.exists() and directory.is_dir():
                    return True
            except OSError:
                continue
        return False

    def scan(
        self,
        progress_callback: Callable[[str], None] | None = None,
        excluded: set[str] | None = None,
    ) -> list[Path]:
        from discovery.file_filter import is_safe_scan_target, is_sensitive, is_within_root

        excluded_norm = {str(Path(p).expanduser()).lower() for p in (excluded or set())}
        results: list[Path] = []
        seen: set[str] = set()
        for root in self.data_dirs():
            if not root.exists() or not root.is_dir():
                continue
            if str(root).lower() in excluded_norm:
                continue
            if progress_callback:
                progress_callback(f"[{self.agent_name}] 扫描 {root}")
            for candidate in self._iter_candidate_files(root, excluded_norm):
                try:
                    if candidate.is_symlink() or is_sensitive(candidate):
                        continue
                    if not is_safe_scan_target(candidate) or not is_within_root(candidate, root):
                        continue
                    key = str(candidate.resolve()).lower()
                    if key in seen:
                        continue
                    detection = self.detect(candidate)
                    if detection.matched:
                        seen.add(key)
                        results.append(candidate)
                except OSError:
                    continue
        return results

    def _iter_candidate_files(self, root: Path, excluded_norm: set[str]) -> list[Path]:
        return []

    def parse(self, path: Path) -> AdapterResult:
        raise NotImplementedError

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        return NormalizedEvents()

    @staticmethod
    def read_preview(path: Path, preview: bytes | None = None, max_bytes: int = 8192) -> bytes:
        if preview is not None:
            return preview[:max_bytes]
        try:
            with path.open("rb") as handle:
                return handle.read(max_bytes)
        except OSError:
            return b""

    @staticmethod
    def iter_head_json_objects(
        path: Path,
        preview: bytes | None = None,
        max_lines: int = 25,
        max_scan_bytes: int = 2 * 1024 * 1024,
    ) -> list[dict[str, Any]]:
        """Parse up to `max_lines` leading JSON objects from a JSONL file.

        Uses the in-memory `preview` first for speed; if a long first line (>32KB)
        was truncated in `preview` and yielded zero complete objects, safely streams
        up to `max_scan_bytes` from `path` so real sessions with large initial lines
        (e.g. Codex session_meta, Claude file-history-snapshot, Copilot kind:0) are
        never missed.
        """
        import json

        raw_preview = BaseAdapter.read_preview(path, preview, max_bytes=32768)
        objs: list[dict[str, Any]] = []
        if raw_preview:
            for line in raw_preview.decode("utf-8", errors="ignore").splitlines()[:max_lines]:
                s = line.strip()
                if not s:
                    continue
                try:
                    item = json.loads(s)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    objs.append(item)
            if objs:
                return objs

        # Fallback: first line may exceed 32KB preview buffer -> stream bounded lines from disk
        if not path.exists() or not path.is_file():
            return objs
        try:
            bytes_read = 0
            with path.open("rb") as fh:
                for _ in range(max_lines):
                    raw_line = fh.readline(max_scan_bytes - bytes_read)
                    if not raw_line:
                        break
                    bytes_read += len(raw_line)
                    s = raw_line.decode("utf-8", errors="ignore").strip()
                    if s:
                        try:
                            item = json.loads(s)
                        except json.JSONDecodeError:
                            item = None
                        if isinstance(item, dict):
                            objs.append(item)
                    if bytes_read >= max_scan_bytes:
                        break
        except OSError:
            pass
        return objs

    @staticmethod
    def iso_from(value: Any) -> str:
        if value is None or value == "":
            return ""
        if isinstance(value, (int, float)):
            if value <= 0:
                return ""
            if value > 10_000_000_000:
                value = value / 1000.0
            try:
                return datetime.fromtimestamp(value, timezone.utc).isoformat()
            except (ValueError, OSError, OverflowError):
                return ""
        text = str(value).strip()
        if not text:
            return ""
        if text.isdigit():
            try:
                return BaseAdapter.iso_from(int(text))
            except ValueError:
                return ""
        return text.replace("Z", "+00:00")

    @staticmethod
    def count_code(text: str) -> int:
        return text.count("```") // 2

    @staticmethod
    def safe_text(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        return str(value)

    @staticmethod
    def summarize_value(value: Any, limit: int = 240) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            text = value.strip()
        else:
            try:
                import json

                text = json.dumps(value, ensure_ascii=False)
            except (TypeError, ValueError):
                text = str(value)
        text = " ".join(text.split())
        if len(text) > limit:
            return text[: limit - 1] + "…"
        return text

    @staticmethod
    def project_name_from_path(project_path: str) -> str:
        if not project_path:
            return ""
        cleaned = project_path.strip().rstrip("/\\")
        if not cleaned:
            return ""
        parts = [p for p in cleaned.replace("\\", "/").split("/") if p]
        return parts[-1] if parts else ""
