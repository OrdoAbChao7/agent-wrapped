from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from analysis.tokenizer import estimate_tokens
from .base import (
    AdapterResult,
    BaseAdapter,
    DetectionResult,
    Message,
    NormalizedEvents,
    Session,
    ToolCall,
    Usage,
)

STANDARD_SCHEMA_ID = "agent-wrapped/v1"


class StandardHarnessAdapter(BaseAdapter):
    """Open standard JSONL adapter (`agent-wrapped/v1`) for custom-built Agents and Harnesses.

    Any custom agent or harness can emit read-only JSONL logs following this minimal contract
    and be accurately discovered, parsed, deduplicated, and rendered into Wrapped cards without
    modifying Agent Wrapped's source code:

        {"schema":"agent-wrapped/v1","type":"session","agent":"MyHarness","session_id":"s1","title":"Build","project_path":"/repo","model":"gpt-5","timestamp":"2026-08-01T10:00:00Z"}
        {"schema":"agent-wrapped/v1","type":"message","session_id":"s1","role":"user","content":"Fix bug","timestamp":"2026-08-01T10:00:01Z"}
        {"schema":"agent-wrapped/v1","type":"usage","session_id":"s1","message_id":"req-1","input_tokens":1200,"cached_input_tokens":800,"output_tokens":150,"reasoning_tokens":20,"total_tokens":2150,"accuracy_level":"exact"}
        {"schema":"agent-wrapped/v1","type":"tool_call","session_id":"s1","tool_name":"shell","input_summary":"pytest","output_summary":"ok","success":true,"timestamp":"2026-08-01T10:00:03Z"}

    Alternatively, a compact `turn` record may combine `role`/`content`, `usage`, and `tool_calls`
    on a single line.
    """

    agent_name = "Custom Harness"
    adapter_name = "standard_v1"
    parser_version = "1.0.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        dirs: list[Path] = []
        env_dir = os.environ.get("AGENT_WRAPPED_LOGS_DIR", "").strip()
        if env_dir:
            dirs.append(Path(env_dir).expanduser())
        dirs.append(Path.home() / ".agent-wrapped" / "logs")
        return dirs

    def _iter_candidate_files(self, root: Path, excluded_norm: set[str]) -> list[Path]:
        from discovery.file_filter import is_ignored_dir

        candidates: list[Path] = []
        for current, dirs, files in os.walk(root, followlinks=False):
            current_path = Path(current)
            if str(current_path).lower() in excluded_norm:
                dirs[:] = []
                continue
            dirs[:] = [
                d
                for d in dirs
                if not is_ignored_dir(d) and not (current_path / d).is_symlink()
            ]
            for name in files:
                if name.lower().endswith(".jsonl"):
                    candidates.append(current_path / name)
        return candidates

    @staticmethod
    def _is_v1_record(obj: Any) -> bool:
        if not isinstance(obj, dict):
            return False
        schema = str(obj.get("schema") or obj.get("schema_version") or "").strip().lower()
        return schema == STANDARD_SCHEMA_ID

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        if path.suffix.lower() != ".jsonl":
            return DetectionResult(False, self.agent_name, 0.0, "非 JSONL 文件")

        head = self.read_preview(path, preview, max_bytes=32768).decode("utf-8", errors="ignore")
        hits = 0
        detected_agent = self.agent_name
        for line in head.splitlines()[:25]:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if self._is_v1_record(obj):
                hits += 1
                if obj.get("agent") or obj.get("source_agent"):
                    detected_agent = str(obj.get("agent") or obj.get("source_agent")).strip() or self.agent_name

        if hits >= 1:
            return DetectionResult(
                matched=True,
                agent_name=detected_agent,
                confidence=0.99,
                reason=f"命中标准协议 {STANDARD_SCHEMA_ID} ({detected_agent}, {hits} 条记录)",
                file_format="standard_v1_jsonl",
            )
        return DetectionResult(False, self.agent_name, 0.0, f"未声明 {STANDARD_SCHEMA_ID} 协议")

    @staticmethod
    def _parse_usage_dict(session_id: str, message_id: str, u: dict[str, Any]) -> Usage | None:
        try:
            in_t = int(u.get("input_tokens") or u.get("input") or 0)
            out_t = int(u.get("output_tokens") or u.get("output") or 0)
            cache_r = int(u.get("cached_input_tokens") or u.get("cache_read_tokens") or u.get("cache_read") or 0)
            cache_w = int(u.get("cache_creation_tokens") or u.get("cache_write_tokens") or u.get("cache_write") or 0)
            reason_t = int(u.get("reasoning_tokens") or u.get("reasoning") or 0)
            explicit_total = int(u.get("total_tokens") or u.get("total") or 0)
            total_t = explicit_total if explicit_total > 0 else (in_t + out_t + cache_r + cache_w)
            if total_t <= 0:
                return None
            acc = str(u.get("accuracy_level") or "exact").lower()
            if acc not in {"exact", "estimated"}:
                acc = "exact"
            return Usage(
                session_id=session_id,
                message_id=message_id,
                input_tokens=in_t,
                output_tokens=out_t,
                cached_input_tokens=cache_r,
                cache_creation_tokens=cache_w,
                reasoning_tokens=reason_t,
                total_tokens=total_t,
                accuracy_level=acc,
            )
        except (TypeError, ValueError):
            return None

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        default_sid = str(context.get("default_session_id") or "")
        seq = int(context.get("sequence", 1))
        rtype = str(raw_record.get("type") or raw_record.get("event") or "turn").lower()
        raw_sid = str(raw_record.get("session_id") or "").strip()
        ts = self.iso_from(raw_record.get("timestamp") or raw_record.get("created_at"))
        agent = str(raw_record.get("agent") or raw_record.get("source_agent") or "").strip()

        if raw_sid:
            events.session_updates["session_id"] = raw_sid
        if agent:
            events.session_updates["source_agent"] = agent
        if raw_record.get("title"):
            events.session_updates["title"] = str(raw_record["title"]).strip()
        if raw_record.get("project_path") or raw_record.get("cwd"):
            events.session_updates["project_path"] = str(raw_record.get("project_path") or raw_record.get("cwd"))
        if raw_record.get("project_name"):
            events.session_updates["project_name"] = str(raw_record["project_name"]).strip()
        if raw_record.get("model"):
            events.session_updates["model"] = str(raw_record["model"]).strip()
        if ts:
            events.session_updates["timestamp"] = ts

        sid = raw_sid or default_sid
        mid = str(raw_record.get("message_id") or raw_record.get("id") or f"ev:{seq}")

        if rtype in {"message", "turn"}:
            role = str(raw_record.get("role") or "").lower()
            content = self.safe_text(raw_record.get("content")).strip()
            if role in {"user", "assistant", "system"} and content:
                events.messages.append(
                    Message(
                        session_id=sid,
                        sequence=seq,
                        role="user" if role == "user" else "assistant",
                        content=content,
                        timestamp=ts,
                        model=str(raw_record.get("model") or ""),
                        message_id=mid,
                    )
                )

        if rtype == "usage":
            u = self._parse_usage_dict(sid, mid, raw_record)
            if u is not None:
                events.usages.append(u)
        elif isinstance(raw_record.get("usage"), dict):
            u = self._parse_usage_dict(sid, mid, raw_record["usage"])
            if u is not None:
                events.usages.append(u)

        if rtype == "tool_call":
            tname = str(raw_record.get("tool_name") or raw_record.get("name") or "custom_tool")
            succ = raw_record.get("success")
            events.tool_calls.append(
                ToolCall(
                    session_id=sid,
                    timestamp=ts,
                    tool_name=tname,
                    input_summary=self.summarize_value(raw_record.get("input_summary") or raw_record.get("arguments") or raw_record.get("input")),
                    output_summary=self.summarize_value(raw_record.get("output_summary") or raw_record.get("output")),
                    success=bool(succ) if succ is not None else None,
                    call_id=str(raw_record.get("call_id") or mid),
                )
            )
        elif isinstance(raw_record.get("tool_calls"), list):
            for idx, tc in enumerate(raw_record["tool_calls"]):
                if not isinstance(tc, dict):
                    continue
                tname = str(tc.get("tool_name") or tc.get("name") or "custom_tool")
                succ = tc.get("success")
                events.tool_calls.append(
                    ToolCall(
                        session_id=sid,
                        timestamp=ts,
                        tool_name=tname,
                        input_summary=self.summarize_value(tc.get("input_summary") or tc.get("arguments") or tc.get("input")),
                        output_summary=self.summarize_value(tc.get("output_summary") or tc.get("output")),
                        success=bool(succ) if succ is not None else None,
                        call_id=str(tc.get("call_id") or tc.get("id") or f"{mid}:{idx}"),
                    )
                )

        return events

    def parse(self, path: Path) -> AdapterResult:
        default_raw_sid = path.stem
        sessions_meta: dict[str, dict[str, Any]] = {}
        messages_by_sid: dict[str, list[Message]] = {}
        usages_by_sid_msg: dict[tuple[str, str], Usage] = {}
        tools_by_sid: dict[str, list[ToolCall]] = {}
        warnings: list[str] = []
        malformed = 0
        valid = 0
        seq_counter = 0
        file_agent = self.agent_name

        try:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for line_no, raw_line in enumerate(fh, start=1):
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError as exc:
                        malformed += 1
                        if len(warnings) < 10:
                            warnings.append(f"第 {line_no} 行 JSON 损坏: {exc.msg}")
                        continue
                    if not isinstance(rec, dict):
                        continue
                    valid += 1
                    seq_counter += 1
                    ev = self.normalize(rec, default_session_id=default_raw_sid, sequence=seq_counter)
                    if ev.session_updates.get("source_agent"):
                        file_agent = ev.session_updates["source_agent"]
                    raw_sid = ev.session_updates.get("session_id") or default_raw_sid
                    agent_slug = "".join(ch if ch.isalnum() else "_" for ch in file_agent.lower()).strip("_") or "harness"
                    sid = raw_sid if ":" in raw_sid else f"v1:{agent_slug}:{raw_sid}"

                    meta = sessions_meta.setdefault(
                        sid,
                        {
                            "source_agent": file_agent,
                            "title": "",
                            "project_path": "",
                            "project_name": "",
                            "created_at": "",
                            "updated_at": "",
                            "model": "Unknown",
                        },
                    )
                    if ev.session_updates.get("source_agent"):
                        meta["source_agent"] = ev.session_updates["source_agent"]
                    if ev.session_updates.get("title"):
                        meta["title"] = ev.session_updates["title"]
                    if ev.session_updates.get("project_path") and not meta["project_path"]:
                        meta["project_path"] = ev.session_updates["project_path"]
                    if ev.session_updates.get("project_name") and not meta["project_name"]:
                        meta["project_name"] = ev.session_updates["project_name"]
                    if ev.session_updates.get("model"):
                        meta["model"] = ev.session_updates["model"]
                    ts = ev.session_updates.get("timestamp", "")
                    if ts:
                        if not meta["created_at"] or ts < meta["created_at"]:
                            meta["created_at"] = ts
                        if not meta["updated_at"] or ts > meta["updated_at"]:
                            meta["updated_at"] = ts

                    for msg in ev.messages:
                        msg.session_id = sid
                        messages_by_sid.setdefault(sid, []).append(msg)
                    for u in ev.usages:
                        u.session_id = sid
                        key = (sid, u.message_id)
                        prev = usages_by_sid_msg.get(key)
                        if prev is None or u.total_tokens >= prev.total_tokens:
                            usages_by_sid_msg[key] = u
                    for tc in ev.tool_calls:
                        tc.session_id = sid
                        tools_by_sid.setdefault(sid, []).append(tc)
        except OSError as exc:
            return AdapterResult(
                status="error",
                error=f"标准协议文件读取失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        if valid == 0:
            return AdapterResult(
                status="error" if malformed else "unparsed",
                error="空的或损坏的 agent-wrapped/v1 文件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        sessions: list[Session] = []
        all_messages: list[Message] = []
        all_usages: list[Usage] = []
        all_tools: list[ToolCall] = []

        for sid, meta in sessions_meta.items():
            s_msgs = messages_by_sid.get(sid, [])
            s_tools = tools_by_sid.get(sid, [])
            s_usages = [u for (usid, _), u in usages_by_sid_msg.items() if usid == sid]
            if not s_msgs and not s_tools and not s_usages:
                continue
            for idx, m in enumerate(s_msgs, start=1):
                m.sequence = idx
            if not s_usages and s_msgs:
                in_est = estimate_tokens("\n".join(m.content for m in s_msgs if m.role == "user"))
                out_est = estimate_tokens("\n".join(m.content for m in s_msgs if m.role != "user"))
                s_usages = [
                    Usage(
                        session_id=sid,
                        message_id="session_estimate",
                        input_tokens=in_est,
                        output_tokens=out_est,
                        total_tokens=in_est + out_est,
                        accuracy_level="estimated",
                    )
                ]
            first_user = next((m.content for m in s_msgs if m.role == "user" and m.content.strip()), "")
            title = meta["title"] or first_user[:100].replace("\n", " ").strip() or path.stem
            proj_name = meta["project_name"] or self.project_name_from_path(meta["project_path"])
            status = "partial" if malformed else "parsed"
            err_msg = f"跳过 {malformed} 行损坏 JSON" if malformed else ""
            sessions.append(
                Session(
                    source_agent=meta["source_agent"],
                    session_id=sid,
                    title=title[:200],
                    project_name=proj_name,
                    project_path=meta["project_path"],
                    source_file=str(path),
                    created_at=meta["created_at"],
                    updated_at=meta["updated_at"] or meta["created_at"],
                    model=meta["model"],
                    parser_version=self.parser_version,
                    parse_status=status,
                    parse_error=err_msg,
                    metadata={"schema": STANDARD_SCHEMA_ID, "malformed_lines": malformed},
                )
            )
            all_messages.extend(s_msgs)
            all_usages.extend(s_usages)
            all_tools.extend(s_tools)

        if not sessions:
            return AdapterResult(
                status="unparsed",
                error="agent-wrapped/v1 文件中不包含有效事件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        status = "partial" if malformed else "parsed"
        err_msg = f"跳过 {malformed} 行损坏 JSON" if malformed else ""
        return AdapterResult(
            sessions=sessions,
            messages=all_messages,
            usages=all_usages,
            tool_calls=all_tools,
            status=status,
            error=err_msg,
            warnings=warnings,
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )
