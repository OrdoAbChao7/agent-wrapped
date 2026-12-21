from __future__ import annotations

import json
import zipfile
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

MAX_ZIP_JSON_BYTES = 256 * 1024 * 1024  # 256 MB safety limit against zip bombs


class ChatGPTAdapter(BaseAdapter):
    agent_name = "ChatGPT"
    adapter_name = "chatgpt_export"
    parser_version = "2.0.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        # ChatGPT Phase 1 supports official exported conversations.json and ZIP import.
        # Local auto-scan of desktop app cache is deferred to a later phase.
        return []

    @staticmethod
    def _find_zip_conversations_member(zf: zipfile.ZipFile) -> str | None:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if ".." in name.split("/") or info.is_dir():
                continue
            if Path(name).name.lower() == "conversations.json":
                return info.filename
        return None

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        suffix = path.suffix.lower()
        if suffix == ".zip":
            try:
                if not zipfile.is_zipfile(path):
                    return DetectionResult(False, self.agent_name, 0.0, "无效的 ZIP 文件")
                with zipfile.ZipFile(path, "r") as zf:
                    member = self._find_zip_conversations_member(zf)
                    if member:
                        return DetectionResult(
                            matched=True,
                            agent_name=self.agent_name,
                            confidence=0.98,
                            reason=f"命中 ChatGPT 官方导出压缩包 ({member})",
                            file_format="chatgpt_zip",
                        )
            except (OSError, zipfile.BadZipFile):
                return DetectionResult(False, self.agent_name, 0.0, "ZIP 读取失败")
            return DetectionResult(False, self.agent_name, 0.0, "ZIP 中未包含 conversations.json")

        if suffix != ".json":
            return DetectionResult(False, self.agent_name, 0.0, "非 JSON/ZIP 文件")

        head = self.read_preview(path, preview, max_bytes=32768).decode("utf-8", errors="ignore").strip()
        if not head:
            return DetectionResult(False, self.agent_name, 0.0, "空文件")

        # Structural inspection first (do NOT rely only on filename/path)
        try:
            obj = json.loads(head)
            if isinstance(obj, dict) and isinstance(obj.get("mapping"), dict):
                return DetectionResult(True, self.agent_name, 0.98, "命中 ChatGPT mapping 导出结构", "chatgpt_json")
            if isinstance(obj, list) and obj and isinstance(obj[0], dict) and isinstance(obj[0].get("mapping"), dict):
                return DetectionResult(True, self.agent_name, 0.98, "命中 ChatGPT conversations.json 列表结构", "chatgpt_json")
            if (
                isinstance(obj, dict)
                and isinstance(obj.get("messages"), list)
                and ("chatgpt" in path.name.lower() or "openai" in path.name.lower())
            ):
                return DetectionResult(True, self.agent_name, 0.80, "命中 ChatGPT 简化消息 JSON", "chatgpt_simple_json")
        except json.JSONDecodeError:
            # Large conversations.json truncated in preview: inspect structural tokens
            if '"mapping"' in head and ('"create_time"' in head or '"current_node"' in head or '"conversation_id"' in head):
                return DetectionResult(True, self.agent_name, 0.95, "命中大型 ChatGPT conversations.json 结构", "chatgpt_json")
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 ChatGPT 官方导出格式")

    @staticmethod
    def _ordered_mapping_nodes(mapping: dict[str, Any], current_node: str | None = None) -> list[dict[str, Any]]:
        """Traverse ChatGPT conversation mapping tree cleanly without losing order."""
        # Prefer active branch back-trace from current_node if valid
        if current_node and current_node in mapping:
            chain: list[dict[str, Any]] = []
            visited: set[str] = set()
            cursor: str | None = current_node
            while cursor and cursor in mapping and cursor not in visited:
                visited.add(cursor)
                node = mapping[cursor]
                if isinstance(node, dict):
                    chain.append(node)
                    parent = node.get("parent")
                    cursor = parent if isinstance(parent, str) else None
                else:
                    break
            chain.reverse()
            if any(isinstance(n.get("message"), dict) for n in chain):
                return chain

        # Fallback: topological/chronological sort over mapping nodes
        nodes = [n for n in mapping.values() if isinstance(n, dict) and isinstance(n.get("message"), dict)]
        nodes.sort(key=lambda n: float((n.get("message") or {}).get("create_time") or 0))
        return nodes

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        session_id = str(context.get("session_id") or "")
        seq = int(context.get("sequence", 1))
        author = raw_record.get("author")
        role = str(author.get("role") or "").lower() if isinstance(author, dict) else str(raw_record.get("role") or "").lower()
        if role not in {"user", "assistant", "tool", "system"}:
            return events

        meta = raw_record.get("metadata") if isinstance(raw_record.get("metadata"), dict) else {}
        if meta.get("is_visually_hidden_from_conversation"):
            return events
        model = str(meta.get("model_slug") or meta.get("default_model_slug") or "")
        if model:
            events.session_updates["model"] = model

        ts = self.iso_from(raw_record.get("create_time") or raw_record.get("timestamp"))
        if ts:
            events.session_updates["timestamp"] = ts

        content = raw_record.get("content")
        text = ""
        if isinstance(content, dict):
            parts = content.get("parts")
            if isinstance(parts, list):
                text_parts: list[str] = []
                for part in parts:
                    if isinstance(part, (str, int, float)):
                        text_parts.append(str(part))
                    elif isinstance(part, dict) and part.get("text"):
                        text_parts.append(str(part["text"]))
                text = "\n".join(text_parts).strip()
            elif content.get("text"):
                text = self.safe_text(content.get("text")).strip()
        elif isinstance(content, str):
            text = content.strip()

        msg_id = str(raw_record.get("id") or f"msg:{seq}")
        recipient = str(raw_record.get("recipient") or "all")

        if role == "tool":
            tool_name = str(author.get("name") or "chatgpt_tool") if isinstance(author, dict) else "chatgpt_tool"
            events.tool_calls.append(
                ToolCall(
                    session_id=session_id,
                    timestamp=ts,
                    tool_name=tool_name,
                    input_summary="",
                    output_summary=self.summarize_value(text),
                    success=True if text else None,
                    call_id=msg_id,
                )
            )
            if text:
                events.messages.append(
                    Message(
                        session_id=session_id,
                        sequence=seq,
                        role="tool",
                        content=text,
                        timestamp=ts,
                        model=model,
                        message_id=msg_id,
                    )
                )
        elif role == "assistant" and recipient != "all":
            events.tool_calls.append(
                ToolCall(
                    session_id=session_id,
                    timestamp=ts,
                    tool_name=recipient,
                    input_summary=self.summarize_value(text),
                    output_summary="",
                    success=None,
                    call_id=msg_id,
                )
            )
        elif text and role in {"user", "assistant"}:
            events.messages.append(
                Message(
                    session_id=session_id,
                    sequence=seq,
                    role=role,
                    content=text,
                    timestamp=ts,
                    model=model,
                    message_id=msg_id,
                )
            )

        # Native usage metadata if exported
        usage_obj = meta.get("usage") or raw_record.get("usage")
        if isinstance(usage_obj, dict):
            try:
                in_tok = int(usage_obj.get("prompt_tokens") or usage_obj.get("input_tokens") or 0)
                out_tok = int(usage_obj.get("completion_tokens") or usage_obj.get("output_tokens") or 0)
                total = int(usage_obj.get("total_tokens") or (in_tok + out_tok))
                if total > 0:
                    events.usages.append(
                        Usage(
                            session_id=session_id,
                            message_id=msg_id,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            total_tokens=total,
                            accuracy_level="exact",
                        )
                    )
            except (TypeError, ValueError):
                pass
        return events

    def _parse_single_conv(self, conv_obj: dict[str, Any], path: Path, idx: int) -> tuple[Session | None, list[Message], list[Usage], list[ToolCall]]:
        raw_id = str(conv_obj.get("conversation_id") or conv_obj.get("id") or f"{path.stem}:{idx}")
        session_id = raw_id if raw_id.startswith("chatgpt:") else f"chatgpt:{raw_id}"
        title = self.safe_text(conv_obj.get("title")).strip()
        created_at = self.iso_from(conv_obj.get("create_time") or conv_obj.get("created_at"))
        updated_at = self.iso_from(conv_obj.get("update_time") or conv_obj.get("updated_at")) or created_at
        model = self.safe_text(conv_obj.get("default_model_slug") or conv_obj.get("model") or "Unknown")

        messages: list[Message] = []
        usages: list[Usage] = []
        tools: list[ToolCall] = []

        mapping = conv_obj.get("mapping")
        if isinstance(mapping, dict) and mapping:
            nodes = self._ordered_mapping_nodes(mapping, conv_obj.get("current_node"))
            for node in nodes:
                msg_raw = node.get("message")
                if not isinstance(msg_raw, dict):
                    continue
                ev = self.normalize(msg_raw, session_id=session_id, sequence=len(messages) + 1)
                if ev.session_updates.get("model") and model == "Unknown":
                    model = ev.session_updates["model"]
                ts = ev.session_updates.get("timestamp", "")
                if ts:
                    if not created_at or ts < created_at:
                        created_at = ts
                    if not updated_at or ts > updated_at:
                        updated_at = ts
                messages.extend(ev.messages)
                usages.extend(ev.usages)
                tools.extend(ev.tool_calls)
        elif isinstance(conv_obj.get("messages"), list):
            for raw_msg in conv_obj["messages"]:
                if not isinstance(raw_msg, dict):
                    continue
                ev = self.normalize(raw_msg, session_id=session_id, sequence=len(messages) + 1)
                messages.extend(ev.messages)
                usages.extend(ev.usages)
                tools.extend(ev.tool_calls)

        if not messages and not tools:
            return None, [], [], []

        for seq_i, msg in enumerate(messages, start=1):
            msg.sequence = seq_i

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

        if not title:
            first_user = next((m.content for m in messages if m.role == "user" and m.content.strip()), "")
            title = first_user[:100].replace("\n", " ").strip() or path.stem

        session = Session(
            source_agent=self.agent_name,
            session_id=session_id,
            title=title[:200],
            project_name="",
            project_path="",
            source_file=str(path),
            created_at=created_at,
            updated_at=updated_at or created_at,
            model=model or "Unknown",
            parser_version=self.parser_version,
            parse_status="parsed",
        )
        return session, messages, usages, tools

    def _load_payload(self, path: Path) -> Any:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path, "r") as zf:
                member = self._find_zip_conversations_member(zf)
                if not member:
                    raise ValueError("ZIP 压缩包中未找到 conversations.json")
                info = zf.getinfo(member)
                if info.file_size > MAX_ZIP_JSON_BYTES:
                    raise ValueError("conversations.json 超过安全体积限制 (256MB)")
                with zf.open(info, "r") as fh:
                    return json.loads(fh.read().decode("utf-8", errors="replace"))
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))

    def parse(self, path: Path) -> AdapterResult:
        try:
            raw = self._load_payload(path)
        except (OSError, ValueError, TypeError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
            return AdapterResult(
                status="error",
                error=f"ChatGPT 导出文件读取失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        items: list[dict[str, Any]]
        if isinstance(raw, list):
            items = [x for x in raw if isinstance(x, dict)]
        elif isinstance(raw, dict):
            items = [raw]
        else:
            return AdapterResult(
                status="unparsed",
                error="ChatGPT JSON 顶层既不是列表也不是对象",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        sessions: list[Session] = []
        messages: list[Message] = []
        usages: list[Usage] = []
        tool_calls: list[ToolCall] = []
        seen_ids: set[str] = set()

        for idx, item in enumerate(items):
            session, s_msgs, s_usages, s_tools = self._parse_single_conv(item, path, idx)
            if session is None or session.session_id in seen_ids:
                continue
            seen_ids.add(session.session_id)
            sessions.append(session)
            messages.extend(s_msgs)
            usages.extend(s_usages)
            tool_calls.extend(s_tools)

        if not sessions:
            return AdapterResult(
                status="unparsed",
                error="ChatGPT 导出文件中未找到有效对话记录",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )

        return AdapterResult(
            sessions=sessions,
            messages=messages,
            usages=usages,
            tool_calls=tool_calls,
            status="parsed",
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )
