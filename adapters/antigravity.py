from __future__ import annotations

import json
import os
from collections import Counter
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

AGY_RECORD_TYPES = {"USER_INPUT", "PLANNER_RESPONSE", "SYSTEM_MESSAGE", "GENERIC"}


def _clean_model(value: Any) -> str:
    model = str(value or "").strip()
    if model.upper().startswith("MODEL_PLACEHOLDER_"):
        return ""
    return model


class AntigravityAdapter(BaseAdapter):
    agent_name = "Antigravity"
    adapter_name = "antigravity"
    parser_version = "2.2.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        dirs: list[Path] = []
        for env_key in ("ANTIGRAVITY_DATA_DIR", "ANTIGRAVITY_HOME"):
            custom = os.environ.get(env_key, "").strip()
            if custom:
                cbase = Path(custom).expanduser()
                if cbase.name.lower() == "brain":
                    dirs.append(cbase)
                dirs.append(cbase / "brain")
        gemini_home = os.environ.get("GEMINI_HOME", "").strip()
        if gemini_home:
            dirs.append(Path(gemini_home).expanduser() / "antigravity" / "brain")
        dirs.append(home / ".gemini" / "antigravity" / "brain")
        return dirs

    def _iter_candidate_files(self, root: Path, excluded_norm: set[str]) -> list[Path]:
        candidates: list[Path] = []
        if not root.exists() or not root.is_dir():
            return candidates
        # Targeted walk: only <conv_id>/.system_generated/logs/transcript.jsonl (skip transcript_full & scratch)
        try:
            for conv_dir in root.iterdir():
                if not conv_dir.is_dir() or conv_dir.is_symlink():
                    continue
                if str(conv_dir).lower() in excluded_norm:
                    continue
                tfile = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
                if tfile.exists() and tfile.is_file() and not tfile.is_symlink():
                    candidates.append(tfile)
        except OSError:
            return candidates
        return candidates

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        if path.suffix.lower() != ".jsonl":
            return DetectionResult(False, self.agent_name, 0.0, "非 JSONL 文件")
        if path.name.lower() == "transcript_full.jsonl":
            return DetectionResult(False, self.agent_name, 0.0, "跳过 transcript_full 避免重复计入")

        objs = self.iter_head_json_objects(path, preview, max_lines=25)
        hits = 0
        for obj in objs:
            if obj.get("type") in AGY_RECORD_TYPES and "step_index" in obj and "created_at" in obj:
                hits += 1
        if hits >= 1:
            return DetectionResult(
                matched=True,
                agent_name=self.agent_name,
                confidence=min(0.98, 0.8 + 0.05 * hits),
                reason=f"命中 Antigravity transcript.jsonl ({hits} 条记录)",
                file_format="antigravity_jsonl",
            )
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 Antigravity transcript 结构")

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        session_id = str(context.get("session_id") or "")
        seq = int(context.get("sequence", 1))
        rtype = str(raw_record.get("type") or "")
        ts = self.iso_from(raw_record.get("created_at"))
        step_idx = raw_record.get("step_index", seq)
        if ts:
            events.session_updates["timestamp"] = ts

        if rtype == "USER_INPUT":
            content = self.safe_text(raw_record.get("content")).strip()
            if content:
                events.messages.append(
                    Message(
                        session_id=session_id,
                        sequence=seq,
                        role="user",
                        content=content,
                        timestamp=ts,
                        message_id=f"step:{step_idx}",
                    )
                )
            return events

        if rtype == "PLANNER_RESPONSE":
            model = _clean_model(raw_record.get("model"))
            if model:
                events.session_updates["model"] = model
            text = self.safe_text(raw_record.get("response") or raw_record.get("content") or "").strip()
            if not text and raw_record.get("thinking"):
                text = self.safe_text(raw_record.get("thinking")).strip()[:400]
            if text:
                events.messages.append(
                    Message(
                        session_id=session_id,
                        sequence=seq,
                        role="assistant",
                        content=text,
                        timestamp=ts,
                        model=model,
                        message_id=f"step:{step_idx}",
                    )
                )

            try:
                in_tok = int(raw_record.get("input_tokens") or 0)
                out_tok = int(raw_record.get("output_tokens") or 0)
                cache_r = int(raw_record.get("cache_read_tokens") or 0)
                # Verified on real Antigravity transcripts: input_tokens is uncached input only.
                total = in_tok + cache_r + out_tok
                if total > 0:
                    events.usages.append(
                        Usage(
                            session_id=session_id,
                            message_id=f"step:{step_idx}",
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            cached_input_tokens=cache_r,
                            total_tokens=total,
                            accuracy_level="exact",
                        )
                    )
            except (TypeError, ValueError):
                pass

            tcalls = raw_record.get("tool_calls")
            if isinstance(tcalls, list):
                for idx, tc in enumerate(tcalls):
                    if not isinstance(tc, dict):
                        continue
                    tname = str(tc.get("name") or tc.get("tool_name") or tc.get("tool") or "antigravity_tool")
                    args = tc.get("arguments") if "arguments" in tc else tc.get("args")
                    events.tool_calls.append(
                        ToolCall(
                            session_id=session_id,
                            timestamp=ts,
                            tool_name=tname,
                            input_summary=self.summarize_value(args),
                            output_summary="",
                            success=True if raw_record.get("status") != "ERROR" else False,
                            call_id=str(tc.get("id") or f"step:{step_idx}:{idx}"),
                        )
                    )
            return events

        return events

    def parse(self, path: Path) -> AdapterResult:
        # Derive conversation ID from <conv_id>/.system_generated/logs/transcript.jsonl,
        # falling back to parent directory name if user copied/moved transcript.jsonl elsewhere.
        conv_id = ""
        parts = list(path.parts)
        for i, p in enumerate(parts):
            if p == ".system_generated" and i > 0:
                conv_id = parts[i - 1]
                break
        if not conv_id:
            if path.stem.lower() == "transcript":
                if path.parent.name.lower() == "logs" and path.parent.parent.name:
                    conv_id = path.parent.parent.name
                elif path.parent.name:
                    conv_id = path.parent.name
            if not conv_id:
                conv_id = path.stem
        session_id = f"antigravity:{conv_id}"

        created_at = ""
        updated_at = ""
        model_counts: Counter[str] = Counter()
        messages: list[Message] = []
        usages_by_step: dict[str, Usage] = {}
        tool_calls: list[ToolCall] = []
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
                        record = json.loads(line)
                    except json.JSONDecodeError as exc:
                        malformed += 1
                        if len(warnings) < 10:
                            warnings.append(f"第 {line_no} 行 JSON 损坏: {exc.msg}")
                        continue
                    if not isinstance(record, dict):
                        continue
                    valid += 1
                    ev = self.normalize(record, session_id=session_id, sequence=len(messages) + 1)
                    if ev.session_updates.get("model"):
                        model_counts[ev.session_updates["model"]] += 1
                    ts = ev.session_updates.get("timestamp", "")
                    if ts:
                        if not created_at or ts < created_at:
                            created_at = ts
                        if not updated_at or ts > updated_at:
                            updated_at = ts
                    messages.extend(ev.messages)
                    for u in ev.usages:
                        prev = usages_by_step.get(u.message_id)
                        if prev is None or u.total_tokens >= prev.total_tokens:
                            usages_by_step[u.message_id] = u
                    tool_calls.extend(ev.tool_calls)
        except OSError as exc:
            return AdapterResult(
                status="error",
                error=f"Antigravity transcript 读取失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        if valid == 0:
            return AdapterResult(
                status="error" if malformed else "unparsed",
                error="空的或损坏的 Antigravity transcript",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        usages = list(usages_by_step.values())
        if not messages and not usages and not tool_calls:
            return AdapterResult(
                status="unparsed",
                error="Antigravity transcript 中无有效事件",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        for idx, msg in enumerate(messages, start=1):
            msg.sequence = idx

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
        title = first_user[:100].replace("\n", " ").strip() or f"Antigravity {conv_id[:8]}"
        status = "partial" if malformed else "parsed"
        err_msg = f"跳过 {malformed} 行损坏 JSON" if malformed else ""

        session = Session(
            source_agent=self.agent_name,
            session_id=session_id,
            title=title[:200],
            source_file=str(path),
            created_at=created_at,
            updated_at=updated_at or created_at,
            model=model_counts.most_common(1)[0][0] if model_counts else "Unknown",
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
