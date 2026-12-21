from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from .base import AdapterResult, BaseAdapter, DetectionResult, NormalizedEvents


def _pending_dirs_for(app_names: tuple[str, ...], dot_dirs: tuple[str, ...] = ()) -> list[Path]:
    home = Path.home()
    dirs: list[Path] = []
    if sys.platform.startswith("win"):
        appdata = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        for name in app_names:
            dirs.append(appdata / name)
            dirs.append(local / name)
    elif sys.platform == "darwin":
        sup = home / "Library" / "Application Support"
        for name in app_names:
            dirs.append(sup / name)
    else:
        cfg = home / ".config"
        share = home / ".local" / "share"
        for name in app_names:
            dirs.append(cfg / name)
            dirs.append(share / name)
    for d in dot_dirs:
        dirs.append(home / d)
    return dirs


PENDING_PLATFORM_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Windsurf", "windsurf_pending", ("Windsurf",), (".codeium", ".windsurf")),
    ("Cline", "cline_pending", ("Cline",), (".cline",)),
    ("Roo Code", "roo_code_pending", ("Roo-Code", "Roo"), (".roo",)),
    ("OpenCode", "opencode_pending", ("OpenCode", "opencode"), (".opencode",)),
    ("Kimi", "kimi_pending", ("Kimi",), (".kimi",)),
    ("豆包", "doubao_pending", ("Doubao",), ("Doubao",)),
    ("通义千问", "qwen_pending", ("Qwen",), (".qwen",)),
    ("DeepSeek", "deepseek_pending", ("DeepSeek",), (".deepseek",)),
)


class PlaceholderAdapter(BaseAdapter):
    supported = False
    parser_version = "0.0.0-pending"

    def __init__(
        self,
        agent_name: str,
        adapter_name: str = "",
        app_names: tuple[str, ...] = (),
        dot_dirs: tuple[str, ...] = (),
    ):
        self.agent_name = agent_name
        self.adapter_name = adapter_name or f"{agent_name.lower().replace(' ', '_')}_pending"
        self._app_names = app_names
        self._dot_dirs = dot_dirs

    def data_dirs(self) -> list[Path]:
        if not self._app_names and not self._dot_dirs:
            return []
        return _pending_dirs_for(self._app_names, self._dot_dirs)

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        return DetectionResult(False, self.agent_name, 0.0, "该平台处于待适配状态")

    def parse(self, path: Path) -> AdapterResult:
        return AdapterResult(
            status="unparsed",
            error=f"{self.agent_name} 的本地格式待适配，已安全跳过",
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        return NormalizedEvents()


def pending_platform_adapters() -> list[PlaceholderAdapter]:
    return [
        PlaceholderAdapter(name, adapter_id, app_names, dot_dirs)
        for name, adapter_id, app_names, dot_dirs in PENDING_PLATFORM_SPECS
    ]
