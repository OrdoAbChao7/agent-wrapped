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

PI_RECORD_TYPES = {"session", "model_change", "thinking_level_change", "message", "compaction", "branch_summary"}


class PiAgentAdapter(BaseAdapter):
    agent_name = "Pi Agent"
    adapter_name = "pi_agent"
    parser_version = "2.1.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        dirs: list[Path] = []
        pi_dir = os.environ.get("PI_CODING_AGENT_DIR", "").strip()
        if pi_dir:
            base = Path(pi_dir).expanduser()
            if base.name.lower() == "sessions":
                dirs.append(base)
            dirs.append(base / "sessions")
        dirs.append(home / ".pi" / "agent" / "sessions")
        return dirs

    def _iter_candidate_files(self, root: Path, excluded_norm: set[str]) -> list[Path]:
        from discovery.file_filter import is_ignored_dir

        candidates: list[Path] = []
        for current, dirs, files in os.walk(root, followlinks=False):
            current_path = Path(current)
            if str(current_path).lower() in excluded_norm:
                dirs[:] = []
                continue
            is_sessions_root = current_path == root or current_path.name.lower() == "sessions"
            kept: list[str] = []
            for d in dirs:
                child = current_path / d
                if child.is_symlink() or str(child).lower() in excluded_norm:
                    continue
                d_low = d.lower()
                is_slug = is_sessions_root and d_low.startswith("--") and d_low.endswith("--") and len(d_low) > 4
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

        objs = self.iter_head_json_objects(path, preview, max_lines=25)
        has_session_header = False
        has_pi_marker = False
        for obj in objs:
            rtype = obj.get("type")
            if rtype == "session" and "id" in obj and ("cwd" in obj or "version" in obj):
                has_session_header = True
            elif rtype in {"model_change", "thinking_level_change"} and "parentId" in obj:
                has_pi_marker = True
            elif rtype == "message" and isinstance(obj.get("message"), dict) and "parentId" in obj:
                msg = obj["message"]
                role = str(msg.get("role") or "").lower()
                if role in {"user", "assistant", "toolresult"} or (
                    isinstance(msg.get("usage"), dict) and ("cacheRead" in msg["usage"] or "totalTokens" in msg["usage"])
                ):
                    has_pi_marker = True

        if has_session_header and has_pi_marker:
            return DetectionResult(
                matched=True,
                agent_name=self.agent_name,
                confidence=0.97,
                reason="命中 Pi Agent session JSONL 结构",
                file_format="pi_agent_jsonl",
            )
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 Pi Agent JSONL 字段特征")

    @staticmethod
    def _extract_content_and_tools(
        content: Any,
        session_id: str,
        timestamp: str,
    ) -> tuple[str, list[ToolCall]]:
        if isinstance(content, str):
            return content.strip(), []
        if not isinstance(content, list):
            return BaseAdapter.safe_text(content).strip(), []

        texts: list[str] = []
        tools: list[ToolCall] = []
        for item in content:
            if isinstance(item, str):
                if item.strip():
                    texts.append(item.strip())
                continue
            if not isinstance(item, dict):
                continue
            btype = str(item.get("type") or "")
            if btype == "text":
                t = str(item.get("text") or "").strip()
                if t:
                    texts.append(t)
            elif btype in {"toolCall", "tool_use"}:
                tools.append(
                    ToolCall(
                        session_id=session_id,
                        timestamp=timestamp,
                        tool_name=str(item.get("name") or "pi_tool"),
                        input_summary=BaseAdapter.summarize_value(item.get("arguments") or item.get("input")),
                        output_summary="",
                        success=None,
                        call_id=str(item.get("id") or ""),
                    )
                )
        return "\n".join(texts).strip(), tools

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        session_id = str(context.get("session_id") or "")
        seq = int(context.get("sequence", 1))
        rtype = str(raw_record.get("type") or "")
        ts = self.iso_from(raw_record.get("timestamp"))
        if ts:
            events.session_updates["timestamp"] = ts

        if rtype == "session":
            if raw_record.get("id"):
                events.session_updates["session_id"] = str(raw_record["id"])
            if raw_record.get("cwd"):
                events.session_updates["project_path"] = str(raw_record["cwd"])
            return events

        if rtype == "model_change":
            mid = str(raw_record.get("modelId") or "").strip()
            if mid:
                events.session_updates["model"] = mid
            return events

        if rtype != "message":
            return events

        msg = raw_record.get("message")
        if not isinstance(msg, dict):
            return events

        role = str(msg.get("role") or "").lower()
        model = str(msg.get("model") or "").strip()
        if model:
            events.session_updates["model"] = model

        if role == "toolresult":
            call_id = str(msg.get("toolCallId") or "")
            is_err = bool(msg.get("isError", False))
            events.session_updates["tool_result"] = (call_id, self.summarize_value(msg.get("content")), not is_err)
            return events

        if role in {"user", "assistant"}:
            text, tools = self._extract_content_and_tools(msg.get("content"), session_id, ts)
            if tools:
                events.tool_calls.extend(tools)
            if text:
                events.messages.append(
                    Message(
                        session_id=session_id,
                        sequence=seq,
                        role=role,
                        content=text,
                        timestamp=ts,
                        model=model,
                        message_id=str(raw_record.get("id") or f"msg:{seq}"),
                    )
                )

            usage = msg.get("usage")
            if isinstance(usage, dict):
                try:
                    in_t = int(usage.get("input") or 0)
                    out_t = int(usage.get("output") or 0)
                    cache_r = int(usage.get("cacheRead") or 0)
                    cache_w = int(usage.get("cacheWrite") or 0)
                    reason_t = int(usage.get("reasoning") or 0)
                    total_t = int(usage.get("totalTokens") or (in_t + out_t + cache_r + cache_w))
                    if total_t > 0:
                        events.usages.append(
                            Usage(
                                session_id=session_id,
                                message_id=str(raw_record.get("id") or f"u:{seq}"),
                                input_tokens=in_t,
                                output_tokens=out_t,
                                cached_input_tokens=cache_r,
                                cache_creation_tokens=cache_w,
                                reasoning_tokens=reason_t,
                                total_tokens=total_t,
                                accuracy_level="exact",
                            )
                        )
                except (TypeError, ValueError):
                    pass
        return events

    def parse(self, path: Path) -> AdapterResult:
        session_id = f"pi:{path.stem}"
        has_primary_id = False
        project_path = ""
        model = "Unknown"
        created_at = ""
        updated_at = ""
        messages: list[Message] = []
        usages: list[Usage] = []
        tool_calls: list[ToolCall] = []
        tools_by_id: dict[str, ToolCall] = {}
        warnings: list[str] = []
        malformed = 0
        valid = 0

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
                    ev = self.normalize(rec, session_id=session_id, sequence=len(messages) + 1)
                    if ev.session_updates.get("session_id") and not has_primary_id:
                        session_id = f"pi:{ev.session_updates['session_id']}"
                        has_primary_id = True
                    if ev.session_updates.get("project_path") and not project_path:
                        project_path = ev.session_updates["project_path"]
                    if ev.session_updates.get("model"):
                        model = ev.session_updates["model"]
                    ts = ev.session_updates.get("timestamp", "")
                    if ts:
                        if not created_at or ts < created_at:
                            created_at = ts
                        if not updated_at or ts > updated_at:
                            updated_at = ts
                    messages.extend(ev.messages)
                    usages.extend(ev.usages)
                    for tc in ev.tool_calls:
                        tool_calls.append(tc)
                        if tc.call_id:
                            tools_by_id[tc.call_id] = tc
                    if "tool_result" in ev.session_updates:
                        cid, out_s, ok = ev.session_updates["tool_result"]
                        matched = tools_by_id.get(cid)
                        if matched is not None:
                            matched.output_summary = out_s
                            matched.success = ok
        except OSError as exc:
            return AdapterResult(
                status="error",
                error=f"Pi Agent 会话读取失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        if valid == 0:
            return AdapterResult(
                status="error" if malformed else "unparsed",
                error="空的或损坏的 Pi Agent JSONL 文件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        for idx, m in enumerate(messages, start=1):
            m.session_id = session_id
            m.sequence = idx
        for u in usages:
            u.session_id = session_id
        for tc in tool_calls:
            tc.session_id = session_id

        if not messages and not tool_calls and not usages:
            return AdapterResult(
                status="unparsed",
                error="Pi Agent 文件中无有效会话内容",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        if not usages and messages:
            in_est = estimate_tokens("\n".join(m.content for m in messages if m.role == "user"))
            out_est = estimate_tokens("\n".join(m.content for m in messages if m.role != "user"))
            usages.append(
                Usage(
                    session_id=session_id,
                    message_id="session_estimate",
                    input_tokens=in_est,
                    output_tokens=out_est,
                    total_tokens=in_est + out_est,
                    accuracy_level="estimated",
                )
            )

        first_user = next((m.content for m in messages if m.role == "user" and m.content.strip()), "")
        title = first_user[:100].replace("\n", " ").strip() or path.stem
        status = "partial" if malformed else "parsed"
        err_msg = f"跳过 {malformed} 行损坏 JSON" if malformed else ""

        session = Session(
            source_agent=self.agent_name,
            session_id=session_id,
            title=title[:200],
            project_name=self.project_name_from_path(project_path),
            project_path=project_path,
            source_file=str(path),
            created_at=created_at,
            updated_at=updated_at or created_at,
            model=model,
            parser_version=self.parser_version,
            parse_status=status,
            parse_error=err_msg,
            metadata={"malformed_lines": malformed},
        )
        return AdapterResult(
            sessions=[session],
            messages=messages,
            usages=usages,
            tool_calls=tool_calls,
            status=status,
            error=err_msg,
            warnings=warnings,
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )
