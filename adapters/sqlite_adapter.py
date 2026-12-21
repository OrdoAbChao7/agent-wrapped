from __future__ import annotations

import sqlite3
from pathlib import Path

from .base import AdapterResult, BaseAdapter, Conversation
from analysis.tokenizer import estimate_tokens


class SQLiteAdapter(BaseAdapter):
    agent_name = "Other / Generic"

    def can_handle(self, path: Path, preview: bytes | None = None) -> bool:
        return path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}

    def parse(self, path: Path) -> AdapterResult:
        conversations: list[Conversation] = []
        try:
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            for table in tables:
                cols = [r[1] for r in con.execute(f'PRAGMA table_info("{table}")').fetchall()]
                text_cols = [c for c in cols if any(k in c.lower() for k in ("content", "text", "message", "prompt", "response"))]
                if not text_cols:
                    continue
                rows = con.execute(f'SELECT * FROM "{table}" LIMIT 500').fetchall()
                indexes = {c: cols.index(c) for c in text_cols}
                body = ["\n".join(str(row[i]) for i in indexes.values() if row[i] is not None) for row in rows]
                joined = "\n".join(x for x in body if x)
                if joined:
                    conversations.append(Conversation(source_agent=self.agent_name, source_file=str(path), conversation_id=f"{path.resolve()}::{table}", title=table, message_count=len(rows), input_text=joined, total_tokens=estimate_tokens(joined), input_tokens=estimate_tokens(joined), token_is_exact=False, metadata={"table": table, "columns": cols}))
            con.close()
            return AdapterResult(conversations=conversations, status="parsed" if conversations else "unparsed", error="" if conversations else "未找到可识别的文本列")
        except (sqlite3.Error, OSError) as exc:
            return AdapterResult(status="error", error=f"SQLite 只读解析失败: {exc}")
