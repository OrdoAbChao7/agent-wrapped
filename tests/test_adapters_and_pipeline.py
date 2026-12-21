from __future__ import annotations

import csv
import json
import os
import sqlite3
import stat
import threading
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from adapters.chatgpt import ChatGPTAdapter
from adapters.claude_code import ClaudeCodeAdapter
from adapters.codex_cli import CodexCLIAdapter
from adapters.copilot import GitHubCopilotAdapter
from adapters.cursor import CursorAdapter
from adapters.gemini_cli import GeminiCLIAdapter
from adapters.registry import default_adapters, detect_adapter
from analysis.statistics import build_analytics
from discovery.file_filter import is_safe_scan_target, is_sensitive, is_too_broad_root, is_within_root
from discovery.scanner import DiscoveredSource, DiscoveryScanner, ScanPipeline
from reports.exporter import export_csv, export_json, export_markdown, export_share_card_series, export_share_cards
from storage.database import Database

FIXTURES = Path(__file__).parent / "fixtures"


def _create_cursor_vscdb(db_path: Path, with_exact_tokens: bool = True) -> Path:
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value BLOB)")
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")

    composer_id = "comp-001"
    composer_data = {
        "composerId": composer_id,
        "name": "Cursor SQLite Read-Only Fix",
        "createdAt": 1773200000000,
        "lastUpdatedAt": 1773200120000,
        "modelConfig": {"modelName": "claude-4-sonnet"},
        "fullConversationHeadersOnly": [
            {"bubbleId": "b1", "type": 1},
            {"bubbleId": "b2", "type": 2},
        ],
    }
    b1 = {
        "bubbleId": "b1",
        "type": 1,
        "text": "Ensure Cursor state.vscdb is opened read-only.",
        "createdAt": "2026-03-12T08:00:00Z",
        "tokenCount": {"inputTokens": 40, "outputTokens": 0} if with_exact_tokens else {"inputTokens": 0, "outputTokens": 0},
    }
    b2 = {
        "bubbleId": "b2",
        "type": 2,
        "text": "Opened with mode=ro and PRAGMA query_only=ON.",
        "createdAt": "2026-03-12T08:00:05Z",
        "modelInfo": {"modelName": "claude-4-sonnet"},
        "tokenCount": {"inputTokens": 0, "outputTokens": 55} if with_exact_tokens else {"inputTokens": 0, "outputTokens": 0},
        "toolFormerData": {
            "name": "edit_file",
            "toolCallId": "cursor-tc-1",
            "params": {"path": "adapters/cursor.py"},
            "result": {"ok": True},
            "status": "completed",
        },
    }
    con.execute("INSERT INTO cursorDiskKV VALUES (?, ?)", (f"composerData:{composer_id}", json.dumps(composer_data)))
    con.execute("INSERT INTO cursorDiskKV VALUES (?, ?)", (f"bubbleId:{composer_id}:b1", json.dumps(b1)))
    con.execute("INSERT INTO cursorDiskKV VALUES (?, ?)", (f"bubbleId:{composer_id}:b2", json.dumps(b2)))
    con.commit()
    con.close()
    return db_path


# ------------------------------------------------------------------
# 1. Real Adapter Parsing, Tokens (Exact + Estimated), & Tool Calls
# ------------------------------------------------------------------
def test_claude_code_fixture_parse_exact_tokens_and_tools():
    adapter = ClaudeCodeAdapter()
    path = FIXTURES / "claude_session.jsonl"
    det = adapter.detect(path)
    assert det.matched is True
    assert det.agent_name == "Claude Code"

    res = adapter.parse(path)
    assert res.status == "parsed"
    assert len(res.sessions) == 1
    session = res.sessions[0]
    assert session.source_agent == "Claude Code"
    assert session.session_id == "claude:claude-sess-001"
    assert session.title == "Refactor SQLite scanner"
    assert session.project_name == "demo-app"
    assert session.model == "claude-sonnet-4-5"

    assert len(res.messages) == 3
    assert len(res.usages) == 2
    assert all(u.accuracy_level == "exact" for u in res.usages)
    assert sum(u.input_tokens for u in res.usages) == 200
    assert sum(u.output_tokens for u in res.usages) == 65
    assert sum(u.cached_input_tokens for u in res.usages) == 400
    assert sum(u.cache_creation_tokens for u in res.usages) == 50
    assert sum(u.reasoning_tokens for u in res.usages) == 10

    assert len(res.tool_calls) == 1
    tc = res.tool_calls[0]
    assert tc.tool_name == "Bash"
    assert tc.success is True
    assert "5 passed" in tc.output_summary


def test_codex_cli_fixture_parse_exact_tokens_and_tools():
    adapter = CodexCLIAdapter()
    path = FIXTURES / "codex_rollout.jsonl"
    det = adapter.detect(path)
    assert det.matched is True

    res = adapter.parse(path)
    assert res.status == "parsed"
    assert len(res.sessions) == 1
    session = res.sessions[0]
    assert session.source_agent == "Codex CLI"
    assert session.session_id == "codex:codex-sess-001"
    assert session.project_name == "codex-demo"
    assert session.model == "gpt-5.3-codex"
    assert len(res.messages) == 2

    assert len(res.usages) == 1
    u = res.usages[0]
    assert u.accuracy_level == "exact"
    assert u.input_tokens == 210
    assert u.cached_input_tokens == 90
    assert u.output_tokens == 65
    assert u.reasoning_tokens == 15
    assert u.total_tokens == 275

    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].tool_name == "exec_command"
    assert res.tool_calls[0].success is True


def test_cursor_sqlite_readonly_and_tool_calls(tmp_path):
    db_path = _create_cursor_vscdb(tmp_path / "state.vscdb", with_exact_tokens=True)
    # Mark file strictly read-only at OS level to verify zero writes occur
    os.chmod(db_path, stat.S_IREAD)
    before_stat = db_path.stat()
    try:
        adapter = CursorAdapter()
        det = adapter.detect(db_path)
        assert det.matched is True
        assert det.file_format == "cursor_global_vscdb"

        res = adapter.parse(db_path)
        assert res.status == "parsed"
        assert len(res.sessions) == 1
        assert res.sessions[0].source_agent == "Cursor"
        assert res.sessions[0].title == "Cursor SQLite Read-Only Fix"
        assert len(res.messages) == 2
        assert sum(u.total_tokens for u in res.usages) == 95
        assert all(u.accuracy_level == "exact" for u in res.usages)
        assert len(res.tool_calls) == 1
        assert res.tool_calls[0].tool_name == "edit_file"
        assert res.tool_calls[0].success is True

        after_stat = db_path.stat()
        assert before_stat.st_mtime == after_stat.st_mtime
        assert before_stat.st_size == after_stat.st_size
        assert not Path(f"{db_path}-wal").exists()
    finally:
        os.chmod(db_path, stat.S_IWRITE | stat.S_IREAD)


def test_cursor_estimated_tokens_fallback(tmp_path):
    db_path = _create_cursor_vscdb(tmp_path / "state.vscdb", with_exact_tokens=False)
    res = CursorAdapter().parse(db_path)
    assert res.status == "parsed"
    assert len(res.usages) == 1
    assert res.usages[0].accuracy_level == "estimated"
    assert res.usages[0].total_tokens > 0


def test_copilot_json_and_jsonl_with_workspace_project(tmp_path):
    ws = tmp_path / "workspaceStorage" / "abc123"
    chat_dir = ws / "chatSessions"
    chat_dir.mkdir(parents=True)
    (ws / "workspace.json").write_text('{"folder":"file:///C:/Projects/copilot-proj"}', encoding="utf-8")

    json_file = chat_dir / "sess1.json"
    json_file.write_text((FIXTURES / "copilot_session.json").read_text(encoding="utf-8"), encoding="utf-8")
    jsonl_file = chat_dir / "sess2.jsonl"
    jsonl_file.write_text((FIXTURES / "copilot_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    adapter = GitHubCopilotAdapter()
    assert adapter.detect(json_file).matched is True
    assert adapter.detect(jsonl_file).matched is True

    res1 = adapter.parse(json_file)
    assert res1.status == "parsed"
    assert res1.sessions[0].project_name == "copilot-proj"
    assert res1.usages[0].accuracy_level == "exact"
    assert res1.usages[0].total_tokens == 100
    assert len(res1.tool_calls) == 1
    assert res1.tool_calls[0].tool_name == "read_file"
    assert res1.tool_calls[0].success is True

    res2 = adapter.parse(jsonl_file)
    assert res2.status == "parsed"
    assert res2.sessions[0].title == "Debug Copilot JSONL patch"
    assert res2.sessions[0].project_name == "copilot-proj"
    assert res2.usages[0].accuracy_level == "estimated"
    assert len(res2.messages) == 2


def test_chatgpt_json_and_zip_import(tmp_path):
    adapter = ChatGPTAdapter()
    json_path = FIXTURES / "chatgpt_conversations.json"
    assert adapter.detect(json_path).matched is True

    res_json = adapter.parse(json_path)
    assert res_json.status == "parsed"
    assert len(res_json.sessions) == 1
    assert res_json.sessions[0].title == "SQLite WAL Concurrency"
    assert len(res_json.messages) == 3
    assert len(res_json.tool_calls) == 1
    assert res_json.usages[0].accuracy_level == "estimated"

    zip_path = tmp_path / "chatgpt_export.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(json_path, arcname="conversations.json")
    assert adapter.detect(zip_path).matched is True
    res_zip = adapter.parse(zip_path)
    assert res_zip.status == "parsed"
    assert len(res_zip.sessions) == 1
    assert res_zip.sessions[0].session_id == "chatgpt:cgpt-001"


# ------------------------------------------------------------------
# 2. Corrupted JSONL, Missing Fields, Unknown Format, Gemini Pending
# ------------------------------------------------------------------
def test_corrupted_jsonl_lines_and_missing_fields_are_tolerated(tmp_path):
    broken = tmp_path / "broken_claude.jsonl"
    broken.write_text(
        '{"type":"user","sessionId":"s-corrupt","message":{"role":"user","content":"Hello"}}\n'
        '{BROKEN JSON LINE!!!\n'
        '{"type":"assistant","sessionId":"s-corrupt","message":{"role":"assistant","content":[{"type":"text"}]}}\n'
        '{"type":"assistant","sessionId":"s-corrupt","message":{"role":"assistant","content":"Recovered reply"}}\n',
        encoding="utf-8",
    )
    adapter = ClaudeCodeAdapter()
    assert adapter.detect(broken).matched is True
    res = adapter.parse(broken)
    assert res.status == "partial"
    assert "损坏" in res.error
    assert len(res.sessions) == 1
    assert len(res.messages) == 2
    assert res.usages[0].accuracy_level == "estimated"


def test_unknown_format_and_gemini_pending_do_not_block_other_files(tmp_path):
    # Unknown JSON inside a folder named "claude" must NOT be falsely assumed Claude Code
    fake_claude = tmp_path / "claude" / "random_config.json"
    fake_claude.parent.mkdir(parents=True)
    fake_claude.write_text('{"theme":"dark","window":{"width":1200}}', encoding="utf-8")

    # Gemini CLI candidate file stays pending/unparsed rather than fabricating parsed output
    gem_file = tmp_path / ".gemini" / "tmp" / "proj" / "chats" / "session-1.json"
    gem_file.parent.mkdir(parents=True)
    gem_file.write_text('{"sessionId":"g1","messages":[{"role":"user","content":"hi"}]}', encoding="utf-8")

    # Valid Claude file alongside them
    valid_claude = tmp_path / "valid.jsonl"
    valid_claude.write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    adapter_fake, _ = detect_adapter(fake_claude, default_adapters())
    assert adapter_fake is None

    gem_adapter = GeminiCLIAdapter()
    assert gem_adapter.supported is False
    assert gem_adapter.detect(gem_file).matched is True
    assert gem_adapter.parse(gem_file).status == "unparsed"

    db = Database(tmp_path / "test.db")
    pipeline = ScanPipeline(db)
    src = DiscoveredSource(
        agent_name="Mixed",
        directory=str(tmp_path),
        file_count=3,
        files=[str(fake_claude), str(gem_file), str(valid_claude)],
    )
    summary = pipeline.scan_sources([src])
    assert summary.parsed_files == 1
    assert summary.unparsed_files == 2
    assert len(db.list_sessions()) == 1
    db.close()


# ------------------------------------------------------------------
# 3. Incremental Scan, File Change, Deletion, & Concurrency Safety
# ------------------------------------------------------------------
def test_incremental_rescan_change_and_deletion(tmp_path):
    data_dir = tmp_path / "logs"
    data_dir.mkdir()
    f1 = data_dir / "session1.jsonl"
    f1.write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    db = Database(tmp_path / "idx.db")
    pipeline = ScanPipeline(db)
    src = DiscoveredSource(agent_name="Claude Code", directory=str(data_dir), file_count=1, files=[str(f1)])

    # First scan parses the file
    s1 = pipeline.scan_sources([src])
    assert s1.parsed_files == 1
    assert s1.skipped_unchanged == 0
    assert len(db.list_sessions()) == 1
    assert db.list_sessions()[0]["message_count"] == 3

    # Second scan skips unchanged file
    s2 = pipeline.scan_sources([src])
    assert s2.parsed_files == 0
    assert s2.skipped_unchanged == 1
    assert len(db.list_sessions()) == 1

    # Append a new message -> file changes -> re-parsed without duplicating session or messages
    with f1.open("a", encoding="utf-8") as fh:
        fh.write('{"type":"user","sessionId":"claude-sess-001","uuid":"u3","timestamp":"2026-03-10T09:01:00Z","message":{"role":"user","content":"Thanks!"}}\n')

    s3 = pipeline.scan_sources([src])
    assert s3.parsed_files == 1
    sessions = db.list_sessions()
    assert len(sessions) == 1
    assert sessions[0]["message_count"] == 4

    # Delete file -> rescan marks scan_state and session inactive/deleted
    f1.unlink()
    src_after_delete = DiscoveredSource(agent_name="Claude Code", directory=str(data_dir), file_count=0, files=[])
    s4 = pipeline.scan_sources([src_after_delete])
    assert s4.deleted_files == 1
    assert len(db.list_sessions(include_inactive=False)) == 0
    st = db.get_scan_state(f1)
    assert st is not None
    assert st["status"] == "deleted"
    assert st["is_active"] == 0
    db.close()


def test_multithreaded_concurrent_scans_never_duplicate_records(tmp_path):
    f1 = tmp_path / "claude.jsonl"
    f1.write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    f2 = tmp_path / "codex.jsonl"
    f2.write_text((FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    db = Database(tmp_path / "concurrent.db")
    src = DiscoveredSource(agent_name="Mixed", directory=str(tmp_path), file_count=2, files=[str(f1), str(f2)])

    errors: list[Exception] = []

    def worker():
        try:
            pipeline = ScanPipeline(db)
            pipeline.scan_sources([src], force=True)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    sessions = db.list_sessions()
    assert len(sessions) == 2
    assert len(db.all_conversations()) == 2
    # Verify exact message counts (no duplicated messages inside a session)
    by_agent = {s["source_agent"]: s for s in sessions}
    assert by_agent["Claude Code"]["message_count"] == 3
    assert by_agent["Codex CLI"]["message_count"] == 2
    db.close()


# ------------------------------------------------------------------
# 4. Privacy & Security Boundaries
# ------------------------------------------------------------------
def test_privacy_filters_and_symlink_and_home_guards(tmp_path):
    assert is_sensitive(Path("C:/Users/demo/.ssh/id_rsa"))
    assert is_sensitive(Path("C:/Users/demo/AppData/Local/Google/Chrome/User Data/Default/Cookies"))
    assert is_sensitive(Path("C:/Users/demo/AppData/Roaming/1Password/vault.json"))
    assert is_sensitive(Path("C:/Users/demo/AppData/Roaming/Bitwarden/data.json"))
    assert is_sensitive(Path("C:/Users/demo/.claude/oauth_token.json"))
    assert is_sensitive(Path("C:/Users/demo/.codex/api_secret.json"))
    assert is_sensitive(Path("C:/Users/demo/project/credentials.json"))
    assert is_sensitive(Path("C:/Users/demo/project/user_password.txt"))
    assert is_sensitive(Path("C:/Users/demo/project/private_key.json"))

    # Default guard blocks scanning entire home directory
    assert is_too_broad_root(Path.home())

    # Safe root containment check
    root = tmp_path / "approved"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    inside_file = root / "ok.jsonl"
    inside_file.write_text("{}", encoding="utf-8")
    outside_file = outside / "escape.jsonl"
    outside_file.write_text("{}", encoding="utf-8")
    assert is_within_root(inside_file, root) is True
    assert is_within_root(outside_file, root) is False

    # Test symlink rejection when platform permits creating symlinks
    link_path = root / "link_escape.jsonl"
    try:
        os.symlink(outside_file, link_path)
    except (OSError, NotImplementedError):
        pass
    else:
        assert is_safe_scan_target(link_path) is False
        assert is_within_root(link_path, root) is False


# ------------------------------------------------------------------
# 5. Analytics Date Filtering & JSON / CSV / Markdown Exports
# ------------------------------------------------------------------
def test_analytics_date_filter_and_exporters(tmp_path):
    f1 = tmp_path / "claude.jsonl"
    f1.write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    f2 = tmp_path / "codex.jsonl"
    f2.write_text((FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    db = Database(tmp_path / "export.db")
    pipeline = ScanPipeline(db)
    pipeline.scan_sources([DiscoveredSource("Mixed", str(tmp_path), 2, files=[str(f1), str(f2)])])

    # Claude is 2026-03-10, Codex is 2026-03-11
    all_stats = build_analytics(db.list_sessions(), last_scanned_at=db.last_scanned_at())
    assert all_stats["session_count"] == 2
    assert all_stats["agent_count"] == 2
    assert all_stats["message_count"] == 5
    assert all_stats["tool_call_count"] == 2

    only_codex = build_analytics(db.list_sessions(), start_date="2026-03-11", end_date="2026-03-11")
    assert only_codex["session_count"] == 1
    assert list(only_codex["agents"].keys()) == ["Codex CLI"]

    out_json = export_json(db, tmp_path / "out" / "report.json")
    out_csv = export_csv(db, tmp_path / "out" / "sessions.csv")
    out_md = export_markdown(db, tmp_path / "out" / "report.md")

    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    assert loaded["summary"]["session_count"] == 2
    assert len(loaded["sessions"]) == 2

    with out_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    assert {r["source_agent"] for r in rows} == {"Claude Code", "Codex CLI"}

    md_text = out_md.read_text(encoding="utf-8")
    assert "## 总览指标" in md_text
    assert "## Agent 对比" in md_text
    assert "Claude Code" in md_text
    assert "Codex CLI" in md_text
    db.close()

def test_export_share_cards_from_local_index(tmp_path):
    f1 = tmp_path / "claude.jsonl"
    f1.write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    f2 = tmp_path / "codex.jsonl"
    f2.write_text((FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    db = Database(tmp_path / "cards.db")
    pipeline = ScanPipeline(db)
    pipeline.scan_sources([DiscoveredSource("Mixed", str(tmp_path), 2, files=[str(f1), str(f2)])])

    output_dir = tmp_path / "cards"
    cards = export_share_cards(db, output_dir)

    assert set(cards) == {"Editorial", "Receipt", "BentoLight"}
    assert all(path.exists() for path in cards.values())
    assert all(Image.open(path).size == (1080, 1350) for path in cards.values())
    assert (output_dir / "agent_wrapped_share_contact_sheet.png").exists()
    db.close()


def test_export_share_card_series_from_local_index(tmp_path):
    f1 = tmp_path / "claude.jsonl"
    f1.write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    f2 = tmp_path / "codex.jsonl"
    f2.write_text((FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

    db = Database(tmp_path / "series.db")
    pipeline = ScanPipeline(db)
    pipeline.scan_sources([DiscoveredSource("Mixed", str(tmp_path), 2, files=[str(f1), str(f2)])])

    output_dir = tmp_path / "series"
    cards = export_share_card_series(db, output_dir)

    assert set(cards) == {"Editorial", "Receipt", "BentoLight"}
    assert all(len(paths) == 4 for paths in cards.values())
    assert all(path.exists() for paths in cards.values() for path in paths)
    assert all(Image.open(path).size == (1080, 1350) for paths in cards.values() for path in paths)
    assert (output_dir / "agent_wrapped_share_series_contact_sheet.png").exists()
    db.close()
