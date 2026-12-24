from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from adapters.base import AdapterResult, Conversation, Message, Session, ToolCall, Usage
from .schema import SCHEMA


def compute_sha256(path: Path, chunk_size: int = 65536) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class Database:
    def __init__(self, path: str | Path = "agent_wrapped.db"):
        self.path = Path(path)
        self.con = sqlite3.connect(self.path, check_same_thread=False, timeout=15.0)
        self._lock = threading.RLock()
        self.con.row_factory = sqlite3.Row
        with self._lock:
            self.con.execute("PRAGMA journal_mode=WAL")
            self.con.execute("PRAGMA synchronous=NORMAL")
            self.con.execute("PRAGMA temp_store=MEMORY")
            self.con.execute("PRAGMA busy_timeout=5000")
            self.con.executescript(SCHEMA)
            self._migrate_existing_tables()
            self.con.commit()

    def _migrate_existing_tables(self) -> None:
        conv_cols = {r[1] for r in self.con.execute("PRAGMA table_info(conversations)").fetchall()}
        if "is_active" not in conv_cols:
            self.con.execute("ALTER TABLE conversations ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
        scan_cols = {r[1] for r in self.con.execute("PRAGMA table_info(scan_state)").fetchall()}
        if "is_active" not in scan_cols:
            self.con.execute("ALTER TABLE scan_state ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
        session_cols = {r[1] for r in self.con.execute("PRAGMA table_info(sessions)").fetchall()}
        if "is_active" not in session_cols:
            self.con.execute("ALTER TABLE sessions ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")

    @staticmethod
    def _norm_path(source_file: str | Path) -> str:
        try:
            return str(Path(source_file).resolve())
        except OSError:
            return str(source_file)

    def get_scan_state(self, source_file: str | Path) -> dict[str, Any] | None:
        key = self._norm_path(source_file)
        with self._lock:
            row = self.con.execute("SELECT * FROM scan_state WHERE source_file=?", (key,)).fetchone()
            if not row and str(source_file) != key:
                row = self.con.execute("SELECT * FROM scan_state WHERE source_file=?", (str(source_file),)).fetchone()
            return dict(row) if row else None

    def needs_rescan(
        self,
        source_file: str | Path,
        adapter_name: str = "",
        parser_version: str = "",
    ) -> tuple[bool, str]:
        """Returns (needs_parse, sha256_if_computed_or_cached)."""
        path = Path(source_file)
        key = self._norm_path(path)
        try:
            stat = path.stat()
        except OSError:
            return True, ""

        with self._lock:
            row = self.con.execute("SELECT * FROM scan_state WHERE source_file=?", (key,)).fetchone()
            if not row:
                return True, ""
            if not row["is_active"]:
                return True, ""
            if adapter_name and row["adapter_name"] != adapter_name:
                return True, ""
            if parser_version and row["parser_version"] != parser_version:
                return True, ""
            if row["file_size"] == stat.st_size and abs(float(row["mtime"]) - stat.st_mtime) < 1e-6:
                return False, row["sha256"]

            # Size or mtime changed: verify content hash before re-parsing
            try:
                digest = compute_sha256(path)
            except OSError:
                return True, ""
            if digest and row["sha256"] == digest:
                self.con.execute(
                    "UPDATE scan_state SET mtime=?, file_size=?, last_scanned_at=?, is_active=1 WHERE source_file=?",
                    (stat.st_mtime, stat.st_size, datetime.now(timezone.utc).isoformat(), key),
                )
                self.con.commit()
                return False, digest
            return True, digest

    def is_changed(self, source_file: str | Path, adapter_name: str = "", parser_version: str = "") -> bool:
        changed, _ = self.needs_rescan(source_file, adapter_name=adapter_name, parser_version=parser_version)
        return changed

    def record_scan(
        self,
        source_file: str | Path,
        status: str,
        error: str = "",
        adapter_name: str = "",
        parser_version: str = "",
        sha256: str = "",
    ) -> None:
        path = Path(source_file)
        key = self._norm_path(path)
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            try:
                stat = path.stat()
                file_size = stat.st_size
                mtime = stat.st_mtime
                if not sha256:
                    try:
                        sha256 = compute_sha256(path)
                    except OSError:
                        sha256 = ""
                is_active = 0 if status in {"deleted", "stale"} else 1
            except OSError:
                file_size = 0
                mtime = 0.0
                is_active = 0
                if status == "parsed":
                    status = "deleted"

            self.con.execute(
                """
                INSERT INTO scan_state(
                    source_file, file_size, mtime, sha256, adapter_name,
                    parser_version, last_scanned_at, status, error_message, is_active
                )
                VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(source_file) DO UPDATE SET
                    file_size=excluded.file_size,
                    mtime=excluded.mtime,
                    sha256=excluded.sha256,
                    adapter_name=excluded.adapter_name,
                    parser_version=excluded.parser_version,
                    last_scanned_at=excluded.last_scanned_at,
                    status=excluded.status,
                    error_message=excluded.error_message,
                    is_active=excluded.is_active
                """,
                (key, file_size, mtime, sha256, adapter_name, parser_version, now, status, error, is_active),
            )
            # Keep legacy scan_index in sync
            self.con.execute(
                "INSERT OR REPLACE INTO scan_index(source_file,mtime,size,status,error,scanned_at) VALUES(?,?,?,?,?,?)",
                (key, mtime, file_size, status, error, now),
            )
            self.con.commit()

    def mark_missing_files_stale(
        self,
        scanned_roots: Iterable[str | Path],
        seen_files: Iterable[str | Path],
    ) -> int:
        roots = []
        for root in scanned_roots:
            try:
                roots.append(Path(root).resolve())
            except OSError:
                continue
        if not roots:
            return 0
        seen_norm = {self._norm_path(f).lower() for f in seen_files}
        now = datetime.now(timezone.utc).isoformat()
        marked = 0
        with self._lock:
            rows = self.con.execute("SELECT source_file FROM scan_state WHERE is_active=1").fetchall()
            for row in rows:
                sf = row["source_file"]
                sf_path = Path(sf)
                under_root = False
                for root in roots:
                    try:
                        sf_path.resolve().relative_to(root)
                        under_root = True
                        break
                    except (ValueError, OSError):
                        continue
                if not under_root:
                    continue
                if sf.lower() not in seen_norm and not sf_path.exists():
                    self.con.execute(
                        "UPDATE scan_state SET status='deleted', is_active=0, last_scanned_at=?, error_message='原始文件已删除或移动' WHERE source_file=?",
                        (now, sf),
                    )
                    self.con.execute(
                        "UPDATE sessions SET is_active=0, parse_status='deleted', parse_error='原始文件已删除或移动' WHERE source_file=?",
                        (sf,),
                    )
                    self.con.execute("UPDATE conversations SET is_active=0 WHERE source_file=?", (sf,))
                    marked += 1
            if marked:
                self.con.commit()
        return marked

    def save_adapter_result(
        self,
        source_file: str | Path,
        result: AdapterResult,
        adapter_name: str = "",
        parser_version: str = "",
        sha256: str = "",
    ) -> None:
        """Atomically persist sessions, messages, usages, tool_calls, conversations, and scan_state."""
        key = self._norm_path(source_file)
        effective_adapter = adapter_name or result.adapter_name
        effective_version = parser_version or result.parser_version

        with self._lock:
            # Deactivate previous sessions that belonged ONLY to this source_file and are no longer present
            new_session_ids = {s.session_id for s in result.sessions}
            old_rows = self.con.execute(
                "SELECT session_id FROM sessions WHERE source_file=?", (key,)
            ).fetchall()
            for old in old_rows:
                if old["session_id"] not in new_session_ids:
                    sid = old["session_id"]
                    self.con.execute("DELETE FROM messages WHERE session_id=?", (sid,))
                    self.con.execute("DELETE FROM usages WHERE session_id=?", (sid,))
                    self.con.execute("DELETE FROM tool_calls WHERE session_id=?", (sid,))
                    self.con.execute("DELETE FROM sessions WHERE session_id=?", (sid,))
                    self.con.execute("DELETE FROM conversations WHERE conversation_id=?", (sid,))

            if result.sessions:
                self._upsert_events_locked(
                    sessions=result.sessions,
                    messages=result.messages,
                    usages=result.usages,
                    tool_calls=result.tool_calls,
                    default_source_file=key,
                )
            if result.conversations:
                self._upsert_conversations_locked(result.conversations, default_source_file=key)

            self.record_scan(
                source_file=key,
                status=result.status,
                error=result.error,
                adapter_name=effective_adapter,
                parser_version=effective_version,
                sha256=sha256,
            )

    def _upsert_events_locked(
        self,
        sessions: Iterable[Session],
        messages: Iterable[Message],
        usages: Iterable[Usage],
        tool_calls: Iterable[ToolCall],
        default_source_file: str = "",
    ) -> None:
        session_list = list(sessions)
        msgs_by_sid: dict[str, list[Message]] = {}
        for m in messages:
            msgs_by_sid.setdefault(m.session_id, []).append(m)
        usages_by_sid: dict[str, list[Usage]] = {}
        for u in usages:
            usages_by_sid.setdefault(u.session_id, []).append(u)
        tools_by_sid: dict[str, list[ToolCall]] = {}
        for t in tool_calls:
            tools_by_sid.setdefault(t.session_id, []).append(t)

        for session in session_list:
            sf = self._norm_path(session.source_file or default_source_file) if (session.source_file or default_source_file) else ""
            # Avoid clobbering a richer session (e.g. Cursor globalStorage bubbles) with an empty workspace stub
            existing = self.con.execute(
                "SELECT s.session_id, (SELECT COUNT(*) FROM messages m WHERE m.session_id=s.session_id) AS mcnt FROM sessions s WHERE s.session_id=?",
                (session.session_id,),
            ).fetchone()
            incoming_msgs = msgs_by_sid.get(session.session_id, [])
            if existing and existing["mcnt"] > 0 and len(incoming_msgs) == 0:
                # Only enrich missing project_name / project_path / title if blank
                self.con.execute(
                    """
                    UPDATE sessions SET
                        project_name = CASE WHEN project_name='' THEN ? ELSE project_name END,
                        project_path = CASE WHEN project_path='' THEN ? ELSE project_path END,
                        title = CASE WHEN title='' OR title='Untitled session' THEN ? ELSE title END,
                        is_active = 1
                    WHERE session_id=?
                    """,
                    (session.project_name, session.project_path, session.title, session.session_id),
                )
                continue

            self.con.execute(
                """
                INSERT INTO sessions(
                    session_id, source_agent, title, project_name, project_path,
                    source_file, created_at, updated_at, model, parser_version,
                    parse_status, parse_error, is_active, metadata
                )
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?)
                ON CONFLICT(session_id) DO UPDATE SET
                    source_agent=excluded.source_agent,
                    title=excluded.title,
                    project_name=CASE WHEN excluded.project_name!='' THEN excluded.project_name ELSE sessions.project_name END,
                    project_path=CASE WHEN excluded.project_path!='' THEN excluded.project_path ELSE sessions.project_path END,
                    source_file=excluded.source_file,
                    created_at=excluded.created_at,
                    updated_at=excluded.updated_at,
                    model=excluded.model,
                    parser_version=excluded.parser_version,
                    parse_status=excluded.parse_status,
                    parse_error=excluded.parse_error,
                    is_active=1,
                    metadata=excluded.metadata
                """,
                (
                    session.session_id,
                    session.source_agent,
                    session.title,
                    session.project_name,
                    session.project_path,
                    sf,
                    session.created_at,
                    session.updated_at or session.created_at,
                    session.model or "Unknown",
                    session.parser_version,
                    session.parse_status,
                    session.parse_error,
                    json.dumps(session.metadata, ensure_ascii=False),
                ),
            )

            # Replace messages, usages, and tool_calls cleanly for this session_id
            self.con.execute("DELETE FROM messages WHERE session_id=?", (session.session_id,))
            if incoming_msgs:
                self.con.executemany(
                    """
                    INSERT OR REPLACE INTO messages(session_id, sequence, message_id, role, content, timestamp, model)
                    VALUES(?,?,?,?,?,?,?)
                    """,
                    [
                        (
                            session.session_id,
                            msg.sequence if msg.sequence > 0 else idx,
                            msg.message_id,
                            msg.role,
                            msg.content,
                            msg.timestamp,
                            msg.model,
                        )
                        for idx, msg in enumerate(incoming_msgs, start=1)
                    ],
                )

            self.con.execute("DELETE FROM usages WHERE session_id=?", (session.session_id,))
            session_usages = usages_by_sid.get(session.session_id, [])
            if session_usages:
                self.con.executemany(
                    """
                    INSERT OR REPLACE INTO usages(
                        session_id, message_id, input_tokens, output_tokens,
                        cached_input_tokens, cache_creation_tokens, reasoning_tokens,
                        total_tokens, accuracy_level
                    )
                    VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    [
                        (
                            session.session_id,
                            str(usage.message_id) if usage.message_id else f"event:{idx}",
                            int(usage.input_tokens or 0),
                            int(usage.output_tokens or 0),
                            int(usage.cached_input_tokens or 0),
                            int(usage.cache_creation_tokens or 0),
                            int(usage.reasoning_tokens or 0),
                            int(usage.total_tokens or 0),
                            usage.accuracy_level or "estimated",
                        )
                        for idx, usage in enumerate(session_usages, start=1)
                    ],
                )

            self.con.execute("DELETE FROM tool_calls WHERE session_id=?", (session.session_id,))
            session_tools = tools_by_sid.get(session.session_id, [])
            if session_tools:
                self.con.executemany(
                    """
                    INSERT OR REPLACE INTO tool_calls(
                        session_id, sequence, timestamp, tool_name, input_summary, output_summary, success
                    )
                    VALUES(?,?,?,?,?,?,?)
                    """,
                    [
                        (
                            session.session_id,
                            idx,
                            tc.timestamp,
                            tc.tool_name,
                            tc.input_summary,
                            tc.output_summary,
                            None if tc.success is None else (1 if tc.success else 0),
                        )
                        for idx, tc in enumerate(session_tools, start=1)
                    ],
                )

    def _upsert_conversations_locked(
        self,
        conversations: Iterable[Conversation],
        default_source_file: str = "",
    ) -> None:
        query = """
        INSERT INTO conversations(
            source_agent, source_file, conversation_id, title, created_at, updated_at,
            model, message_count, user_message_count, assistant_message_count,
            input_text, output_text, input_tokens, output_tokens, total_tokens,
            token_is_exact, project_name, tool_calls, code_blocks, attachment_count,
            is_active, metadata
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)
        ON CONFLICT(conversation_id) DO UPDATE SET
            source_agent=excluded.source_agent,
            source_file=excluded.source_file,
            title=excluded.title,
            created_at=excluded.created_at,
            updated_at=excluded.updated_at,
            model=excluded.model,
            message_count=excluded.message_count,
            user_message_count=excluded.user_message_count,
            assistant_message_count=excluded.assistant_message_count,
            input_text=excluded.input_text,
            output_text=excluded.output_text,
            input_tokens=excluded.input_tokens,
            output_tokens=excluded.output_tokens,
            total_tokens=excluded.total_tokens,
            token_is_exact=excluded.token_is_exact,
            project_name=CASE WHEN excluded.project_name!='' THEN excluded.project_name ELSE conversations.project_name END,
            tool_calls=excluded.tool_calls,
            code_blocks=excluded.code_blocks,
            attachment_count=excluded.attachment_count,
            is_active=1,
            metadata=excluded.metadata
        """
        for row in conversations:
            sf = self._norm_path(row.source_file or default_source_file) if (row.source_file or default_source_file) else ""
            existing = self.con.execute(
                "SELECT message_count FROM conversations WHERE conversation_id=?", (row.conversation_id,)
            ).fetchone()
            if existing and existing["message_count"] > 0 and row.message_count == 0:
                continue
            self.con.execute(
                query,
                (
                    row.source_agent,
                    sf,
                    row.conversation_id,
                    row.title,
                    row.created_at,
                    row.updated_at,
                    row.model,
                    row.message_count,
                    row.user_message_count,
                    row.assistant_message_count,
                    row.input_text,
                    row.output_text,
                    row.input_tokens,
                    row.output_tokens,
                    row.total_tokens,
                    int(row.token_is_exact),
                    row.project_name,
                    row.tool_calls,
                    row.code_blocks,
                    row.attachment_count,
                    json.dumps(row.metadata, ensure_ascii=False),
                ),
            )

    def upsert(self, conversations: Iterable[Conversation]) -> None:
        """Backward-compatible upsert that also synchronizes event tables."""
        conv_list = list(conversations)
        if not conv_list:
            return
        result = AdapterResult(conversations=conv_list)
        with self._lock:
            self._upsert_events_locked(
                sessions=result.sessions,
                messages=result.messages,
                usages=result.usages,
                tool_calls=result.tool_calls,
            )
            self._upsert_conversations_locked(conv_list)
            self.con.commit()

    def all_conversations(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            where = "" if include_inactive else "WHERE is_active=1"
            rows = self.con.execute(
                f"SELECT * FROM conversations {where} ORDER BY COALESCE(NULLIF(created_at,''), updated_at) ASC"
            ).fetchall()
            return [dict(row) for row in rows]

    def list_sessions(
        self,
        include_inactive: bool = False,
        agent: str | None = None,
        status: str | None = None,
        search: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query sessions joined with aggregated message, usage, and tool_call metrics."""
        clauses: list[str] = []
        params: list[Any] = []
        if not include_inactive:
            clauses.append("s.is_active = 1")
        if agent and agent != "全部":
            clauses.append("s.source_agent = ?")
            params.append(agent)
        if status and status != "全部":
            clauses.append("s.parse_status = ?")
            params.append(status)
        if search:
            clauses.append("(LOWER(s.title) LIKE ? OR LOWER(s.project_name) LIKE ? OR LOWER(s.session_id) LIKE ?)")
            term = f"%{search.strip().lower()}%"
            params.extend([term, term, term])
        if start_date:
            clauses.append("COALESCE(NULLIF(s.created_at,''), s.updated_at) >= ?")
            params.append(start_date)
        if end_date:
            # Inclusive end date (YYYY-MM-DD -> end of day)
            end_val = end_date + "T23:59:59+99:99" if len(end_date) == 10 else end_date
            clauses.append("COALESCE(NULLIF(s.created_at,''), s.updated_at) <= ?")
            params.append(end_val)

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"""
        SELECT
            s.*,
            COALESCE(m.message_count, 0) AS message_count,
            COALESCE(m.user_message_count, 0) AS user_message_count,
            COALESCE(m.assistant_message_count, 0) AS assistant_message_count,
            COALESCE(u.input_tokens, 0) AS input_tokens,
            COALESCE(u.output_tokens, 0) AS output_tokens,
            COALESCE(u.cached_input_tokens, 0) AS cached_input_tokens,
            COALESCE(u.cache_creation_tokens, 0) AS cache_creation_tokens,
            COALESCE(u.reasoning_tokens, 0) AS reasoning_tokens,
            COALESCE(u.total_tokens, 0) AS total_tokens,
            COALESCE(u.accuracy_level, 'estimated') AS accuracy_level,
            COALESCE(t.tool_call_count, 0) AS tool_call_count
        FROM sessions s
        LEFT JOIN (
            SELECT
                session_id,
                COUNT(*) AS message_count,
                SUM(CASE WHEN role='user' THEN 1 ELSE 0 END) AS user_message_count,
                SUM(CASE WHEN role='assistant' THEN 1 ELSE 0 END) AS assistant_message_count
            FROM messages
            GROUP BY session_id
        ) m ON m.session_id = s.session_id
        LEFT JOIN (
            SELECT
                session_id,
                SUM(input_tokens) AS input_tokens,
                SUM(output_tokens) AS output_tokens,
                SUM(cached_input_tokens) AS cached_input_tokens,
                SUM(cache_creation_tokens) AS cache_creation_tokens,
                SUM(reasoning_tokens) AS reasoning_tokens,
                SUM(total_tokens) AS total_tokens,
                CASE
                    WHEN SUM(CASE WHEN accuracy_level='exact' THEN 1 ELSE 0 END) > 0 THEN 'exact'
                    WHEN SUM(CASE WHEN accuracy_level='partial' THEN 1 ELSE 0 END) > 0 THEN 'partial'
                    ELSE 'estimated'
                END AS accuracy_level
            FROM usages
            GROUP BY session_id
        ) u ON u.session_id = s.session_id
        LEFT JOIN (
            SELECT session_id, COUNT(*) AS tool_call_count
            FROM tool_calls
            GROUP BY session_id
        ) t ON t.session_id = s.session_id
        {where_sql}
        ORDER BY COALESCE(NULLIF(s.updated_at,''), s.created_at) DESC, s.session_id ASC
        """
        with self._lock:
            return [dict(r) for r in self.con.execute(sql, params).fetchall()]

    def get_session_detail(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            s_row = self.con.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            if not s_row:
                return None
            msgs = [
                dict(r)
                for r in self.con.execute(
                    "SELECT * FROM messages WHERE session_id=? ORDER BY sequence ASC", (session_id,)
                ).fetchall()
            ]
            usages = [
                dict(r)
                for r in self.con.execute(
                    "SELECT * FROM usages WHERE session_id=? ORDER BY id ASC", (session_id,)
                ).fetchall()
            ]
            tools = [
                dict(r)
                for r in self.con.execute(
                    "SELECT * FROM tool_calls WHERE session_id=? ORDER BY sequence ASC", (session_id,)
                ).fetchall()
            ]
            return {
                "session": dict(s_row),
                "messages": msgs,
                "usages": usages,
                "tool_calls": tools,
            }

    def top_tools(self, limit: int = 8) -> dict[str, int]:
        with self._lock:
            rows = self.con.execute(
                """
                SELECT tc.tool_name, COUNT(*) AS cnt
                FROM tool_calls tc
                INNER JOIN sessions s ON s.session_id = tc.session_id
                WHERE s.is_active = 1 AND tc.tool_name != ''
                GROUP BY tc.tool_name
                ORDER BY cnt DESC, tc.tool_name ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return {str(r["tool_name"]): int(r["cnt"]) for r in rows}

    def top_models(self, limit: int = 8) -> list[str]:
        """Top models by assistant message count (sessions.model may hold agent-name fallbacks)."""
        with self._lock:
            rows = self.con.execute(
                """
                SELECT m.model, COUNT(*) AS cnt
                FROM messages m
                JOIN sessions s ON s.session_id = m.session_id
                WHERE s.is_active = 1
                  AND m.role = 'assistant'
                  AND m.model IS NOT NULL
                  AND TRIM(m.model) != ''
                  AND LOWER(m.model) NOT IN ('unknown', 'default', '<synthetic>')
                  AND m.model NOT LIKE 'MODEL\\_PLACEHOLDER\\_%' ESCAPE '\\'
                  AND LOWER(m.model) != LOWER(s.source_agent)
                GROUP BY m.model
                ORDER BY cnt DESC, m.model ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [str(r["model"]) for r in rows]

    def list_scan_states(self, include_inactive: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            where = "" if include_inactive else "WHERE is_active=1"
            rows = self.con.execute(
                f"SELECT * FROM scan_state {where} ORDER BY last_scanned_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def last_scanned_at(self) -> str:
        with self._lock:
            row = self.con.execute("SELECT MAX(last_scanned_at) AS ts FROM scan_state").fetchone()
            return str(row["ts"] or "") if row else ""

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self.con.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
            if not row:
                return default
            try:
                return json.loads(row["value"])
            except json.JSONDecodeError:
                return row["value"]

    def set_setting(self, key: str, value: Any) -> None:
        with self._lock:
            self.con.execute(
                "INSERT OR REPLACE INTO app_settings(key, value) VALUES(?, ?)",
                (key, json.dumps(value, ensure_ascii=False)),
            )
            self.con.commit()

    def clear_index(self) -> None:
        with self._lock:
            for table in ("messages", "usages", "tool_calls", "sessions", "conversations", "scan_state", "scan_index"):
                self.con.execute(f"DELETE FROM {table}")
            self.con.commit()

    def close(self) -> None:
        with self._lock:
            self.con.close()
