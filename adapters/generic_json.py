from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from analysis.tokenizer import estimate_tokens
from .base import (
    AdapterResult,
    BaseAdapter,
    Conversation,
    DetectionResult,
    Message,
    NormalizedEvents,
    Session,
    Usage,
)


class GenericJSONAdapter(BaseAdapter):
    agent_name = "Other / Generic"
    adapter_name = "generic_json"
    parser_version = "2.0.0"
    supported = False

    @staticmethod
    def _token_usage(value: Any) -> tuple[int, int, int, bool]:
        if not isinstance(value, dict):
            return 0, 0, 0, False
        usage = value.get("usage") or value.get("token_usage") or value.get("tokens")
        if not isinstance(usage, dict):
            usage = value
        input_tokens = usage.get("input_tokens", usage.get("prompt_tokens", usage.get("input", 0)))
        output_tokens = usage.get("output_tokens", usage.get("completion_tokens", usage.get("output", 0)))
        total_tokens = usage.get("total_tokens", usage.get("total", 0))
        try:
            input_tokens = int(input_tokens or 0)
            output_tokens = int(output_tokens or 0)
            total_tokens = int(total_tokens or 0)
        except (TypeError, ValueError):
            return 0, 0, 0, False
        exact = bool(input_tokens or output_tokens or total_tokens)
        if not total_tokens and exact:
            total_tokens = input_tokens + output_tokens
        return input_tokens, output_tokens, total_tokens, exact

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        if path.suffix.lower() not in {".json", ".jsonl"}:
            return DetectionResult(False, self.agent_name, 0.0, "非 JSON/JSONL 文件")
        head = self.read_preview(path, preview, max_bytes=8192).decode("utf-8", errors="ignore").strip()
        if not head:
            return DetectionResult(False, self.agent_name, 0.0, "空文件")
        if any(k in head for k in ('"messages"', '"role"', '"conversation"', '"history"')):
            return DetectionResult(True, self.agent_name, 0.4, "通用 JSON 对话结构", "generic_json")
        return DetectionResult(False, self.agent_name, 0.0, "未发现通用对话字段")

    def _messages(self, value: Any) -> list[dict[str, Any]]:
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
        if not isinstance(value, dict):
            return []
        for key in ("messages", "history", "conversation", "turns", "items", "data"):
            candidate = value.get(key)
            if isinstance(candidate, list):
                return [x for x in candidate if isinstance(x, dict)]
        if any(k in value for k in ("role", "content", "text", "message")):
            return [value]
        return []

    def _one(self, path: Path, obj: Any, index: int = 0) -> tuple[Session, list[Message], list[Usage]] | None:
        raw_messages = self._messages(obj)
        if not raw_messages:
            return None
        sid = f"{path.resolve()}::{index}"
        msgs: list[Message] = []
        created = updated = ""
        for seq_i, message in enumerate(raw_messages, start=1):
            role_raw = str(message.get("role", message.get("author", message.get("speaker", "")))).lower()
            role = "user" if role_raw in {"user", "human", "prompt"} else ("assistant" if role_raw else "assistant")
            content = message.get("content", message.get("text", message.get("message", "")))
            if isinstance(content, list):
                content = " ".join(self.safe_text(x.get("text", x) if isinstance(x, dict) else x) for x in content)
            content = self.safe_text(content)
            stamp = message.get("created_at", message.get("timestamp", message.get("create_time")))
            iso = self.iso_from(stamp) if stamp else ""
            if iso and not created:
                created = iso
            if iso:
                updated = iso
            msgs.append(Message(session_id=sid, sequence=seq_i, role=role, content=content, timestamp=iso))

        if isinstance(obj, dict):
            created = created or self.iso_from(obj.get("created_at", obj.get("create_time", obj.get("timestamp"))))
            updated = updated or self.iso_from(obj.get("updated_at", obj.get("update_time")))
        source_agent = str(obj.get("source_agent", obj.get("agent", self.agent_name))) if isinstance(obj, dict) else self.agent_name
        title = self.safe_text(obj.get("title", obj.get("name", obj.get("summary", "")))) if isinstance(obj, dict) else ""
        if not title:
            title = next((m.content[:80].replace("\n", " ") for m in msgs if m.role == "user" and m.content.strip()), path.stem)
        model = self.safe_text(obj.get("model", "Unknown")) if isinstance(obj, dict) else "Unknown"

        in_text = "\n".join(m.content for m in msgs if m.role == "user")
        out_text = "\n".join(m.content for m in msgs if m.role != "user")
        in_tok, out_tok, tot_tok, exact = self._token_usage(obj)
        if not exact:
            in_tok = estimate_tokens(in_text)
            out_tok = estimate_tokens(out_text)
            tot_tok = in_tok + out_tok
        usages = [
            Usage(
                session_id=sid,
                message_id="session_total" if exact else "session_estimate",
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=tot_tok,
                accuracy_level="exact" if exact else "estimated",
            )
        ]
        session = Session(
            source_agent=source_agent or self.agent_name,
            session_id=sid,
            title=title[:200],
            source_file=str(path),
            created_at=created,
            updated_at=updated or created,
            model=model or "Unknown",
            parser_version=self.parser_version,
            metadata={"token_method": "source_usage" if exact else "local_estimate"},
        )
        return session, msgs, usages

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        return NormalizedEvents()

    def parse(self, path: Path) -> AdapterResult:
        sessions: list[Session] = []
        messages: list[Message] = []
        usages: list[Usage] = []
        malformed = 0
        try:
            if path.suffix.lower() == ".jsonl":
                with path.open("r", encoding="utf-8", errors="replace") as fh:
                    for idx, raw_line in enumerate(fh):
                        line = raw_line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            malformed += 1
                            continue
                        item = self._one(path, obj, idx)
                        if item:
                            sessions.append(item[0])
                            messages.extend(item[1])
                            usages.extend(item[2])
            else:
                obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
                if isinstance(obj, list) and obj and any(self._messages(x) for x in obj if isinstance(x, dict)):
                    for idx, x in enumerate(obj):
                        item = self._one(path, x, idx)
                        if item:
                            sessions.append(item[0])
                            messages.extend(item[1])
                            usages.extend(item[2])
                else:
                    item = self._one(path, obj, 0)
                    if item:
                        sessions.append(item[0])
                        messages.extend(item[1])
                        usages.extend(item[2])
            if not sessions:
                return AdapterResult(
                    status="error" if malformed else "unparsed",
                    error="未找到 role/content/messages 结构",
                    adapter_name=self.adapter_name,
                    parser_version=self.parser_version,
                )
            return AdapterResult(
                sessions=sessions,
                messages=messages,
                usages=usages,
                status="partial" if malformed else "parsed",
                error=f"跳过 {malformed} 行损坏 JSON" if malformed else "",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return AdapterResult(
                status="error",
                error=f"JSON 解析失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
