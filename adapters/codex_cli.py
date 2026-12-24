from __future__ import annotations

import io
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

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

CODEX_TOP_TYPES = {
    "session_meta",
    "response_item",
    "event_msg",
    "turn_context",
    "token_usage_record",
    "world_state",
}


class CodexCLIAdapter(BaseAdapter):
    agent_name = "Codex CLI"
    adapter_name = "codex_cli"
    parser_version = "2.1.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        dirs: list[Path] = []
        codex_home = os.environ.get("CODEX_HOME", "").strip()
        if codex_home:
            base = Path(codex_home).expanduser()
            if base.name.lower() in {"sessions", "archived_sessions"}:
                dirs.append(base)
            dirs.extend([base / "sessions", base / "archived_sessions"])
        xdg_cfg = os.environ.get("XDG_CONFIG_HOME", "").strip()
        if xdg_cfg:
            xb = Path(xdg_cfg).expanduser() / "codex"
            dirs.extend([xb / "sessions", xb / "archived_sessions"])
        default_base = home / ".codex"
        dirs.extend([default_base / "sessions", default_base / "archived_sessions"])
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
                low = name.lower()
                if low.endswith(".jsonl") or low.endswith(".jsonl.zst"):
                    candidates.append(current_path / name)
        return candidates

    @staticmethod
    @contextmanager
    def _open_text_stream(path: Path) -> Iterator[io.TextIOBase]:
        low = path.name.lower()
        if low.endswith(".zst"):
            try:
                import zstandard as zstd
            except ImportError as exc:
                raise RuntimeError("需要 zstandard 库才能读取 .jsonl.zst 文件") from exc
            with path.open("rb") as raw_fh:
                dctx = zstd.ZstdDecompressor()
                with dctx.stream_reader(raw_fh) as reader:
                    yield io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
        else:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                yield fh

    def _read_head_lines(self, path: Path, preview: bytes | None = None, limit: int = 25) -> list[str]:
        low = path.name.lower()
        if low.endswith(".zst"):
            try:
                lines: list[str] = []
                with self._open_text_stream(path) as stream:
                    for _ in range(limit):
                        line = stream.readline()
                        if not line:
                            break
                        lines.append(line)
                return lines
            except (OSError, RuntimeError, Exception):
                return []
        raw_preview = self.read_preview(path, preview, max_bytes=32768)
        return raw_preview.decode("utf-8", errors="ignore").splitlines()[:limit]

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        low = path.name.lower()
        if not (low.endswith(".jsonl") or low.endswith(".jsonl.zst")):
            return DetectionResult(False, self.agent_name, 0.0, "非 Codex JSONL/ZST 文件")

        if low.endswith(".zst"):
            lines = self._read_head_lines(path, preview, limit=25)
            objs: list[dict[str, Any]] = []
            for line in lines:
                s = line.strip()
                if not s:
                    continue
                try:
                    item = json.loads(s)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    objs.append(item)
        else:
            objs = self.iter_head_json_objects(path, preview, max_lines=25)

        if not objs:
            return DetectionResult(False, self.agent_name, 0.0, "无法读取内容")

        hits = 0
        for obj in objs:
            rec_type = obj.get("type")
            payload = obj.get("payload")
            if rec_type in CODEX_TOP_TYPES and isinstance(payload, dict):
                if rec_type == "session_meta" and any(k in payload for k in ("id", "session_id", "cli_version", "originator", "cwd")):
                    hits += 2
                elif rec_type in {"response_item", "event_msg", "turn_context", "token_usage_record"}:
                    hits += 1

        if hits >= 2:
            fmt = "codex_jsonl_zst" if low.endswith(".zst") else "codex_jsonl"
            return DetectionResult(
                matched=True,
                agent_name=self.agent_name,
                confidence=min(0.99, 0.75 + 0.05 * hits),
                reason=f"命中 Codex CLI rollout 结构 (score={hits})",
                file_format=fmt,
            )
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 Codex CLI JSONL 字段特征")

    @staticmethod
    def _extract_content_text(content: Any) -> str:
        if isinstance(content, str):
            return content.strip()
        if not isinstance(content, list):
            return BaseAdapter.safe_text(content).strip()
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                if item.strip():
                    parts.append(item.strip())
            elif isinstance(item, dict):
                text = item.get("text") or item.get("input_text") or item.get("output_text") or ""
                if isinstance(text, str) and text.strip():
                    parts.append(text.strip())
        return "\n".join(parts).strip()

    @staticmethod
    def _infer_tool_success(output: Any) -> bool | None:
        if output is None:
            return None
        text = BaseAdapter.safe_text(output)
        if not text:
            return True
        low = text.lower()
        if "process exited with code 0" in low or '"exit_code": 0' in low or '"exit_code":0' in low:
            return True
        if "exit code: 0" in low:
            return True
        if any(err in low for err in ("traceback (most recent call last)", "process exited with code ", "command failed", "permissionerror", "error:")):
            if "process exited with code 0" not in low:
                return False
        return True

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        rec_type = str(raw_record.get("type") or "")
        payload = raw_record.get("payload")
        if not isinstance(payload, dict):
            return events

        session_id = str(context.get("session_id") or "")
        timestamp = self.iso_from(raw_record.get("timestamp") or payload.get("timestamp"))
        seq = int(context.get("sequence", 0))
        if timestamp:
            events.session_updates["timestamp"] = timestamp

        if rec_type == "session_meta":
            # payload.id is the unique thread/rollout ID; payload.session_id is often shared
            # across parent + spawned subagent rollout files, so always prefer id!
            tid = str(payload.get("id") or payload.get("session_id") or "")
            if tid:
                events.session_updates["session_id"] = tid
            if payload.get("session_id"):
                events.session_updates["parent_session_id"] = str(payload["session_id"])
            if payload.get("cwd"):
                events.session_updates["project_path"] = str(payload["cwd"])
            if payload.get("model"):
                events.session_updates["model"] = str(payload["model"])
            return events

        if rec_type == "turn_context":
            if payload.get("model"):
                events.session_updates["model"] = str(payload["model"])
            if payload.get("cwd"):
                events.session_updates["project_path"] = str(payload["cwd"])
            return events

        if rec_type == "response_item":
            ptype = str(payload.get("type") or "")
            if ptype == "message":
                role = str(payload.get("role") or "").lower()
                if role in {"user", "assistant"}:
                    text = self._extract_content_text(payload.get("content"))
                    if text:
                        events.messages.append(
                            Message(
                                session_id=session_id,
                                sequence=seq,
                                role=role,
                                content=text,
                                timestamp=timestamp,
                                model=str(context.get("model") or ""),
                                message_id=str(payload.get("id") or f"msg:{seq}"),
                            )
                        )
            elif ptype == "agent_message":
                text = self._extract_content_text(payload.get("content"))
                if text:
                    events.messages.append(
                        Message(
                            session_id=session_id,
                            sequence=seq,
                            role="assistant",
                            content=text,
                            timestamp=timestamp,
                            model=str(context.get("model") or ""),
                            message_id=str(payload.get("id") or f"agent:{seq}"),
                        )
                    )
            elif ptype in {"function_call", "custom_tool_call"}:
                name = str(payload.get("name") or "unknown_tool")
                raw_in = payload.get("arguments") if "arguments" in payload else payload.get("input")
                events.tool_calls.append(
                    ToolCall(
                        session_id=session_id,
                        timestamp=timestamp,
                        tool_name=name,
                        input_summary=self.summarize_value(raw_in),
                        output_summary="",
                        success=None,
                        call_id=str(payload.get("call_id") or payload.get("id") or ""),
                    )
                )
            elif ptype in {"function_call_output", "custom_tool_call_output"}:
                call_id = str(payload.get("call_id") or "")
                output = payload.get("output")
                events.session_updates["tool_output"] = (
                    call_id,
                    self.summarize_value(output),
                    self._infer_tool_success(output),
                )
            return events

        if rec_type == "event_msg":
            ptype = str(payload.get("type") or "")
            if ptype == "token_count":
                info = payload.get("info")
                if isinstance(info, dict):
                    total_u = info.get("total_token_usage")
                    last_u = info.get("last_token_usage")
                    if isinstance(total_u, dict):
                        events.session_updates["cumulative_usage"] = total_u
                    elif isinstance(last_u, dict):
                        events.usages.append(self._usage_from_dict(session_id, f"tc:{seq}", last_u))
            return events

        if rec_type == "token_usage_record":
            if payload.get("model"):
                events.session_updates["model"] = str(payload["model"])
            u_dict = payload.get("usage")
            if isinstance(u_dict, dict):
                uid = str(payload.get("response_id") or payload.get("turn_id") or f"tur:{seq}")
                events.usages.append(self._usage_from_dict(session_id, uid, u_dict))
            elif isinstance(payload.get("thread_token_usage"), dict):
                events.session_updates["cumulative_usage"] = payload["thread_token_usage"]
            return events

        return events

    @staticmethod
    def _usage_from_dict(session_id: str, message_id: str, data: dict[str, Any]) -> Usage:
        def _int(key: str) -> int:
            try:
                return int(data.get(key) or 0)
            except (TypeError, ValueError):
                return 0

        in_tok = _int("input_tokens")
        out_tok = _int("output_tokens")
        cached = _int("cached_input_tokens")
        cache_create = _int("cache_write_input_tokens") or _int("cache_creation_input_tokens")
        reasoning = _int("reasoning_output_tokens") or _int("reasoning_tokens")
        total = _int("total_tokens") or (in_tok + out_tok)
        return Usage(
            session_id=session_id,
            message_id=message_id,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=cached,
            cache_creation_tokens=cache_create,
            reasoning_tokens=reasoning,
            total_tokens=total,
            accuracy_level="exact" if total > 0 else "estimated",
        )

    def parse(self, path: Path) -> AdapterResult:
        # Detect continuation segment suffix `_<uuid>` in rollout filenames so resumed segments
        # never overwrite the base rollout file (each segment carries its own delta token_usage_records).
        seg_match = re.search(r"_([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", path.name, re.I)
        seg_suffix = f":seg:{seg_match.group(1)}" if seg_match else ""
        session_id = f"codex:{path.stem}"
        has_primary_meta_id = False
        parent_session_id = ""
        project_path = ""
        model = "Unknown"
        created_at = ""
        updated_at = ""
        messages: list[Message] = []
        usages_by_id: dict[str, Usage] = {}
        cumulative_usage: dict[str, Any] | None = None
        tool_calls: list[ToolCall] = []
        tools_by_call_id: dict[str, ToolCall] = {}
        warnings: list[str] = []
        malformed_lines = 0
        valid_lines = 0
        seq_counter = 0

        try:
            with self._open_text_stream(path) as stream:
                for line_no, raw_line in enumerate(stream, start=1):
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
                    ev = self.normalize(record, session_id=session_id, sequence=seq_counter, model=model)

                    if ev.session_updates.get("session_id") and not has_primary_meta_id:
                        raw_sid = ev.session_updates["session_id"]
                        base_sid = raw_sid if raw_sid.startswith("codex:") else f"codex:{raw_sid}"
                        session_id = f"{base_sid}{seg_suffix}"
                        has_primary_meta_id = True
                    if ev.session_updates.get("parent_session_id") and not parent_session_id:
                        parent_session_id = ev.session_updates["parent_session_id"]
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

                    for msg in ev.messages:
                        messages.append(msg)

                    for usage in ev.usages:
                        if usage.total_tokens > 0:
                            usages_by_id[usage.message_id] = usage

                    if "cumulative_usage" in ev.session_updates:
                        cand = ev.session_updates["cumulative_usage"]
                        if cumulative_usage is None or int(cand.get("total_tokens") or 0) >= int(cumulative_usage.get("total_tokens") or 0):
                            cumulative_usage = cand

                    for tc in ev.tool_calls:
                        tool_calls.append(tc)
                        if tc.call_id:
                            tools_by_call_id[tc.call_id] = tc

                    if "tool_output" in ev.session_updates:
                        call_id, out_sum, success = ev.session_updates["tool_output"]
                        matched = tools_by_call_id.get(call_id)
                        if matched is not None:
                            matched.output_summary = out_sum
                            matched.success = success
        except (OSError, RuntimeError, Exception) as exc:
            return AdapterResult(
                status="error",
                error=f"Codex CLI 文件读取失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        if valid_lines == 0:
            return AdapterResult(
                status="error" if malformed_lines else "unparsed",
                error=f"未解析出有效记录 (损坏行: {malformed_lines})" if malformed_lines else "空的 Codex CLI 文件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        # Normalize final session_id across all collected events
        for idx, msg in enumerate(messages, start=1):
            msg.session_id = session_id
            msg.sequence = idx
        for tc in tool_calls:
            tc.session_id = session_id

        # Choose exact usage without double counting: prefer per-response token_usage_records,
        # otherwise use cumulative high-water mark from event_msg:token_count, else local estimate.
        final_usages: list[Usage] = []
        if usages_by_id:
            for u in usages_by_id.values():
                u.session_id = session_id
                final_usages.append(u)
        elif cumulative_usage is not None:
            u = self._usage_from_dict(session_id, "session_total", cumulative_usage)
            if u.total_tokens > 0:
                final_usages.append(u)

        if not final_usages and messages:
            in_text = "\n".join(m.content for m in messages if m.role == "user")
            out_text = "\n".join(m.content for m in messages if m.role != "user")
            in_est = estimate_tokens(in_text)
            out_est = estimate_tokens(out_text)
            final_usages.append(
                Usage(
                    session_id=session_id,
                    message_id="session_estimate",
                    input_tokens=in_est,
                    output_tokens=out_est,
                    total_tokens=in_est + out_est,
                    accuracy_level="estimated",
                )
            )

        if not messages and not tool_calls and not final_usages:
            return AdapterResult(
                status="unparsed",
                error="Codex CLI rollout 文件中未包含对话或工具事件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        first_user = next((m.content for m in messages if m.role == "user" and m.content.strip()), "")
        title = first_user[:100].replace("\n", " ").strip() or path.stem
        project_name = self.project_name_from_path(project_path)
        status = "partial" if malformed_lines > 0 else "parsed"
        err_msg = f"跳过 {malformed_lines} 行损坏 JSON" if malformed_lines > 0 else ""

        session = Session(
            source_agent=self.agent_name,
            session_id=session_id,
            title=title[:200],
            project_name=project_name,
            project_path=project_path,
            source_file=str(path),
            created_at=created_at,
            updated_at=updated_at or created_at,
            model=model or "Unknown",
            parser_version=self.parser_version,
            parse_status=status,
            parse_error=err_msg,
            metadata={
                "malformed_lines": malformed_lines,
                "parent_session_id": parent_session_id,
                "is_continuation_segment": bool(seg_suffix),
            },
        )
        return AdapterResult(
            sessions=[session],
            messages=messages,
            usages=final_usages,
            tool_calls=tool_calls,
            status=status,
            error=err_msg,
            warnings=warnings,
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )
