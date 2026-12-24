from __future__ import annotations

import json
import os
import re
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

CLAUDE_RECORD_TYPES = {
    "user",
    "assistant",
    "system",
    "summary",
    "progress",
    "queue-operation",
    "file-history-snapshot",
    "custom-title",
    "last-prompt",
    "cost-state",
    "agent-name",
}
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


class ClaudeCodeAdapter(BaseAdapter):
    agent_name = "Claude Code"
    adapter_name = "claude_code"
    parser_version = "2.2.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        dirs: list[Path] = []
        custom_cfg = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
        if custom_cfg:
            base = Path(custom_cfg).expanduser()
            if base.name.lower() == "projects":
                dirs.append(base)
            dirs.append(base / "projects")
        xdg_cfg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        if xdg_cfg:
            dirs.append(Path(xdg_cfg).expanduser() / "claude" / "projects")
        dirs.append(home / ".claude" / "projects")
        dirs.append(home / ".config" / "claude" / "projects")
        return dirs

    def _iter_candidate_files(self, root: Path, excluded_norm: set[str]) -> list[Path]:
        from discovery.file_filter import is_ignored_dir

        candidates: list[Path] = []
        for current, dirs, files in os.walk(root, followlinks=False):
            current_path = Path(current)
            if str(current_path).lower() in excluded_norm:
                dirs[:] = []
                continue
            is_projects_root = current_path == root or current_path.name.lower() == "projects"
            kept: list[str] = []
            for d in dirs:
                child = current_path / d
                if child.is_symlink() or str(child).lower() in excluded_norm:
                    continue
                d_low = d.lower()
                is_slug = is_projects_root and (
                    d_low.startswith("-") or (len(d_low) >= 3 and d_low[0].isalpha() and d_low[1:3] == "--")
                )
                if not is_slug and is_ignored_dir(d):
                    continue
                kept.append(d)
            dirs[:] = kept
            for name in files:
                if name.lower().endswith(".jsonl"):
                    candidates.append(current_path / name)
        return candidates

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        if path.suffix.lower() != ".jsonl":
            return DetectionResult(False, self.agent_name, 0.0, "非 JSONL 文件")

        objs = self.iter_head_json_objects(path, preview, max_lines=30)
        if not objs:
            return DetectionResult(False, self.agent_name, 0.0, "空文件或无有效 JSON 记录")

        claude_hits = 0
        for obj in objs:
            rec_type = obj.get("type")
            has_session_id = isinstance(obj.get("sessionId"), str)
            has_claude_meta = any(k in obj for k in ("uuid", "parentUuid", "isSidechain", "userType", "cwd", "version", "customTitle"))
            msg = obj.get("message")
            has_claude_msg = isinstance(msg, dict) and ("role" in msg or "content" in msg)
            if rec_type in CLAUDE_RECORD_TYPES and (has_session_id or (has_claude_meta and has_claude_msg)):
                claude_hits += 1
            elif rec_type in {"user", "assistant"} and has_session_id and has_claude_msg:
                claude_hits += 2

        if claude_hits >= 1:
            conf = min(0.99, 0.7 + 0.1 * claude_hits)
            return DetectionResult(
                matched=True,
                agent_name=self.agent_name,
                confidence=conf,
                reason=f"命中 Claude Code JSONL 结构 ({claude_hits} 条匹配记录)",
                file_format="claude_jsonl",
            )
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 Claude Code JSONL 字段特征")

    @staticmethod
    def _extract_content_and_tools(
        content: Any,
        session_id: str,
        timestamp: str,
    ) -> tuple[str, list[ToolCall], list[tuple[str, str, bool]]]:
        """Returns (plain_text, tool_uses, tool_results[(tool_use_id, summary, is_error)])."""
        if isinstance(content, str):
            return content.strip(), [], []
        if not isinstance(content, list):
            return BaseAdapter.safe_text(content).strip(), [], []

        text_parts: list[str] = []
        tool_uses: list[ToolCall] = []
        tool_results: list[tuple[str, str, bool]] = []

        for block in content:
            if isinstance(block, str):
                if block.strip():
                    text_parts.append(block.strip())
                continue
            if not isinstance(block, dict):
                continue
            btype = str(block.get("type", "")).lower()
            if btype == "text":
                t = BaseAdapter.safe_text(block.get("text")).strip()
                if t:
                    text_parts.append(t)
            elif btype == "tool_use":
                tool_uses.append(
                    ToolCall(
                        session_id=session_id,
                        timestamp=timestamp,
                        tool_name=BaseAdapter.safe_text(block.get("name") or "unknown_tool"),
                        input_summary=BaseAdapter.summarize_value(block.get("input")),
                        output_summary="",
                        success=None,
                        call_id=BaseAdapter.safe_text(block.get("id")),
                    )
                )
            elif btype == "tool_result":
                tid = BaseAdapter.safe_text(block.get("tool_use_id"))
                is_err = bool(block.get("is_error", False))
                raw_out = block.get("content")
                if isinstance(raw_out, list):
                    raw_out = " ".join(
                        BaseAdapter.safe_text(x.get("text", x) if isinstance(x, dict) else x)
                        for x in raw_out
                    )
                tool_results.append((tid, BaseAdapter.summarize_value(raw_out), is_err))
        return "\n".join(text_parts).strip(), tool_uses, tool_results

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        session_id = str(raw_record.get("sessionId") or context.get("default_session_id") or "")
        rec_type = str(raw_record.get("type") or "")
        timestamp = self.iso_from(raw_record.get("timestamp"))
        seq = int(context.get("sequence", 0))

        if session_id:
            events.session_updates["session_id"] = session_id
        if raw_record.get("cwd"):
            events.session_updates["project_path"] = str(raw_record["cwd"])
        if timestamp:
            events.session_updates["timestamp"] = timestamp

        if rec_type == "custom-title" and raw_record.get("customTitle"):
            events.session_updates["title"] = str(raw_record["customTitle"]).strip()
            return events
        if rec_type == "summary" and raw_record.get("summary"):
            events.session_updates.setdefault("summary", str(raw_record["summary"]).strip())
            return events

        if rec_type not in {"user", "assistant"}:
            return events

        msg_obj = raw_record.get("message")
        if not isinstance(msg_obj, dict):
            return events

        role = str(msg_obj.get("role") or rec_type).lower()
        model = str(msg_obj.get("model") or "")
        if model and model != "<synthetic>":
            events.session_updates["model"] = model
        msg_id = str(msg_obj.get("id") or raw_record.get("uuid") or f"line:{seq}")

        text, tool_uses, tool_results = self._extract_content_and_tools(
            msg_obj.get("content"), session_id, timestamp
        )
        if tool_uses:
            events.tool_calls.extend(tool_uses)
        if tool_results:
            events.session_updates["tool_results"] = tool_results

        if text:
            events.messages.append(
                Message(
                    session_id=session_id,
                    sequence=seq,
                    role="user" if role in {"user", "human"} else "assistant",
                    content=text,
                    timestamp=timestamp,
                    model=model if model != "<synthetic>" else "",
                    message_id=msg_id,
                )
            )

        usage_obj = msg_obj.get("usage")
        if isinstance(usage_obj, dict):
            try:
                in_tok = int(usage_obj.get("input_tokens") or 0)
                out_tok = int(usage_obj.get("output_tokens") or 0)
                cache_read = int(usage_obj.get("cache_read_input_tokens") or 0)
                cache_create = int(usage_obj.get("cache_creation_input_tokens") or 0)
                details = usage_obj.get("output_tokens_details")
                reasoning = int(details.get("reasoning_tokens") or 0) if isinstance(details, dict) else 0
                total = in_tok + out_tok + cache_read + cache_create
                if total > 0:
                    events.usages.append(
                        Usage(
                            session_id=session_id,
                            message_id=msg_id,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            cached_input_tokens=cache_read,
                            cache_creation_tokens=cache_create,
                            reasoning_tokens=reasoning,
                            total_tokens=total,
                            accuracy_level="exact",
                        )
                    )
            except (TypeError, ValueError):
                pass
        return events

    def parse(self, path: Path) -> AdapterResult:
        is_subagent = "subagents" in {p.lower() for p in path.parts} or path.name.lower().startswith("agent-")
        default_sid = f"claude:{path.stem}"
        sessions_meta: dict[str, dict[str, Any]] = {}
        messages_by_sid: dict[str, list[Message]] = {}
        usages_by_sid_msg: dict[tuple[str, str], Usage] = {}
        tools_by_sid: dict[str, list[ToolCall]] = {}
        tools_by_call_id: dict[str, ToolCall] = {}
        warnings: list[str] = []
        malformed_lines = 0
        valid_lines = 0
        seq_counter = 0

        # Check optional sibling <stem>/custom-title.json (read-only)
        sibling_title = ""
        title_file = path.parent / path.stem / "custom-title.json"
        if title_file.exists() and title_file.is_file() and not title_file.is_symlink():
            try:
                td = json.loads(title_file.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(td, dict) and td.get("customTitle"):
                    sibling_title = str(td["customTitle"]).strip()
            except (OSError, json.JSONDecodeError, TypeError):
                pass

        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line_no, raw_line in enumerate(handle, start=1):
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError as exc:
                        malformed_lines += 1
                        if len(warnings) < 10:
                            warnings.append(f"第 {line_no} 行 JSON 损坏: {exc.msg}")
                        continue
                    if not isinstance(record, dict):
                        continue

                    valid_lines += 1
                    seq_counter += 1
                    ev = self.normalize(record, default_session_id=default_sid, sequence=seq_counter)
                    raw_sid = ev.session_updates.get("session_id") or path.stem
                    if is_subagent:
                        sid = f"claude:{raw_sid}:subagent:{path.stem}"
                    else:
                        sid = raw_sid if raw_sid.startswith("claude:") else f"claude:{raw_sid}"

                    meta = sessions_meta.setdefault(
                        sid,
                        {
                            "title": sibling_title,
                            "summary": "",
                            "project_path": "",
                            "created_at": "",
                            "updated_at": "",
                            "model": "Unknown",
                            "parent_session_id": raw_sid if is_subagent else "",
                        },
                    )
                    if ev.session_updates.get("title"):
                        meta["title"] = ev.session_updates["title"]
                    if ev.session_updates.get("summary") and not meta["summary"]:
                        meta["summary"] = ev.session_updates["summary"]
                    if ev.session_updates.get("project_path") and not meta["project_path"]:
                        meta["project_path"] = ev.session_updates["project_path"]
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

                    for usage in ev.usages:
                        usage.session_id = sid
                        key = (sid, usage.message_id)
                        prev = usages_by_sid_msg.get(key)
                        # Deduplicate streaming chunks with the same message.id by keeping the highest token record
                        if prev is None or usage.total_tokens >= prev.total_tokens:
                            usages_by_sid_msg[key] = usage

                    for tc in ev.tool_calls:
                        tc.session_id = sid
                        tools_by_sid.setdefault(sid, []).append(tc)
                        if tc.call_id:
                            tools_by_call_id[tc.call_id] = tc

                    for tid, out_sum, is_err in ev.session_updates.get("tool_results", []):
                        matched_tc = tools_by_call_id.get(tid)
                        if matched_tc is not None:
                            matched_tc.output_summary = out_sum
                            matched_tc.success = not is_err
        except OSError as exc:
            return AdapterResult(
                status="error",
                error=f"Claude Code 文件读取失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        if valid_lines == 0:
            return AdapterResult(
                status="error" if malformed_lines else "unparsed",
                error=f"未解析出有效记录 (损坏行: {malformed_lines})" if malformed_lines else "空的 Claude Code JSONL 文件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        # When a forked/resumed session file (<uuid>.jsonl) contains copied ancestor lines carrying
        # the parent's sessionId, emit only this file's own session so it never overwrites the parent.
        own_sid = f"claude:{path.stem}"
        if not is_subagent and UUID_RE.match(path.stem) and own_sid in sessions_meta:
            sessions_meta = {own_sid: sessions_meta[own_sid]}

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

            # Re-number message sequence cleanly starting from 1
            for idx, msg in enumerate(s_msgs, start=1):
                msg.sequence = idx
            all_messages.extend(s_msgs)
            all_tools.extend(s_tools)

            if not s_usages and s_msgs:
                in_text = "\n".join(m.content for m in s_msgs if m.role == "user")
                out_text = "\n".join(m.content for m in s_msgs if m.role != "user")
                in_est = estimate_tokens(in_text)
                out_est = estimate_tokens(out_text)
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
            all_usages.extend(s_usages)

            title = meta["title"] or meta["summary"]
            if not title:
                first_user = next((m.content for m in s_msgs if m.role == "user" and m.content.strip()), "")
                title = first_user[:100].replace("\n", " ").strip() or path.stem

            proj_path = meta["project_path"]
            proj_name = self.project_name_from_path(proj_path) or path.parent.name
            parse_status = "partial" if malformed_lines > 0 else "parsed"
            parse_error = f"跳过 {malformed_lines} 行损坏 JSON" if malformed_lines > 0 else ""

            sessions.append(
                Session(
                    source_agent=self.agent_name,
                    session_id=sid,
                    title=title[:200],
                    project_name=proj_name,
                    project_path=proj_path,
                    source_file=str(path),
                    created_at=meta["created_at"],
                    updated_at=meta["updated_at"] or meta["created_at"],
                    model=meta["model"] or "Unknown",
                    parser_version=self.parser_version,
                    parse_status=parse_status,
                    parse_error=parse_error,
                    metadata={
                        "malformed_lines": malformed_lines,
                        "is_subagent": is_subagent,
                        "parent_session_id": meta.get("parent_session_id", ""),
                    },
                )
            )

        if not sessions:
            return AdapterResult(
                status="unparsed",
                error="Claude Code JSONL 中未包含有效对话消息或工具事件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        status = "partial" if malformed_lines > 0 else "parsed"
        err_msg = f"跳过 {malformed_lines} 行损坏 JSON" if malformed_lines > 0 else ""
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
