from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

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


class CursorAdapter(BaseAdapter):
    agent_name = "Cursor"
    adapter_name = "cursor"
    parser_version = "2.0.0"
    supported = True

    def data_dirs(self) -> list[Path]:
        home = Path.home()
        dirs: list[Path] = []
        for env_key in ("CURSOR_USER_DATA_DIR", "CURSOR_DATA_DIR"):
            custom = os.environ.get(env_key, "").strip()
            if custom:
                cbase = Path(custom).expanduser()
                dirs.extend([cbase / "User" / "globalStorage", cbase / "User" / "workspaceStorage"])
                dirs.extend([cbase / "globalStorage", cbase / "workspaceStorage"])

        app_names = ("Cursor", "Cursor - Insiders")
        if sys.platform.startswith("win"):
            appdata = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
            bases = [appdata / name / "User" for name in app_names]
        elif sys.platform == "darwin":
            sup = home / "Library" / "Application Support"
            bases = [sup / name / "User" for name in app_names]
        else:
            bases = []
            xdg_cfg = os.environ.get("XDG_CONFIG_HOME", "").strip()
            if xdg_cfg:
                bases.extend(Path(xdg_cfg).expanduser() / name / "User" for name in app_names)
            bases.extend(home / ".config" / name / "User" for name in app_names)

        for base in bases:
            dirs.extend([base / "globalStorage", base / "workspaceStorage"])
        return dirs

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
            for name in files:
                low = name.lower()
                if low == "state.vscdb" or (low.endswith((".vscdb", ".db", ".sqlite", ".sqlite3")) and not low.endswith(".backup")):
                    candidates.append(current_path / name)
        return candidates

    @staticmethod
    def _open_readonly(path: Path) -> sqlite3.Connection:
        """Open SQLite strictly read-only without touching or creating WAL/SHM files."""
        uri = path.resolve().as_uri()
        try:
            con = sqlite3.connect(f"{uri}?mode=ro", uri=True, timeout=2.0)
            con.execute("PRAGMA query_only = ON")
            # Quick read check in case DB is busy/locked
            con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            return con
        except sqlite3.OperationalError:
            # Fallback to immutable read-only snapshot if locked by active Cursor process
            con = sqlite3.connect(f"{uri}?mode=ro&immutable=1", uri=True, timeout=2.0)
            con.execute("PRAGMA query_only = ON")
            return con

    @staticmethod
    def _decode_json(raw: Any) -> Any:
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="ignore")
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return None
        return raw

    @staticmethod
    def _read_workspace_project(db_path: Path) -> tuple[str, str]:
        ws_json = db_path.parent / "workspace.json"
        if not ws_json.exists() or ws_json.is_symlink():
            return "", ""
        try:
            data = json.loads(ws_json.read_text(encoding="utf-8", errors="ignore"))
        except (OSError, json.JSONDecodeError):
            return "", ""
        folder = data.get("folder") if isinstance(data, dict) else ""
        if not isinstance(folder, str) or not folder:
            return "", ""
        parsed = urlparse(folder)
        if parsed.scheme == "file":
            p = unquote(parsed.path)
            if len(p) >= 3 and p[0] == "/" and p[2] == ":":
                p = p[1:]
            return p, BaseAdapter.project_name_from_path(p)
        return folder, BaseAdapter.project_name_from_path(folder)

    def detect(self, path: Path, preview: bytes | None = None) -> DetectionResult:
        low = path.name.lower()
        if low.endswith(".backup") or low.endswith(".bak"):
            return DetectionResult(False, self.agent_name, 0.0, "跳过备份文件")
        if path.suffix.lower() not in {".vscdb", ".db", ".sqlite", ".sqlite3"}:
            return DetectionResult(False, self.agent_name, 0.0, "非 SQLite 文件")

        head = self.read_preview(path, preview, max_bytes=32)
        if not head.startswith(SQLITE_HEADER):
            return DetectionResult(False, self.agent_name, 0.0, "缺少 SQLite 文件头")

        con: sqlite3.Connection | None = None
        try:
            con = self._open_readonly(path)
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "cursorDiskKV" in tables:
                hit = con.execute(
                    "SELECT 1 FROM cursorDiskKV WHERE key LIKE 'composerData:%' OR key LIKE 'bubbleId:%' LIMIT 1"
                ).fetchone()
                if hit:
                    return DetectionResult(
                        matched=True,
                        agent_name=self.agent_name,
                        confidence=0.98,
                        reason="命中 Cursor cursorDiskKV (composerData/bubbleId)",
                        file_format="cursor_global_vscdb",
                    )
            if "ItemTable" in tables:
                hit = con.execute(
                    "SELECT key FROM ItemTable WHERE key IN ('composer.composerData', 'workbench.panel.aichat.view.aichat.chatdata', 'aiService.prompts', 'aiService.generations') LIMIT 1"
                ).fetchone()
                if hit:
                    return DetectionResult(
                        matched=True,
                        agent_name=self.agent_name,
                        confidence=0.92,
                        reason=f"命中 Cursor ItemTable ({hit[0]})",
                        file_format="cursor_workspace_vscdb",
                    )
        except (sqlite3.Error, OSError):
            return DetectionResult(False, self.agent_name, 0.0, "SQLite 只读探测失败")
        finally:
            if con is not None:
                con.close()
        return DetectionResult(False, self.agent_name, 0.0, "未匹配 Cursor SQLite 表结构")

    def normalize(self, raw_record: Any, **context: Any) -> NormalizedEvents:
        events = NormalizedEvents()
        if not isinstance(raw_record, dict):
            return events

        session_id = str(context.get("session_id") or "")
        seq = int(context.get("sequence", 0))
        btype = raw_record.get("type")
        role = "user" if btype == 1 else ("assistant" if btype == 2 else str(raw_record.get("role", "")).lower())
        if role not in {"user", "assistant"}:
            role = "assistant"
        ts = self.iso_from(raw_record.get("createdAt") or raw_record.get("timestamp"))
        model_info = raw_record.get("modelInfo")
        model = str(model_info.get("modelName") or "") if isinstance(model_info, dict) else ""
        if model:
            events.session_updates["model"] = model
        if ts:
            events.session_updates["timestamp"] = ts

        text = self.safe_text(raw_record.get("text")).strip()
        if not text and raw_record.get("richText"):
            text = self.safe_text(raw_record.get("richText")).strip()
        bubble_id = str(raw_record.get("bubbleId") or f"bubble:{seq}")

        if text:
            events.messages.append(
                Message(
                    session_id=session_id,
                    sequence=seq,
                    role=role,
                    content=text,
                    timestamp=ts,
                    model=model,
                    message_id=bubble_id,
                )
            )

        tc_obj = raw_record.get("tokenCount")
        if isinstance(tc_obj, dict):
            try:
                in_tok = int(tc_obj.get("inputTokens") or 0)
                out_tok = int(tc_obj.get("outputTokens") or 0)
                if in_tok + out_tok > 0:
                    events.usages.append(
                        Usage(
                            session_id=session_id,
                            message_id=bubble_id,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            total_tokens=in_tok + out_tok,
                            accuracy_level="exact",
                        )
                    )
            except (TypeError, ValueError):
                pass

        tfd = raw_record.get("toolFormerData")
        if isinstance(tfd, dict) and tfd.get("name"):
            status_raw = str(tfd.get("status") or "").lower()
            success: bool | None = None
            if status_raw in {"completed", "success", "succeeded"}:
                success = True
            elif status_raw in {"error", "failed", "cancelled", "canceled"}:
                success = False
            events.tool_calls.append(
                ToolCall(
                    session_id=session_id,
                    timestamp=ts,
                    tool_name=str(tfd.get("name")),
                    input_summary=self.summarize_value(tfd.get("params") or tfd.get("rawArgs")),
                    output_summary=self.summarize_value(tfd.get("result")),
                    success=success,
                    call_id=str(tfd.get("toolCallId") or ""),
                )
            )
        return events

    def _parse_global_kv(self, con: sqlite3.Connection, path: Path) -> AdapterResult:
        composers: dict[str, dict[str, Any]] = {}
        bubbles_by_composer: dict[str, dict[str, dict[str, Any]]] = {}

        for key, val in con.execute(
            "SELECT key, value FROM cursorDiskKV WHERE key LIKE 'composerData:%' OR key LIKE 'bubbleId:%'"
        ):
            data = self._decode_json(val)
            if not isinstance(data, dict):
                continue
            if key.startswith("composerData:"):
                cid = key.split(":", 1)[1]
                composers[cid] = data
            elif key.startswith("bubbleId:"):
                parts = key.split(":")
                if len(parts) >= 3:
                    cid, bid = parts[1], parts[2]
                    bubbles_by_composer.setdefault(cid, {})[bid] = data

        sessions: list[Session] = []
        all_messages: list[Message] = []
        all_usages: list[Usage] = []
        all_tools: list[ToolCall] = []

        all_cids = sorted(set(composers.keys()) | set(bubbles_by_composer.keys()))
        for cid in all_cids:
            cdata = composers.get(cid, {})
            bubble_map = bubbles_by_composer.get(cid, {})
            ordered_bubbles: list[dict[str, Any]] = []

            headers = cdata.get("fullConversationHeadersOnly")
            if isinstance(headers, list) and headers:
                for hdr in headers:
                    if not isinstance(hdr, dict):
                        continue
                    bid = str(hdr.get("bubbleId") or "")
                    if bid in bubble_map:
                        b = dict(bubble_map[bid])
                        if "type" not in b and "type" in hdr:
                            b["type"] = hdr["type"]
                        ordered_bubbles.append(b)
            elif isinstance(cdata.get("conversation"), list) and cdata["conversation"]:
                ordered_bubbles = [b for b in cdata["conversation"] if isinstance(b, dict)]
            elif bubble_map:
                ordered_bubbles = sorted(
                    bubble_map.values(),
                    key=lambda b: str(b.get("createdAt") or b.get("bubbleId") or ""),
                )

            sid = f"cursor:{cid}"
            s_msgs: list[Message] = []
            s_usages: list[Usage] = []
            s_tools: list[ToolCall] = []

            model_cfg = cdata.get("modelConfig")
            model = str(model_cfg.get("modelName") or "Unknown") if isinstance(model_cfg, dict) else "Unknown"
            created_at = self.iso_from(cdata.get("createdAt"))
            updated_at = self.iso_from(cdata.get("lastUpdatedAt") or cdata.get("updatedAt")) or created_at

            for idx, bubble in enumerate(ordered_bubbles, start=1):
                ev = self.normalize(bubble, session_id=sid, sequence=idx)
                if ev.session_updates.get("model") and model == "Unknown":
                    model = ev.session_updates["model"]
                ts = ev.session_updates.get("timestamp", "")
                if ts:
                    if not created_at or ts < created_at:
                        created_at = ts
                    if not updated_at or ts > updated_at:
                        updated_at = ts
                s_msgs.extend(ev.messages)
                s_usages.extend(ev.usages)
                s_tools.extend(ev.tool_calls)

            if not s_msgs and not s_tools:
                continue

            for idx, m in enumerate(s_msgs, start=1):
                m.sequence = idx

            if not s_usages and s_msgs:
                in_text = "\n".join(m.content for m in s_msgs if m.role == "user")
                out_text = "\n".join(m.content for m in s_msgs if m.role != "user")
                in_est = estimate_tokens(in_text)
                out_est = estimate_tokens(out_text)
                s_usages.append(
                    Usage(
                        session_id=sid,
                        message_id="session_estimate",
                        input_tokens=in_est,
                        output_tokens=out_est,
                        total_tokens=in_est + out_est,
                        accuracy_level="estimated",
                    )
                )

            title = self.safe_text(cdata.get("name") or cdata.get("text")).strip()
            if not title:
                first_user = next((m.content for m in s_msgs if m.role == "user" and m.content.strip()), "")
                title = first_user[:100].replace("\n", " ").strip() or f"Cursor {cid[:8]}"

            sessions.append(
                Session(
                    source_agent=self.agent_name,
                    session_id=sid,
                    title=title[:200],
                    project_name="",
                    project_path="",
                    source_file=str(path),
                    created_at=created_at,
                    updated_at=updated_at or created_at,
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
            error="" if sessions else "cursorDiskKV 中未包含非空对话",
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )

    def _parse_workspace_items(self, con: sqlite3.Connection, path: Path) -> AdapterResult:
        project_path, project_name = self._read_workspace_project(path)
        rows = dict(
            con.execute(
                "SELECT key, value FROM ItemTable WHERE key IN ('composer.composerData', 'workbench.panel.aichat.view.aichat.chatdata', 'aiService.prompts', 'aiService.generations')"
            ).fetchall()
        )
        sessions: list[Session] = []
        all_messages: list[Message] = []
        all_usages: list[Usage] = []

        # 1. Legacy aichat tabs (has full bubbles inline)
        if "workbench.panel.aichat.view.aichat.chatdata" in rows:
            data = self._decode_json(rows["workbench.panel.aichat.view.aichat.chatdata"])
            tabs = data.get("tabs", []) if isinstance(data, dict) else []
            for idx, tab in enumerate(tabs):
                if not isinstance(tab, dict):
                    continue
                tid = str(tab.get("tabId") or f"{path.parent.name}-tab-{idx}")
                sid = f"cursor:{tid}"
                bubbles = tab.get("bubbles") or []
                s_msgs: list[Message] = []
                for b_idx, b in enumerate(bubbles, start=1):
                    if not isinstance(b, dict):
                        continue
                    raw_text = self.safe_text(b.get("text") or b.get("rawText")).strip()
                    if not raw_text:
                        continue
                    role = "user" if str(b.get("type", "")).lower() == "user" else "assistant"
                    s_msgs.append(
                        Message(
                            session_id=sid,
                            sequence=len(s_msgs) + 1,
                            role=role,
                            content=raw_text,
                            timestamp=self.iso_from(b.get("timestamp")),
                            model=str(b.get("modelType") or ""),
                        )
                    )
                if not s_msgs:
                    continue
                in_est = estimate_tokens("\n".join(m.content for m in s_msgs if m.role == "user"))
                out_est = estimate_tokens("\n".join(m.content for m in s_msgs if m.role != "user"))
                title = self.safe_text(tab.get("chatTitle")).strip() or s_msgs[0].content[:100]
                created_at = self.iso_from(tab.get("lastSendTime"))
                sessions.append(
                    Session(
                        source_agent=self.agent_name,
                        session_id=sid,
                        title=title[:200],
                        project_name=project_name,
                        project_path=project_path,
                        source_file=str(path),
                        created_at=created_at,
                        updated_at=created_at,
                        model="Unknown",
                        parser_version=self.parser_version,
                    )
                )
                all_messages.extend(s_msgs)
                all_usages.append(
                    Usage(
                        session_id=sid,
                        message_id="session_estimate",
                        input_tokens=in_est,
                        output_tokens=out_est,
                        total_tokens=in_est + out_est,
                        accuracy_level="estimated",
                    )
                )

        # 2. Modern workspace composer metadata (enriches globalStorage composers with project_name/project_path)
        if "composer.composerData" in rows:
            data = self._decode_json(rows["composer.composerData"])
            composers = data.get("allComposers", []) if isinstance(data, dict) else []
            for comp in composers:
                if not isinstance(comp, dict) or not comp.get("composerId"):
                    continue
                cid = str(comp["composerId"])
                sid = f"cursor:{cid}"
                if any(s.session_id == sid for s in sessions):
                    continue
                created_at = self.iso_from(comp.get("createdAt"))
                updated_at = self.iso_from(comp.get("lastUpdatedAt") or comp.get("createdAt"))
                title = self.safe_text(comp.get("name")).strip() or f"Cursor Composer {cid[:8]}"
                # Only emit workspace stub if it has project context or title (won't overwrite richer globalStorage)
                if project_name or comp.get("name"):
                    sessions.append(
                        Session(
                            source_agent=self.agent_name,
                            session_id=sid,
                            title=title[:200],
                            project_name=project_name,
                            project_path=project_path,
                            source_file=str(path),
                            created_at=created_at,
                            updated_at=updated_at,
                            model="Unknown",
                            parser_version=self.parser_version,
                            metadata={"workspace_stub": True},
                        )
                    )

        return AdapterResult(
            sessions=sessions,
            messages=all_messages,
            usages=all_usages,
            status="parsed" if sessions else "unparsed",
            error="" if sessions else "workspace state.vscdb 中未发现非空会话",
            adapter_name=self.adapter_name,
            parser_version=self.parser_version,
        )

    def parse(self, path: Path) -> AdapterResult:
        con: sqlite3.Connection | None = None
        try:
            con = self._open_readonly(path)
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "cursorDiskKV" in tables:
                res = self._parse_global_kv(con, path)
                if res.sessions:
                    return res
            if "ItemTable" in tables:
                return self._parse_workspace_items(con, path)
            return AdapterResult(
                status="unparsed",
                error="未找到 cursorDiskKV 或 ItemTable",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
        except (sqlite3.Error, OSError) as exc:
            return AdapterResult(
                status="error",
                error=f"Cursor SQLite 只读解析失败: {exc}",
                adapter_name=self.adapter_name,
                parser_version=self.parser_version,
            )
        finally:
            if con is not None:
                con.close()
