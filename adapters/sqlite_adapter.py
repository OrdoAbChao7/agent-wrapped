from __future__ import annotations

import sqlite3
from pathlib import Path

from analysis.tokenizer import estimate_tokens
from .base import AdapterResult, BaseAdapter, Conversation, DetectionResult


class SQLiteAdapter(BaseAdapter):
    agent_name = "Other / Generic"
    adapter_name = "generic_sqlite"
    parser_version = "2.0.0"
    supported = False

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        if path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
            return DetectionResult(False, self.agent_name, 0.0, "非 SQLite 文件")
        head = self.read_preview(path, preview, max_bytes=32)
        if head.startswith(b"SQLite format 3\x00"):
            return DetectionResult(True, self.agent_name, 0.3, "通用 SQLite 数据库", "generic_sqlite")
        return DetectionResult(False, self.agent_name, 0.0, "无效 SQLite 文件头")

    def parse(self, path: Path) -> AdapterResult:
        conversations: list[Conversation] = []
        con: sqlite3.Connection | None = None
        try:
            con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
            con.execute("PRAGMA query_only = ON")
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
                    conversations.append(
                        Conversation(
                            source_agent=self.agent_name,
                            source_file=str(path),
                            conversation_id=f"{path.resolve()}::{table}",
                            title=table,
                            message_count=len(rows),
                            input_text=joined,
                            total_tokens=estimate_tokens(joined),
                            input_tokens=estimate_tokens(joined),
                            token_is_exact=False,
                            metadata={"table": table, "columns": cols},
                        )
                    )
            return AdapterResult(
                conversations=conversations,
                status="parsed" if conversations else "unparsed",
                error="" if conversations else "未找到可识别的文本列",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
        except (sqlite3.Error, OSError) as exc:
            return AdapterResult(
                status="error",
                error=f"SQLite 只读解析失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
        finally:
            if con is not None:
                con.close()
