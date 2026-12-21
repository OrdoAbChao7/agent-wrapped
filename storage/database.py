from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from adapters.base import Conversation
from .schema import SCHEMA


class Database:
    def __init__(self, path: str | Path = "agent_wrapped.db"):
        self.path = Path(path)
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self._lock = threading.RLock()
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        self.con.commit()

    def is_changed(self, source_file: str) -> bool:
        with self._lock:
            path = Path(source_file)
            try:
                stat = path.stat()
            except OSError:
                return True
            row = self.con.execute("SELECT mtime, size FROM scan_index WHERE source_file=?", (source_file,)).fetchone()
            return not row or row[0] != stat.st_mtime or row[1] != stat.st_size

    def record_scan(self, source_file: str, status: str, error: str = "") -> None:
        with self._lock:
            try:
                stat = Path(source_file).stat()
                self.con.execute("INSERT OR REPLACE INTO scan_index(source_file,mtime,size,status,error,scanned_at) VALUES(?,?,?,?,?,?)", (source_file, stat.st_mtime, stat.st_size, status, error, datetime.now(timezone.utc).isoformat()))
                self.con.commit()
            except OSError:
                pass

    def upsert(self, conversations: Iterable[Conversation]) -> None:
        with self._lock:
            query = """INSERT INTO conversations(source_agent,source_file,conversation_id,title,created_at,updated_at,model,message_count,user_message_count,assistant_message_count,input_text,output_text,input_tokens,output_tokens,total_tokens,token_is_exact,project_name,tool_calls,code_blocks,attachment_count,metadata) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(conversation_id) DO UPDATE SET source_agent=excluded.source_agent,source_file=excluded.source_file,title=excluded.title,created_at=excluded.created_at,updated_at=excluded.updated_at,model=excluded.model,message_count=excluded.message_count,user_message_count=excluded.user_message_count,assistant_message_count=excluded.assistant_message_count,input_text=excluded.input_text,output_text=excluded.output_text,input_tokens=excluded.input_tokens,output_tokens=excluded.output_tokens,total_tokens=excluded.total_tokens,token_is_exact=excluded.token_is_exact,project_name=excluded.project_name,tool_calls=excluded.tool_calls,code_blocks=excluded.code_blocks,attachment_count=excluded.attachment_count,metadata=excluded.metadata"""
            for row in conversations:
                self.con.execute(query, (row.source_agent, row.source_file, row.conversation_id, row.title, row.created_at, row.updated_at, row.model, row.message_count, row.user_message_count, row.assistant_message_count, row.input_text, row.output_text, row.input_tokens, row.output_tokens, row.total_tokens, int(row.token_is_exact), row.project_name, row.tool_calls, row.code_blocks, row.attachment_count, json.dumps(row.metadata, ensure_ascii=False)))
            self.con.commit()

    def all_conversations(self) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self.con.execute("SELECT * FROM conversations ORDER BY COALESCE(created_at,updated_at) ASC").fetchall()]

    def close(self) -> None:
        self.con.close()
