from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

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


class GitHubCopilotAdapter(BaseAdapter):
    agent_name = "GitHub Copilot"
    adapter_name = "github_copilot"
    parser_version = "2.0.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        bases: list[Path] = []
        if sys.platform.startswith("win"):
            appdata = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
            bases = [appdata / "Code" / "User", appdata / "Code - Insiders" / "User"]
        elif sys.platform == "darwin":
            sup = home / "Library" / "Application Support"
            bases = [sup / "Code" / "User", sup / "Code - Insiders" / "User"]
        else:
            bases = [home / ".config" / "Code" / "User", home / ".config" / "Code - Insiders" / "User"]

        dirs: list[Path] = []
        for base in bases:
            dirs.append(base / "workspaceStorage")
            dirs.append(base / "globalStorage" / "emptyWindowChatSessions")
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
            parent_low = current_path.name.lower()
            if parent_low not in {"chatsessions", "emptywindowchatsessions"}:
                continue
            for name in files:
                if name.lower().endswith((".json", ".jsonl")):
                    candidates.append(current_path / name)
        return candidates

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        suffix = path.suffix.lower()
        if suffix not in {".json", ".jsonl"}:
            return DetectionResult(False, self.agent_name, 0.0, "非 JSON/JSONL 文件")

        raw_preview = self.read_preview(path, preview, max_bytes=16384)
        if not raw_preview:
            return DetectionResult(False, self.agent_name, 0.0, "空文件")

        text = raw_preview.decode("utf-8", errors="ignore").strip()
        if suffix == ".jsonl":
            first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            try:
                obj = json.loads(first_line)
            except json.JSONDecodeError:
                return DetectionResult(False, self.agent_name, 0.0, "首行不是有效 JSON")
            if isinstance(obj, dict) and obj.get("kind") == 0 and isinstance(obj.get("v"), dict):
                v = obj["v"]
                if "sessionId" in v and "requests" in v and any(k in v for k in ("creationDate", "responderUsername", "initialLocation", "version")):
                    return DetectionResult(
                        matched=True,
                        agent_name=self.agent_name,
                        confidence=0.97,
                        reason="命中 VS Code Copilot chatSessions JSONL 增量格式",
                        file_format="copilot_jsonl",
                    )
            return DetectionResult(False, self.agent_name, 0.0, "未匹配 Copilot JSONL 结构")

        # .json snapshot
        try:
            # Preview may truncate large JSON; check keys via json.loads or prefix structure
            obj = json.loads(text)
            if isinstance(obj, dict) and "sessionId" in obj and isinstance(obj.get("requests"), list):
                if any(k in obj for k in ("responderUsername", "creationDate", "initialLocation", "version")):
                    return DetectionResult(
                        matched=True,
                        agent_name=self.agent_name,
                        confidence=0.96,
                        reason="命中 VS Code Copilot chatSessions JSON 格式",
                        file_format="copilot_json",
                    )
        except json.JSONDecodeError:
            # Large .json file truncated in preview: verify required Copilot structural markers in head
            if '"sessionId"' in text and '"requests"' in text and any(
                m in text for m in ('"responderUsername"', '"creationDate"', '"initialLocation"')
            ):
                return DetectionResult(
                    matched=True,
                    agent_name=self.agent_name,
                    confidence=0.92,
                    reason="命中大型 Copilot chatSessions JSON 头部结构",
                    file_format="copilot_json",
                )
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 GitHub Copilot 会话结构")

    @staticmethod
    def _apply_patch(root: dict[str, Any], kind: int, kpath: Any, value: Any) -> dict[str, Any]:
        """Reconstruct VS Code incremental chat session JSONL state."""
        if kind == 0 and isinstance(value, dict):
            return value
        if not isinstance(kpath, list) or not kpath:
            return root
        target: Any = root
        for key in kpath[:-1]:
            if isinstance(target, dict):
                if key not in target or not isinstance(target[key], (dict, list)):
                    target[key] = {}
                target = target[key]
            elif isinstance(target, list) and isinstance(key, int):
                while len(target) <= key:
                    target.append({})
                target = target[key]
            else:
                return root
        last = kpath[-1]
        if kind == 1:
            if isinstance(target, dict):
                target[last] = value
            elif isinstance(target, list) and isinstance(last, int):
                while len(target) <= last:
                    target.append(None)
                target[last] = value
        elif kind == 2:
            if isinstance(target, dict):
                existing = target.get(last)
                if isinstance(existing, list) and isinstance(value, list):
                    existing.extend(value)
                elif isinstance(existing, list):
                    existing.append(value)
                else:
                    target[last] = list(value) if isinstance(value, list) else [value]
            elif isinstance(target, list) and isinstance(last, int):
                while len(target) <= last:
                    target.append([])
                if isinstance(target[last], list) and isinstance(value, list):
                    target[last].extend(value)
                else:
                    target[last] = value
        return root

    @staticmethod
    def _read_workspace_project(session_path: Path) -> tuple[str, str]:
        ws_json = session_path.parent.parent / "workspace.json"
        if not ws_json.exists() or ws_json.is_symlink():
            return "", ""
        try:
            data = json.loads(ws_json.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, json.JSONDecodeError):
            return "", ""
        folder = data.get("folder") if isinstance(data, dict) else ""
        if not isinstance(folder, str) or not folder:
            return "", ""
        parsed = urlparse(folder)
        if parsed.scheme == "file":
            p = unquote(parsed.path)
            if len(p) >= 3 and p[0] == "/" and p[2] == ":":
                p = p[1:]
            return p, BaseAdapter.project_name_from_path(p)
        return folder, BaseAdapter.project_name_from_path(folder)

    @staticmethod
    def _extract_response_text_and_tools(
        response: Any,
        session_id: str,
        timestamp: str,
    ) -> tuple[str, list[ToolCall]]:
        if isinstance(response, str):
            return response.strip(), []
        if not isinstance(response, list):
            return "", []
        text_chunks: list[str] = []
        tools: list[ToolCall] = []
        seen_tools: set[str] = set()
        for item in response:
            if isinstance(item, str):
                if item.strip():
                    text_chunks.append(item.strip())
                continue
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "")
            if kind in {"toolInvocationSerialized", "prepareToolInvocation"}:
                tool_name = str(item.get("toolName") or item.get("toolId") or "copilot_tool")
                call_id = str(item.get("toolCallId") or "")
                dedup_key = f"{call_id}:{tool_name}" if call_id else f"{len(tools)}:{tool_name}"
                if call_id and dedup_key in seen_tools:
                    continue
                seen_tools.add(dedup_key)
                inv_msg = item.get("invocationMessage")
                if isinstance(inv_msg, dict):
                    inv_msg = inv_msg.get("value", "")
                past_msg = item.get("pastTenseMessage")
                if isinstance(past_msg, dict):
                    past_msg = past_msg.get("value", "")
                is_complete = item.get("isComplete")
                success = True if is_complete is True else (None if is_complete is None else False)
                tools.append(
                    ToolCall(
                        session_id=session_id,
                        timestamp=timestamp,
                        tool_name=tool_name,
                        input_summary=BaseAdapter.summarize_value(inv_msg),
                        output_summary=BaseAdapter.summarize_value(past_msg),
                        success=success,
                        call_id=call_id,
                    )
                )
            elif kind in {"thinking", "progressMessage", "inlineReference"}:
                continue
            else:
                val = item.get("value")
                if isinstance(val, dict):
                    val = val.get("value")
                if isinstance(val, str) and val.strip():
                    text_chunks.append(val.strip())
        return "\n".join(text_chunks).strip(), tools

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        session_id = str(context.get("session_id") or "")
        seq = int(context.get("sequence", 1))
        ts = self.iso_from(raw_record.get("timestamp"))
        model = str(raw_record.get("modelId") or "")
        if model:
            events.session_updates["model"] = model
        if ts:
            events.session_updates["timestamp"] = ts

        msg_obj = raw_record.get("message")
        user_text = ""
        if isinstance(msg_obj, dict):
            user_text = self.safe_text(msg_obj.get("text")).strip()
            if not user_text and isinstance(msg_obj.get("parts"), list):
                user_text = " ".join(
                    self.safe_text(p.get("text", p) if isinstance(p, dict) else p)
                    for p in msg_obj["parts"]
                ).strip()
        elif isinstance(msg_obj, str):
            user_text = msg_obj.strip()

        req_id = str(raw_record.get("requestId") or f"req:{seq}")
        if user_text:
            events.messages.append(
                Message(
                    session_id=session_id,
                    sequence=seq,
                    role="user",
                    content=user_text,
                    timestamp=ts,
                    model=model,
                    message_id=req_id,
                )
            )

        resp_text, tools = self._extract_response_text_and_tools(
            raw_record.get("response"), session_id, ts
        )
        if tools:
            events.tool_calls.extend(tools)
        if resp_text:
            events.messages.append(
                Message(
                    session_id=session_id,
                    sequence=seq + 1,
                    role="assistant",
                    content=resp_text,
                    timestamp=ts,
                    model=model,
                    message_id=str(raw_record.get("responseId") or f"resp:{seq}"),
                )
            )

        # Check native token usage in result.metadata if present
        result_obj = raw_record.get("result")
        if isinstance(result_obj, dict):
            meta = result_obj.get("metadata") if isinstance(result_obj.get("metadata"), dict) else result_obj
            usage_src = meta.get("usage") if isinstance(meta.get("usage"), dict) else meta
            try:
                in_tok = int(usage_src.get("promptTokens") or usage_src.get("input_tokens") or usage_src.get("prompt_tokens") or 0)
                out_tok = int(usage_src.get("outputTokens") or usage_src.get("output_tokens") or usage_src.get("completion_tokens") or 0)
                total = int(usage_src.get("totalTokens") or usage_src.get("total_tokens") or (in_tok + out_tok))
                if total > 0:
                    events.usages.append(
                        Usage(
                            session_id=session_id,
                            message_id=req_id,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            total_tokens=total,
                            accuracy_level="exact",
                        )
                    )
            except (TypeError, ValueError):
                pass
        return events

    def parse(self, path: Path) -> AdapterResult:
        warnings: list[str] = []
        malformed_lines = 0
        state: dict[str, Any] = {}

        try:
            if path.suffix.lower() == ".jsonl":
                with path.open("r", encoding="utf-8", errors="replace") as handle:
                    for line_no, raw_line in enumerate(handle, start=1):
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            patch = json.loads(line)
                        except json.JSONDecodeError as exc:
                            malformed_lines += 1
                            if len(warnings) < 10:
                                warnings.append(f"第 {line_no} 行 JSON 损坏: {exc.msg}")
                            continue
                        if not isinstance(patch, dict):
                            continue
                        kind = patch.get("kind")
                        if isinstance(kind, int):
                            state = self._apply_patch(state, kind, patch.get("k"), patch.get("v"))
            else:
                raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
                if isinstance(raw, dict):
                    state = raw
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return AdapterResult(
                status="error",
                error=f"GitHub Copilot 文件解析失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        if not state or not isinstance(state.get("requests"), list):
            return AdapterResult(
                status="error" if malformed_lines else "unparsed",
                error="未找到有效的 Copilot requests 会话数据",
                warnings=warnings,
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        raw_sid = str(state.get("sessionId") or path.stem)
        session_id = raw_sid if raw_sid.startswith("copilot:") else f"copilot:{raw_sid}"
        created_at = self.iso_from(state.get("creationDate"))
        updated_at = self.iso_from(state.get("lastMessageDate")) or created_at
        model = "Unknown"
        messages: list[Message] = []
        usages: list[Usage] = []
        tool_calls: list[ToolCall] = []

        for req in state["requests"]:
            if not isinstance(req, dict):
                continue
            ev = self.normalize(req, session_id=session_id, sequence=len(messages) + 1)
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
            tool_calls.extend(ev.tool_calls)

        if not messages and not tool_calls:
            return AdapterResult(
                status="unparsed",
                error="Copilot 会话中不包含有效消息",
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

        title = self.safe_text(state.get("customTitle")).strip()
        if not title:
            first_user = next((m.content for m in messages if m.role == "user" and m.content.strip()), "")
            title = first_user[:100].replace("\n", " ").strip() or path.stem

        project_path, project_name = self._read_workspace_project(path)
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
            model=model,
            parser_version=self.parser_version,
            parse_status=status,
            parse_error=err_msg,
            metadata={"malformed_lines": malformed_lines},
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
