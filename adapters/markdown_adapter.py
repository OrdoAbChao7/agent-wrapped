from __future__ import annotations

import re
from pathlib import Path

from analysis.tokenizer import estimate_tokens
from .base import AdapterResult, BaseAdapter, Conversation, DetectionResult


class MarkdownAdapter(BaseAdapter):
    agent_name = "Other / Generic"
    adapter_name = "generic_markdown"
    parser_version = "2.0.0"
    supported = False

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        if path.suffix.lower() not in {".md", ".markdown", ".txt", ".log"}:
            return DetectionResult(False, self.agent_name, 0.0, "非文本文件")
        return DetectionResult(True, self.agent_name, 0.2, "通用文本/Markdown", "generic_markdown")

    def parse(self, path: Path) -> AdapterResult:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore").strip()
            if len(text) < 20:
                return AdapterResult(status="unparsed", error="正文过短", adapter_name=self.adapter_name, parser_version=self.parser_version)
            sections = re.split(r"\n(?=(?:#{1,3}\s|User:|Assistant:|Human:|AI:))", text)
            user = []
            assistant = []
            for section in sections:
                if re.match(r"(?:User:|Human:|##?\s*User)", section, re.I):
                    user.append(section)
                else:
                    assistant.append(section)
            conversation = Conversation(
                source_agent=self.agent_name,
                source_file=str(path),
                conversation_id=str(path.resolve()),
                title=next((line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("#")), path.stem),
                message_count=max(1, len(sections)),
                user_message_count=len(user),
                assistant_message_count=max(0, len(sections) - len(user)),
                input_text="\n".join(user),
                output_text="\n".join(assistant),
                input_tokens=estimate_tokens("\n".join(user)),
                output_tokens=estimate_tokens("\n".join(assistant)),
                total_tokens=estimate_tokens(text),
                token_is_exact=False,
                code_blocks=self.count_code(text),
            )
            return AdapterResult(conversations=[conversation], adapter_name=self.adapter_name, parser_version=self.parser_version)
        except OSError as exc:
            return AdapterResult(status="error", error=f"文本读取失败: {exc}", adapter_name=self.adapter_name, parser_version=self.parser_version)
