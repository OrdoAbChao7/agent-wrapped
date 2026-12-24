from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

from analysis.tokenizer import estimate_tokens
from .base import (
    AdapterResult,
    BaseAdapter,
    DetectionResult,
    Message,
    NormalizedEvents,
    Session,
    ToolCall,
    Usage,
)

SQLITE_HEADER = b"SQLite format 3\x00"


class OpenCodeAdapter(BaseAdapter):
    agent_name = "OpenCode"
    adapter_name = "opencode"
    parser_version = "2.1.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        dirs: list[Path] = []
        if os.environ.get("OPENCODE_DATA_DIR"):
            dirs.append(Path(os.environ["OPENCODE_DATA_DIR"]).expanduser())
        if os.environ.get("XDG_DATA_HOME"):
            dirs.append(Path(os.environ["XDG_DATA_HOME"]).expanduser() / "opencode")
        dirs.append(home / ".local" / "share" / "opencode")
        if sys.platform.startswith("win"):
            local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
            appdata = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
            dirs.extend([local / "opencode", appdata / "opencode"])
        elif sys.platform == "darwin":
            dirs.append(home / "Library" / "Application Support" / "opencode")
        return dirs

    def _iter_candidate_files(self, root: Path, excluded_norm: set[str]) -> list[Path]:
        candidates: list[Path] = []
        try:
            for item in sorted(root.iterdir()):
                if not item.is_file() or item.is_symlink():
                    continue
                low = item.name.lower()
                if low.endswith((".backup", ".bak", "-wal", "-shm")):
                    continue
                if low == "opencode.db" or (low.startswith("opencode") and item.suffix.lower() in {".db", ".sqlite", ".sqlite3"}):
                    candidates.append(item)
        except OSError:
            pass
        return candidates

    @staticmethod
    def _open_readonly(path: Path) -> sqlite3.Connection:
        uri = path.resolve().as_uri()
        try:
            con = sqlite3.connect(f"{uri}?mode=ro", uri=True, timeout=2.0)
            con.execute("PRAGMA query_only = ON")
            con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            return con
        except sqlite3.OperationalError:
            con = sqlite3.connect(f"{uri}?mode=ro&immutable=1", uri=True, timeout=2.0)
            con.execute("PRAGMA query_only = ON")
            return con

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        if path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
            return DetectionResult(False, self.agent_name, 0.0, "非 SQLite 文件")
        head = self.read_preview(path, preview, max_bytes=32)
        if not head.startswith(SQLITE_HEADER):
            return DetectionResult(False, self.agent_name, 0.0, "缺少 SQLite 文件头")

        con: sqlite3.Connection | None = None
        try:
            con = self._open_readonly(path)
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if {"session", "message", "part"}.issubset(tables):
                cols = {r[1] for r in con.execute("PRAGMA table_info(session)").fetchall()}
                if {"id", "title", "time_created"}.issubset(cols):
                    return DetectionResult(
                        matched=True,
                        agent_name=self.agent_name,
                        confidence=0.98,
                        reason="命中 OpenCode SQLite (session/message/part)",
                        file_format="opencode_sqlite",
                    )
        except (sqlite3.Error, OSError):
            return DetectionResult(False, self.agent_name, 0.0, "SQLite 只读探测失败")
        finally:
            if con is not None:
                con.close()
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 OpenCode 表结构")

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        return NormalizedEvents()

    def parse(self, path: Path) -> AdapterResult:
        con: sqlite3.Connection | None = None
        try:
            con = self._open_readonly(path)
            con.row_factory = sqlite3.Row

            session_cols = {r[1] for r in con.execute("PRAGMA table_info(session)").fetchall()}
            sess_rows = con.execute("SELECT * FROM session").fetchall()
            if not sess_rows:
                return AdapterResult(
                    status="unparsed",
                    error="OpenCode 数据库中无会话记录",
                    adapter_name=self.adapter_name,
                    parser_version=self.parser_version,
                )

            # Group text & tool parts by message_id and session_id
            parts_by_msg: dict[str, list[str]] = {}
            tools_by_sid: dict[str, list[ToolCall]] = {}
            for row in con.execute("SELECT id, message_id, session_id, time_created, data FROM part ORDER BY time_created ASC, id ASC"):
                try:
                    pdata = json.loads(row["data"]) if isinstance(row["data"], str) else {}
                except json.JSONDecodeError:
                    continue
                if not isinstance(pdata, dict):
                    continue
                ptype = str(pdata.get("type") or "")
                raw_sid = str(row["session_id"] or "")
                sid = f"opencode:{raw_sid}"
                mid = str(row["message_id"] or "")
                if ptype == "text":
                    txt = self.safe_text(pdata.get("text")).strip()
                    if txt:
                        parts_by_msg.setdefault(mid, []).append(txt)
                elif ptype == "tool":
                    state = pdata.get("state") if isinstance(pdata.get("state"), dict) else {}
                    st_str = str(state.get("status") or "").lower()
                    success: bool | None = None
                    if st_str in {"completed", "success", "done"}:
                        success = True
                    elif st_str in {"error", "failed"}:
                        success = False
                    tools_by_sid.setdefault(sid, []).append(
                        ToolCall(
                            session_id=sid,
                            timestamp=self.iso_from(row["time_created"]),
                            tool_name=str(pdata.get("tool") or "opencode_tool"),
                            input_summary=self.summarize_value(state.get("input")),
                            output_summary=self.summarize_value(state.get("output") or state.get("error")),
                            success=success,
                            call_id=str(pdata.get("callID") or row["id"]),
                        )
                    )

            msgs_by_sid: dict[str, list[Message]] = {}
            usages_by_sid: dict[str, list[Usage]] = {}
            models_by_sid: dict[str, str] = {}

            for row in con.execute("SELECT id, session_id, time_created, data FROM message ORDER BY time_created ASC, id ASC"):
                try:
                    mdata = json.loads(row["data"]) if isinstance(row["data"], str) else {}
                except json.JSONDecodeError:
                    continue
                if not isinstance(mdata, dict):
                    continue
                raw_sid = str(row["session_id"] or "")
                sid = f"opencode:{raw_sid}"
                mid = str(row["id"] or "")
                role = str(mdata.get("role") or "assistant").lower()
                if role not in {"user", "assistant"}:
                    role = "assistant"

                model_raw = mdata.get("modelID") or ""
                if not model_raw and isinstance(mdata.get("model"), dict):
                    model_raw = mdata["model"].get("modelID") or ""
                elif not model_raw and isinstance(mdata.get("model"), str):
                    model_raw = mdata["model"]
                model = str(model_raw or "")
                if model:
                    models_by_sid[sid] = model

                ts = self.iso_from(row["time_created"])
                text = "\n".join(parts_by_msg.get(mid, [])).strip()
                if text:
                    s_list = msgs_by_sid.setdefault(sid, [])
                    s_list.append(
                        Message(
                            session_id=sid,
                            sequence=len(s_list) + 1,
                            role=role,
                            content=text,
                            timestamp=ts,
                            model=model,
                            message_id=mid,
                        )
                    )

                tok = mdata.get("tokens")
                if isinstance(tok, dict):
                    try:
                        in_t = int(tok.get("input") or 0)
                        out_t = int(tok.get("output") or 0)
                        reason_t = int(tok.get("reasoning") or 0)
                        cache = tok.get("cache") if isinstance(tok.get("cache"), dict) else {}
                        cache_r = int(cache.get("read") or 0)
                        cache_w = int(cache.get("write") or 0)
                        total_t = int(tok.get("total") or (in_t + out_t + reason_t + cache_r + cache_w))
                        if total_t > 0:
                            usages_by_sid.setdefault(sid, []).append(
                                Usage(
                                    session_id=sid,
                                    message_id=mid,
                                    input_tokens=in_t,
                                    output_tokens=out_t,
                                    cached_input_tokens=cache_r,
                                    cache_creation_tokens=cache_w,
                                    reasoning_tokens=reason_t,
                                    total_tokens=total_t,
                                    accuracy_level="exact",
                                )
                            )
                    except (TypeError, ValueError):
                        pass

            sessions: list[Session] = []
            all_messages: list[Message] = []
            all_usages: list[Usage] = []
            all_tools: list[ToolCall] = []

            for srow in sess_rows:
                raw_sid = str(srow["id"])
                sid = f"opencode:{raw_sid}"
                s_msgs = msgs_by_sid.get(sid, [])
                s_tools = tools_by_sid.get(sid, [])
                s_usages = usages_by_sid.get(sid, [])

                if not s_usages and "tokens_input" in session_cols:
                    in_t = int(srow["tokens_input"] or 0)
                    out_t = int(srow["tokens_output"] or 0)
                    reason_t = int(srow["tokens_reasoning"] or 0) if "tokens_reasoning" in session_cols else 0
                    cache_r = int(srow["tokens_cache_read"] or 0) if "tokens_cache_read" in session_cols else 0
                    cache_w = int(srow["tokens_cache_write"] or 0) if "tokens_cache_write" in session_cols else 0
                    tot = in_t + out_t + reason_t + cache_r + cache_w
                    if tot > 0:
                        s_usages = [
                            Usage(
                                session_id=sid,
                                message_id="session_total",
                                input_tokens=in_t,
                                output_tokens=out_t,
                                cached_input_tokens=cache_r,
                                cache_creation_tokens=cache_w,
                                reasoning_tokens=reason_t,
                                total_tokens=tot,
                                accuracy_level="exact",
                            )
                        ]

                if not s_msgs and not s_tools and not s_usages:
                    continue

                if not s_usages and s_msgs:
                    in_est = estimate_tokens("\n".join(m.content for m in s_msgs if m.role == "user"))
                    out_est = estimate_tokens("\n".join(m.content for m in s_msgs if m.role != "user"))
                    s_usages = [
                        Usage(
                            session_id=sid,
                            message_id="session_estimate",
                            input_tokens=in_est,
                            output_tokens=out_est,
                            total_tokens=in_est + out_est,
                            accuracy_level="estimated",
                        )
                    ]

                proj_path = str(srow["directory"] or "") if "directory" in session_cols else ""
                proj_name = self.project_name_from_path(proj_path)
                title = self.safe_text(srow["title"]).strip()
                if not title:
                    first_user = next((m.content for m in s_msgs if m.role == "user" and m.content.strip()), "")
                    title = first_user[:100].replace("\n", " ").strip() or f"OpenCode {raw_sid[:8]}"
                model = models_by_sid.get(sid) or (str(srow["model"] or "") if "model" in session_cols else "") or "Unknown"

                sessions.append(
                    Session(
                        source_agent=self.agent_name,
                        session_id=sid,
                        title=title[:200],
                        project_name=proj_name,
                        project_path=proj_path,
                        source_file=str(path),
                        created_at=self.iso_from(srow["time_created"]),
                        updated_at=self.iso_from(srow["time_updated"] if "time_updated" in session_cols else srow["time_created"]),
                        model=model,
                        parser_version=self.parser_version,
                        parse_status="parsed",
                    )
                )
                all_messages.extend(s_msgs)
                all_usages.extend(s_usages)
                all_tools.extend(s_tools)

            return AdapterResult(
                sessions=sessions,
                messages=all_messages,
                usages=all_usages,
                tool_calls=all_tools,
                status="parsed" if sessions else "unparsed",
                error="" if sessions else "OpenCode 数据库中无有效对话",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
        except (sqlite3.Error, OSError) as exc:
            return AdapterResult(
                status="error",
                error=f"OpenCode SQLite 只读解析失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
        finally:
            if con is not None:
                con.close()
