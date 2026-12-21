from __future__ import annotations

from .base import BaseAdapter
from .chatgpt import ChatGPTAdapter
from .generic_json import GenericJSONAdapter
from .markdown_adapter import MarkdownAdapter
from .sqlite_adapter import SQLiteAdapter
from .platforms import platform_adapters


def default_adapters() -> list[BaseAdapter]:
    return [ChatGPTAdapter(), *platform_adapters(), GenericJSONAdapter(), MarkdownAdapter(), SQLiteAdapter()]
