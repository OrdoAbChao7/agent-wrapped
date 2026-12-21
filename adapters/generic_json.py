from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .base import AdapterResult, BaseAdapter, Conversation
from analysis.tokenizer import estimate_tokens


class GenericJSONAdapter(BaseAdapter):
    agent_name = "Other / Generic"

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

    def can_handle(self, path: Path, preview: bytes | None = None) -> bool:
        return path.suffix.lower() in {".json", ".jsonl"}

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

    def _one(self, path: Path, obj: Any, index: int = 0) -> Conversation | None:
        messages = self._messages(obj)
        if not messages:
            return None
        input_parts: list[str] = []
        output_parts: list[str] = []
        created = updated = ""
        user_count = assistant_count = tool_calls = attachments = 0
        for message in messages:
            role = str(message.get("role", message.get("author", message.get("speaker", "")))).lower()
            content = message.get("content", message.get("text", message.get("message", "")))
            if isinstance(content, list):
                content = " ".join(self.safe_text(x.get("text", x) if isinstance(x, dict) else x) for x in content)
            content = self.safe_text(content)
            stamp = message.get("created_at", message.get("timestamp", message.get("create_time")))
            if stamp and not created:
                created = self.iso_from(stamp)
            if stamp:
                updated = self.iso_from(stamp)
            if "tool" in role or message.get("tool_calls"):
                tool_calls += 1
            raw_attachments = message.get("attachments", [])
            attachments += len(raw_attachments) if isinstance(raw_attachments, list) else 0
            if role in {"user", "human", "prompt"}:
                user_count += 1
                input_parts.append(content)
            else:
                assistant_count += 1
                output_parts.append(content)
        if isinstance(obj, dict):
            created = created or self.iso_from(obj.get("created_at", obj.get("create_time", obj.get("timestamp"))))
            updated = updated or self.iso_from(obj.get("updated_at", obj.get("update_time")))
        source_agent = str(obj.get("source_agent", obj.get("agent", self.agent_name))) if isinstance(obj, dict) else self.agent_name
        title = self.safe_text(obj.get("title", obj.get("name", obj.get("summary", "")))) if isinstance(obj, dict) else ""
        if not title:
            title = next((p[:80].replace("\n", " ") for p in input_parts if p.strip()), path.stem)
        model = self.safe_text(obj.get("model", "Unknown")) if isinstance(obj, dict) else "Unknown"
        input_text = "\n".join(input_parts)
        output_text = "\n".join(output_parts)
        estimated_input = estimate_tokens(input_text)
        estimated_output = estimate_tokens(output_text)
        input_tokens, output_tokens, total_tokens, exact = self._token_usage(obj)
        if not exact:
            input_tokens, output_tokens, total_tokens = estimated_input, estimated_output, estimated_input + estimated_output
        return Conversation(source_agent=source_agent or self.agent_name, source_file=str(path), conversation_id=f"{path.resolve()}::{index}", title=title[:200], created_at=created, updated_at=updated, model=model or "Unknown", message_count=len(messages), user_message_count=user_count, assistant_message_count=assistant_count, input_text=input_text, output_text=output_text, input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=total_tokens, token_is_exact=exact, tool_calls=tool_calls, code_blocks=self.count_code(input_text + "\n" + output_text), attachment_count=attachments, metadata={"token_method": "source_usage" if exact else "local_estimate"})

    def parse(self, path: Path) -> AdapterResult:
        try:
            if path.suffix.lower() == ".jsonl":
                objects = [json.loads(line) for line in path.read_text(encoding="utf-8", errors="ignore").splitlines() if line.strip()]
                conversations = [item for i, obj in enumerate(objects) if (item := self._one(path, obj, i))]
            else:
                obj = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(obj, list) and obj and any(self._messages(x) for x in obj if isinstance(x, dict)):
                    conversations = [item for i, x in enumerate(obj) if (item := self._one(path, x, i))]
                else:
                    one = self._one(path, obj)
                    conversations = [one] if one else []
            if not conversations:
                return AdapterResult(status="unparsed", error="未找到 role/content/messages 结构")
            return AdapterResult(conversations=conversations)
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            return AdapterResult(status="error", error=f"JSON 解析失败: {exc}")
