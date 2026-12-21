from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .base import AdapterResult, BaseAdapter, DetectionResult, NormalizedEvents


class GeminiCLIAdapter(BaseAdapter):
    """Gemini CLI adapter kept in pending-verification status until verified against real local samples."""

    agent_name = "Gemini CLI"
    adapter_name = "gemini_cli"
    parser_version = "0.1.0-pending"
    supported = False

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        return [home / ".gemini" / "tmp"]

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
            if current_path.name.lower() != "chats":
                continue
            for name in files:
                if name.lower().endswith(".json"):
                    candidates.append(current_path / name)
        return candidates

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        # Only recognizes candidate Gemini CLI chat session layout for pending-adaptation reporting;
        # does NOT claim full support or fabricate parsed records.
        if path.suffix.lower() != ".json":
            return DetectionResult(False, self.agent_name, 0.0, "非 JSON 文件")
        if path.parent.name.lower() != "chats" or ".gemini" not in [p.lower() for p in path.parts]:
            return DetectionResult(False, self.agent_name, 0.0, "不位于 Gemini CLI chats 目录")
        head = self.read_preview(path, preview, max_bytes=8192).decode("utf-8", errors="ignore")
        try:
            obj = json.loads(head)
            if isinstance(obj, dict) and "sessionId" in obj and "messages" in obj:
                return DetectionResult(
                    matched=True,
                    agent_name=self.agent_name,
                    confidence=0.6,
                    reason="疑似 Gemini CLI 会话文件（尚未通过真实样本验证，记录为待适配）",
                    file_format="gemini_cli_pending",
                )
        except json.JSONDecodeError:
            if '"sessionId"' in head and '"messages"' in head:
                return DetectionResult(
                    matched=True,
                    agent_name=self.agent_name,
                    confidence=0.5,
                    reason="疑似 Gemini CLI 会话文件（尚未通过真实样本验证，记录为待适配）",
                    file_format="gemini_cli_pending",
                )
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 Gemini CLI 候选结构")

    def parse(self, path: Path) -> AdapterResult:
        return AdapterResult(
            status="unparsed",
            error="Gemini CLI 本地格式尚未通过真实样本确认，已安全记录为待适配（未伪造解析结果）",
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        return NormalizedEvents()
