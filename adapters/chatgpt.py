from __future__ import annotations

import json
from pathlib import Path

from .base import AdapterResult, Conversation
from .generic_json import GenericJSONAdapter
from analysis.tokenizer import estimate_tokens


class ChatGPTAdapter(GenericJSONAdapter):
    agent_name = "ChatGPT"

    def can_handle(self, path: Path, preview: bytes | None = None) -> bool:
        return path.suffix.lower() == ".json" and ("chatgpt" in str(path).lower() or "openai" in str(path).lower())

    def parse(self, path: Path) -> AdapterResult:
        try:
            raw = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return AdapterResult(status="error", error=f"ChatGPT JSON 读取失败: {exc}")
        if isinstance(raw, dict) and isinstance(raw.get("mapping"), dict):
            ordered = []
            for node in raw["mapping"].values():
                message = node.get("message") if isinstance(node, dict) else None
                if not isinstance(message, dict):
                    continue
                author = message.get("author")
                role = author.get("role") if isinstance(author, dict) else ""
                content = message.get("content")
                parts = content.get("parts") if isinstance(content, dict) else []
                text = "\n".join(str(x) for x in parts or [] if isinstance(x, (str, int, float)))
                ordered.append((role, text))
            if not ordered:
                return AdapterResult(status="unparsed", error="ChatGPT mapping 中没有消息")
            input_text = "\n".join(t for r, t in ordered if r == "user")
            output_text = "\n".join(t for r, t in ordered if r in {"assistant", "tool"})
            conversation = Conversation(source_agent="ChatGPT", source_file=str(path), conversation_id=f"{path.resolve()}::mapping", title=str(raw.get("title") or path.stem), created_at=self.iso_from(raw.get("create_time")), updated_at=self.iso_from(raw.get("update_time")), model=str(raw.get("model", "Unknown")), message_count=len(ordered), user_message_count=sum(r == "user" for r, _ in ordered), assistant_message_count=sum(r == "assistant" for r, _ in ordered), input_text=input_text, output_text=output_text, input_tokens=estimate_tokens(input_text), output_tokens=estimate_tokens(output_text), total_tokens=estimate_tokens(input_text + "\n" + output_text), token_is_exact=False, code_blocks=self.count_code(input_text + "\n" + output_text))
            return AdapterResult(conversations=[conversation])
        result = super().parse(path)
        for conversation in result.conversations:
            conversation.source_agent = "ChatGPT"
            try:
                obj = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(obj, dict):
                    mapping = obj.get("mapping", {})
                    if isinstance(mapping, dict) and mapping:
                        ordered = []
                        for node in mapping.values():
                            message = node.get("message") if isinstance(node, dict) else None
                            if not isinstance(message, dict):
                                continue
                            author = message.get("author")
                            role = author.get("role") if isinstance(author, dict) else ""
                            content = message.get("content")
                            parts = content.get("parts") if isinstance(content, dict) else []
                            text = "\n".join(str(x) for x in parts or [] if isinstance(x, (str, int, float)))
                            ordered.append((role, text))
                        if ordered:
                            conversation.input_text = "\n".join(t for r, t in ordered if r == "user")
                            conversation.output_text = "\n".join(t for r, t in ordered if r in {"assistant", "tool"})
                            conversation.user_message_count = sum(r == "user" for r, _ in ordered)
                            conversation.assistant_message_count = sum(r == "assistant" for r, _ in ordered)
                            conversation.message_count = len(ordered)
                            conversation.input_tokens = estimate_tokens(conversation.input_text)
                            conversation.output_tokens = estimate_tokens(conversation.output_text)
                            conversation.total_tokens = conversation.input_tokens + conversation.output_tokens
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                pass
        return result
