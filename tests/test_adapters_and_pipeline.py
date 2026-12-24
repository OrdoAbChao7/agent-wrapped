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

from adapters.antigravity import AntigravityAdapter
from adapters.chatgpt import ChatGPTAdapter
from adapters.claude_code import ClaudeCodeAdapter
from adapters.codex_cli import CodexCLIAdapter
from adapters.copilot import GitHubCopilotAdapter
from adapters.cursor import CursorAdapter
from adapters.gemini_cli import GeminiCLIAdapter
from adapters.opencode import OpenCodeAdapter
from adapters.pi_agent import PiAgentAdapter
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

    assert set(cards) == {"Editorial", "Receipt", "BentoLight", "Terminal"}
    assert all(len(paths) == 4 for paths in cards.values())
    assert all(path.exists() for paths in cards.values() for path in paths)
    assert all(Image.open(path).size in {(1080, 1920), (1080, 1350)} for paths in cards.values() for path in paths)
    assert (output_dir / "agent_wrapped_share_series_contact_sheet.png").exists()
    db.close()


# ------------------------------------------------------------------
# 6. Subagent / Continuation Segment Non-Overwrite & New Real Adapters
# ------------------------------------------------------------------
def test_codex_subagents_and_continuation_segments_do_not_overwrite(tmp_path):
    parent = tmp_path / "rollout-2026-03-11-thread-a.jsonl"
    subagent = tmp_path / "rollout-2026-03-11-thread-b.jsonl"
    seg2 = tmp_path / "rollout-2026-03-11-thread-a_11111111-2222-3333-4444-555555555555.jsonl"

    parent.write_text(
        '{"type":"session_meta","timestamp":"2026-03-11T10:00:00Z","payload":{"id":"thread-a","session_id":"shared-parent","cwd":"C:/proj"}}\n'
        '{"type":"response_item","timestamp":"2026-03-11T10:00:01Z","payload":{"type":"message","role":"user","content":"Parent task"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-03-11T10:00:02Z","payload":{"model":"gpt-5.4","response_id":"r1","usage":{"input_tokens":1000,"cached_input_tokens":400,"output_tokens":100,"total_tokens":1100}}}\n',
        encoding="utf-8",
    )
    subagent.write_text(
        '{"type":"session_meta","timestamp":"2026-03-11T10:01:00Z","payload":{"id":"thread-b","session_id":"shared-parent","cwd":"C:/proj"}}\n'
        '{"type":"response_item","timestamp":"2026-03-11T10:01:01Z","payload":{"type":"message","role":"user","content":"Subagent task"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-03-11T10:01:02Z","payload":{"model":"gpt-5.4","response_id":"r2","usage":{"input_tokens":2000,"cached_input_tokens":800,"output_tokens":200,"total_tokens":2200}}}\n',
        encoding="utf-8",
    )
    seg2.write_text(
        '{"type":"session_meta","timestamp":"2026-03-11T10:05:00Z","payload":{"id":"thread-a","session_id":"shared-parent","cwd":"C:/proj"}}\n'
        '{"type":"response_item","timestamp":"2026-03-11T10:05:01Z","payload":{"type":"message","role":"user","content":"Resumed segment"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-03-11T10:05:02Z","payload":{"model":"gpt-5.4","response_id":"r3","usage":{"input_tokens":500,"cached_input_tokens":200,"output_tokens":50,"total_tokens":550}}}\n',
        encoding="utf-8",
    )

    db = Database(tmp_path / "codex_multi.db")
    pipeline = ScanPipeline(db)
    src = DiscoveredSource("Codex CLI", str(tmp_path), 3, files=[str(parent), str(subagent), str(seg2)])
    summary = pipeline.scan_sources([src])
    assert summary.parsed_files == 3
    sessions = db.list_sessions()
    assert len(sessions) == 3
    assert {s["session_id"] for s in sessions} == {
        "codex:thread-a",
        "codex:thread-b",
        "codex:thread-a:seg:11111111-2222-3333-4444-555555555555",
    }
    assert sum(s["total_tokens"] for s in sessions) == 1100 + 2200 + 550
    db.close()


def test_codex_forked_subagent_keeps_first_session_meta_id(tmp_path):
    forked = tmp_path / "rollout-2026-12-20-child-uuid.jsonl"
    forked.write_text(
        '{"type":"session_meta","timestamp":"2026-12-20T23:19:21Z","payload":{"id":"child-uuid","session_id":"parent-uuid","forked_from_id":"parent-uuid","cwd":"C:/proj"}}\n'
        '{"type":"session_meta","timestamp":"2026-12-20T23:17:41Z","payload":{"id":"parent-uuid","session_id":"parent-uuid","cwd":"C:/proj"}}\n'
        '{"type":"response_item","timestamp":"2026-12-20T23:19:22Z","payload":{"type":"message","role":"user","content":"Review PR"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-12-20T23:19:25Z","payload":{"model":"gpt-5.4","response_id":"rf1","usage":{"input_tokens":4000,"cached_input_tokens":2000,"output_tokens":300,"total_tokens":4300}}}\n',
        encoding="utf-8",
    )
    res = CodexCLIAdapter().parse(forked)
    assert res.status == "parsed"
    assert len(res.sessions) == 1
    assert res.sessions[0].session_id == "codex:child-uuid"
    assert res.sessions[0].metadata["parent_session_id"] == "parent-uuid"
    assert sum(u.total_tokens for u in res.usages) == 4300


def test_claude_code_subagent_jsonl_does_not_overwrite_parent(tmp_path):
    proj_dir = tmp_path / "projects" / "demo"
    sub_dir = proj_dir / "sess-main" / "subagents"
    sub_dir.mkdir(parents=True)
    parent = proj_dir / "sess-main.jsonl"
    child = sub_dir / "agent-abc123.jsonl"

    parent.write_text(
        '{"type":"user","sessionId":"sess-main","timestamp":"2026-03-10T09:00:00Z","message":{"role":"user","content":"Main prompt"}}\n'
        '{"type":"assistant","sessionId":"sess-main","timestamp":"2026-03-10T09:00:05Z","message":{"id":"m1","role":"assistant","model":"claude-sonnet-4-5","content":"Main reply","usage":{"input_tokens":100,"cache_read_input_tokens":300,"output_tokens":50}}}\n',
        encoding="utf-8",
    )
    child.write_text(
        '{"type":"user","sessionId":"sess-main","timestamp":"2026-03-10T09:00:10Z","message":{"role":"user","content":"Subagent prompt"}}\n'
        '{"type":"assistant","sessionId":"sess-main","timestamp":"2026-03-10T09:00:15Z","message":{"id":"m2","role":"assistant","model":"claude-sonnet-4-5","content":"Subagent reply","usage":{"input_tokens":200,"cache_read_input_tokens":600,"output_tokens":80}}}\n',
        encoding="utf-8",
    )

    db = Database(tmp_path / "claude_sub.db")
    pipeline = ScanPipeline(db)
    src = DiscoveredSource("Claude Code", str(proj_dir), 2, files=[str(parent), str(child)])
    pipeline.scan_sources([src])
    sessions = db.list_sessions()
    assert len(sessions) == 2
    assert {s["session_id"] for s in sessions} == {
        "claude:sess-main",
        "claude:sess-main:subagent:agent-abc123",
    }
    assert sum(s["total_tokens"] for s in sessions) == (100 + 300 + 50) + (200 + 600 + 80)
    db.close()


def test_claude_code_forked_uuid_file_does_not_overwrite_parent(tmp_path):
    parent_id = "11111111-2222-3333-4444-555555555555"
    child_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    parent = tmp_path / f"{parent_id}.jsonl"
    child = tmp_path / f"{child_id}.jsonl"
    parent.write_text(
        f'{{"type":"user","sessionId":"{parent_id}","timestamp":"2026-03-10T09:00:00Z","message":{{"role":"user","content":"P1"}}}}\n'
        f'{{"type":"assistant","sessionId":"{parent_id}","timestamp":"2026-03-10T09:00:05Z","message":{{"id":"mp1","role":"assistant","model":"claude-sonnet-4-5","content":"R1","usage":{{"input_tokens":500,"cache_read_input_tokens":5000,"output_tokens":100}}}}}}\n'
        f'{{"type":"assistant","sessionId":"{parent_id}","timestamp":"2026-03-10T09:00:10Z","message":{{"id":"mp2","role":"assistant","model":"claude-sonnet-4-5","content":"R2","usage":{{"input_tokens":500,"cache_read_input_tokens":5000,"output_tokens":100}}}}}}\n',
        encoding="utf-8",
    )
    child.write_text(
        f'{{"type":"assistant","sessionId":"{parent_id}","timestamp":"2026-03-10T09:00:05Z","message":{{"id":"mp1","role":"assistant","model":"claude-sonnet-4-5","content":"R1","usage":{{"input_tokens":500,"cache_read_input_tokens":5000,"output_tokens":100}}}}}}\n'
        f'{{"type":"user","sessionId":"{child_id}","timestamp":"2026-03-10T09:05:00Z","message":{{"role":"user","content":"Forked follow-up"}}}}\n'
        f'{{"type":"assistant","sessionId":"{child_id}","timestamp":"2026-03-10T09:05:05Z","message":{{"id":"mc1","role":"assistant","model":"claude-sonnet-4-5","content":"Fork reply","usage":{{"input_tokens":200,"cache_read_input_tokens":1000,"output_tokens":50}}}}}}\n',
        encoding="utf-8",
    )
    db = Database(tmp_path / "claude_fork.db")
    pipeline = ScanPipeline(db)
    pipeline.scan_sources([DiscoveredSource("Claude Code", str(tmp_path), 2, files=[str(parent), str(child)])])
    sessions = {s["session_id"]: s for s in db.list_sessions()}
    assert set(sessions) == {f"claude:{parent_id}", f"claude:{child_id}"}
    assert sessions[f"claude:{parent_id}"]["total_tokens"] == 11200
    assert sessions[f"claude:{child_id}"]["total_tokens"] == 1250
    db.close()


def test_opencode_sqlite_readonly_adapter(tmp_path):
    db_path = tmp_path / "opencode.db"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE session (id TEXT PRIMARY KEY, title TEXT, directory TEXT, time_created INTEGER, time_updated INTEGER)")
    con.execute("CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("INSERT INTO session VALUES ('oc-1', 'Fix OpenCode parser', 'G:/Work/demo', 1773200000000, 1773200060000)")
    con.execute(
        "INSERT INTO message VALUES ('m1', 'oc-1', 1773200001000, ?)",
        (json.dumps({"role": "user"}),),
    )
    con.execute(
        "INSERT INTO message VALUES ('m2', 'oc-1', 1773200005000, ?)",
        (
            json.dumps(
                {
                    "role": "assistant",
                    "modelID": "glm-5.3-flash",
                    "tokens": {"total": 8765, "input": 152, "output": 204, "reasoning": 25, "cache": {"read": 8384, "write": 0}},
                }
            ),
        ),
    )
    con.execute("INSERT INTO part VALUES ('p1', 'm1', 'oc-1', 1773200001000, ?)", (json.dumps({"type": "text", "text": "Audit opencode.db"}),))
    con.execute("INSERT INTO part VALUES ('p2', 'm2', 'oc-1', 1773200005000, ?)", (json.dumps({"type": "text", "text": "Done auditing."}),))
    con.execute(
        "INSERT INTO part VALUES ('p3', 'm2', 'oc-1', 1773200004000, ?)",
        (json.dumps({"type": "tool", "tool": "bash", "callID": "c1", "state": {"status": "completed", "input": {"cmd": "pytest"}, "output": "ok"}}),),
    )
    con.commit()
    con.close()

    os.chmod(db_path, stat.S_IREAD)
    try:
        adapter = OpenCodeAdapter()
        det = adapter.detect(db_path)
        assert det.matched is True
        res = adapter.parse(db_path)
        assert res.status == "parsed"
        assert len(res.sessions) == 1
        assert res.sessions[0].source_agent == "OpenCode"
        assert res.sessions[0].model == "glm-5.3-flash"
        assert res.sessions[0].project_name == "demo"
        assert len(res.messages) == 2
        assert len(res.tool_calls) == 1
        assert res.tool_calls[0].tool_name == "bash"
        assert res.tool_calls[0].success is True
        assert sum(u.total_tokens for u in res.usages) == 8765
    finally:
        os.chmod(db_path, stat.S_IWRITE | stat.S_IREAD)


def test_antigravity_transcript_adapter(tmp_path):
    log_dir = tmp_path / "conv-abc-123" / ".system_generated" / "logs"
    log_dir.mkdir(parents=True)
    transcript = log_dir / "transcript.jsonl"
    transcript_full = log_dir / "transcript_full.jsonl"
    sample_content = (
        '{"step_index":0,"type":"USER_INPUT","created_at":"2026-03-12T10:00:00Z","content":"Inspect local logs"}\n'
        '{"step_index":1,"type":"PLANNER_RESPONSE","status":"DONE","created_at":"2026-03-12T10:00:05Z","model":"gemini-3-pro","content":"Running check","input_tokens":2670,"cache_read_tokens":17444,"output_tokens":119,"tool_calls":[{"name":"run_command","args":{"CommandLine":"dir"}}]}\n'
    )
    transcript.write_text(sample_content, encoding="utf-8")
    transcript_full.write_text(sample_content, encoding="utf-8")

    adapter = AntigravityAdapter()
    assert adapter.detect(transcript).matched is True
    assert adapter.detect(transcript_full).matched is False  # never double count transcript_full

    res = adapter.parse(transcript)
    assert res.status == "parsed"
    assert len(res.sessions) == 1
    assert res.sessions[0].session_id == "antigravity:conv-abc-123"
    assert res.sessions[0].model == "gemini-3-pro"
    assert len(res.messages) == 2
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].tool_name == "run_command"
    assert sum(u.total_tokens for u in res.usages) == 2670 + 17444 + 119


def test_antigravity_modelless_and_placeholder_sessions_do_not_use_agent_name(tmp_path):
    log_dir = tmp_path / "conv-modelless" / ".system_generated" / "logs"
    log_dir.mkdir(parents=True)
    transcript = log_dir / "transcript.jsonl"
    lines = [
        {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-10-17T06:43:40Z", "content": "check"},
        {"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-10-17T06:43:41Z", "content": "a", "output_tokens": 10},
        {"step_index": 2, "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-10-17T06:43:42Z", "model": "MODEL_PLACEHOLDER_M319", "content": "b", "output_tokens": 10},
    ]
    transcript.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    res = AntigravityAdapter().parse(transcript)
    assert res.status == "parsed"
    assert res.sessions[0].model == "Unknown"
    assert all(m.model == "" for m in res.messages)


def test_antigravity_session_model_uses_most_frequent_model(tmp_path):
    log_dir = tmp_path / "conv-mixed" / ".system_generated" / "logs"
    log_dir.mkdir(parents=True)
    transcript = log_dir / "transcript.jsonl"
    models = ["gemini-4-neon-high", "claude-opus-5-5-medium", "gemini-4-neon-high"]
    lines = [
        {"step_index": i + 1, "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": f"2026-10-17T06:43:4{i}Z", "model": m, "content": m}
        for i, m in enumerate(models)
    ]
    transcript.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    res = AntigravityAdapter().parse(transcript)
    # Last record is claude-opus-5-5-medium, but session model should be the mode gemini-4-neon-high (2 vs 1)
    assert res.sessions[0].model == "gemini-4-neon-high"


def test_top_models_counts_assistant_messages_and_filters_fallbacks(tmp_path):
    from adapters.base import AdapterResult, Message, Session

    db = Database(tmp_path / "wrap.db")
    sessions = [
        Session(source_agent="Antigravity", session_id="s-ag", model="Antigravity", source_file="f1"),
        Session(source_agent="Codex CLI", session_id="s-codex", model="gpt-x", source_file="f2"),
        Session(source_agent="Test Agent", session_id="s-test", model="test-model", source_file="f3"),
    ]
    messages = [
        # s-ag has 5 assistant turns, none of which has a real model (plus junk models that must be filtered)
        *[Message(session_id="s-ag", sequence=i, role="assistant", content="x", model="", message_id=f"m{i}") for i in range(5)],
        Message(session_id="s-ag", sequence=10, role="assistant", content="x", model="Antigravity", message_id="m10"),
        Message(session_id="s-ag", sequence=11, role="assistant", content="x", model="MODEL_PLACEHOLDER_M319", message_id="m11"),
        Message(session_id="s-ag", sequence=12, role="assistant", content="x", model="Unknown", message_id="m12"),
        # user role model label must not be counted
        Message(session_id="s-codex", sequence=1, role="user", content="x", model="user-only-model", message_id="u1"),
        # s-codex has 2 turns of gpt-6.1-terra and 1 of gpt-x (sessions.model says gpt-x only)
        Message(session_id="s-codex", sequence=2, role="assistant", content="x", model="gpt-6.1-terra", message_id="c1"),
        Message(session_id="s-codex", sequence=3, role="assistant", content="x", model="gpt-6.1-terra", message_id="c2"),
        Message(session_id="s-codex", sequence=4, role="assistant", content="x", model="gpt-x", message_id="c3"),
        # s-test has 4 turns matching its agent name (must be excluded)
        *[Message(session_id="s-test", sequence=i, role="assistant", content="x", model="Test Agent", message_id=f"t{i}") for i in range(4)],
    ]
    db.save_adapter_result(
        source_file="f1",
        result=AdapterResult(sessions=[sessions[0]], messages=[m for m in messages if m.session_id == "s-ag"]),
    )
    db.save_adapter_result(
        source_file="f2",
        result=AdapterResult(sessions=[sessions[1]], messages=[m for m in messages if m.session_id == "s-codex"]),
    )
    db.save_adapter_result(
        source_file="f3",
        result=AdapterResult(sessions=[sessions[2]], messages=[m for m in messages if m.session_id == "s-test"]),
    )
    try:
        assert db.top_models(limit=8) == ["gpt-6.1-terra", "gpt-x"]
    finally:
        db.close()


def test_copilot_cli_sqlite_readonly_adapter(tmp_path):
    db_path = tmp_path / "session-store.db"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, cwd TEXT, repository TEXT, host_type TEXT, branch TEXT, summary TEXT, created_at TEXT, updated_at TEXT)")
    con.execute("CREATE TABLE turns (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, user_message TEXT, assistant_response TEXT, timestamp TEXT)")
    con.execute(
        "CREATE TABLE assistant_usage_events (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, model TEXT, copilot_usage_model TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, reasoning_tokens INTEGER, event_id TEXT)"
    )
    con.execute("INSERT INTO sessions VALUES ('s1', 'G:/Work/cli', 'owner/cli', 'local', 'main', 'CLI debug', '2026-09-15T13:19:00Z', '2026-09-15T13:20:00Z')")
    con.execute("INSERT INTO turns VALUES (1, 's1', 0, 'Explain error', 'Here is the fix.', '2026-09-15T13:19:10Z')")
    con.execute("INSERT INTO assistant_usage_events VALUES (1, 's1', 0, 'gpt-5.6-luna', 'gpt-5.6-luna', 41989, 198, 41221, 765, 16, 'e1')")
    con.commit()
    con.close()

    os.chmod(db_path, stat.S_IREAD)
    try:
        adapter = GitHubCopilotAdapter()
        det = adapter.detect(db_path)
        assert det.matched is True
        assert det.file_format == "copilot_cli_sqlite"
        res = adapter.parse(db_path)
        assert res.status == "parsed"
        assert len(res.sessions) == 1
        assert res.sessions[0].session_id == "copilot-cli:s1"
        assert res.sessions[0].model == "gpt-5.6-luna"
        assert len(res.messages) == 2
        # input_tokens (41989) already includes cache_read + cache_write
        assert sum(u.total_tokens for u in res.usages) == 41989 + 198
    finally:
        os.chmod(db_path, stat.S_IWRITE | stat.S_IREAD)


def test_pi_agent_jsonl_adapter_and_opencode_xdg(tmp_path, monkeypatch):
    pi_file = tmp_path / "2026-11-30T17-12-56-295Z_pi-sess-001.jsonl"
    pi_file.write_text(
        '{"type":"session","version":1,"id":"pi-sess-001","timestamp":"2026-11-30T17:12:56Z","cwd":"E:/Projects/pi-demo"}\n'
        '{"type":"model_change","id":"mc1","parentId":"pi-sess-001","timestamp":"2026-11-30T17:12:56Z","provider":"opencode-go","modelId":"deepseek-v4.1-flash"}\n'
        '{"type":"message","id":"m1","parentId":"mc1","timestamp":"2026-11-30T17:12:57Z","message":{"role":"user","content":[{"type":"text","text":"Check build"}]}}\n'
        '{"type":"message","id":"m2","parentId":"m1","timestamp":"2026-11-30T17:13:01Z","message":{"role":"assistant","model":"deepseek-v4.1-flash","content":[{"type":"text","text":"Running tests"},{"type":"toolCall","id":"tc-pi-1","name":"bash","arguments":{"cmd":"pytest"}}],"usage":{"input":1200,"output":80,"cacheRead":9000,"cacheWrite":0,"reasoning":20,"totalTokens":10280}}}\n'
        '{"type":"message","id":"m3","parentId":"m2","timestamp":"2026-11-30T17:13:05Z","message":{"role":"toolResult","toolCallId":"tc-pi-1","isError":false,"content":"10 passed"}}\n',
        encoding="utf-8",
    )
    adapter = PiAgentAdapter()
    det = adapter.detect(pi_file)
    assert det.matched is True
    assert det.agent_name == "Pi Agent"

    res = adapter.parse(pi_file)
    assert res.status == "parsed"
    assert len(res.sessions) == 1
    assert res.sessions[0].session_id == "pi:pi-sess-001"
    assert res.sessions[0].project_name == "pi-demo"
    assert res.sessions[0].model == "deepseek-v4.1-flash"
    assert len(res.messages) == 2
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].tool_name == "bash"
    assert res.tool_calls[0].success is True
    assert sum(u.total_tokens for u in res.usages) == 10280

    # OpenCode respects XDG_DATA_HOME
    custom_xdg = tmp_path / "custom_xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(custom_xdg))
    assert (custom_xdg / "opencode") in OpenCodeAdapter().data_dirs()


def test_cross_platform_paths_fonts_and_headless_cli(tmp_path, monkeypatch):
    import cli
    from reports.share_card_new import font_diagnostics
    from storage.paths import default_db_path, resource_root

    assert resource_root().exists()
    env_db = tmp_path / "env_dir" / "custom.db"
    monkeypatch.setenv("AGENT_WRAPPED_DB", str(env_db))
    assert default_db_path() == env_db

    diag = font_diagnostics()
    assert "platform" in diag and diag["assets_dir_exists"] is True

    # Headless CLI doctor + scan + stats + export (both text and JSON modes)
    sample_dir = tmp_path / "logs"
    sample_dir.mkdir()
    (sample_dir / "claude.jsonl").write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    db_file = tmp_path / "cli_test.db"
    out_dir = tmp_path / "cli_out"

    assert cli.main(["--db", str(db_file), "doctor", "--json"]) == 0
    assert cli.main(["--db", str(db_file), "doctor"]) == 0
    assert cli.main(["--db", str(db_file), "scan", "--path", str(sample_dir), "--yes"]) == 0
    assert cli.main(["--db", str(db_file), "stats", "--json"]) == 0
    assert cli.main(["--db", str(db_file), "stats"]) == 0
    assert cli.main(["--db", str(db_file), "export", "--out", str(out_dir), "--format", "json"]) == 0
    assert (out_dir / "agent_wrapped_report.json").exists()


def test_analytics_converts_utc_timestamps_to_local_timezone():
    from datetime import datetime, timezone
    from analysis.statistics import build_report

    utc_str = "2026-08-30T09:15:00+00:00"
    expected_local = datetime.fromisoformat(utc_str).astimezone()
    rep = build_report(
        [
            {
                "source_agent": "Codex CLI",
                "created_at": utc_str,
                "total_tokens": 1000,
                "message_count": 2,
                "tool_call_count": 1,
                "title": "Timezone check",
            }
        ]
    )
    assert expected_local.hour in rep["hours"]
    assert rep["busiest_date"] == expected_local.date().isoformat()


def test_standard_v1_harness_adapter_and_privacy_safe_probe(tmp_path):
    import cli
    from adapters.standard_jsonl import StandardHarnessAdapter
    from discovery.probe import probe_file

    v1_file = tmp_path / "custom_harness.jsonl"
    v1_file.write_text(
        '{"schema":"agent-wrapped/v1","type":"session","agent":"MyOpenHarness","session_id":"s-99","title":"Harness Eval","project_path":"E:/Work/harness","model":"r1-custom","timestamp":"2026-08-10T12:00:00Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"s-99","role":"user","content":"Run benchmark","timestamp":"2026-08-10T12:00:01Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"s-99","role":"assistant","content":"Benchmark done","usage":{"input_tokens":1500,"cached_input_tokens":4500,"output_tokens":200,"reasoning_tokens":50,"total_tokens":6200},"tool_calls":[{"tool_name":"run_eval","input_summary":"suite=4d","success":true}],"timestamp":"2026-08-10T12:00:05Z"}\n',
        encoding="utf-8",
    )
    adp = StandardHarnessAdapter()
    det = adp.detect(v1_file)
    assert det.matched is True
    assert det.agent_name == "MyOpenHarness"
    assert det.confidence >= 0.99

    res = adp.parse(v1_file)
    assert res.status == "parsed"
    assert len(res.sessions) == 1
    assert res.sessions[0].source_agent == "MyOpenHarness"
    assert res.sessions[0].project_name == "harness"
    assert sum(u.total_tokens for u in res.usages) == 6200
    assert len(res.tool_calls) == 1 and res.tool_calls[0].tool_name == "run_eval"

    # Privacy-safe probe must never leak prompt content or inspect sensitive files
    canary = "SECRET_PROMPT_NEVER_LEAK_12345"
    unknown_f = tmp_path / "unseen_harness.jsonl"
    unknown_f.write_text(f'{{"type":"step","prompt":"{canary}","token_usage":{{"input_tokens":12}}}}\n', encoding="utf-8")
    pr = probe_file(unknown_f)
    assert pr.matched_adapter is None
    assert "token_usage" in pr.usage_keys
    assert canary not in json.dumps(pr.to_dict(), ensure_ascii=False)

    secret_f = tmp_path / "api_secret.json"
    secret_f.write_text('{"api_key":"sk-never-read"}', encoding="utf-8")
    pr_sec = probe_file(secret_f)
    assert pr_sec.file_kind == "blocked"

    assert cli.main(["probe", str(unknown_f), "--json"]) == 0
    assert cli.main(["probe", str(v1_file)]) == 0


def test_migration_eval_dimensions_1_to_3(tmp_path):
    from evals.run_migration_eval import (
        eval_dim1_recognition,
        eval_dim2_accounting_and_idempotency,
        eval_dim3_cross_platform_and_privacy,
    )

    d1 = eval_dim1_recognition(tmp_path / "d1")
    assert d1["passed"] is True
    assert d1["precision"] == 1.0 and d1["recall"] == 1.0 and d1["fpr"] == 0.0

    d2 = eval_dim2_accounting_and_idempotency(tmp_path / "d2")
    assert d2["passed"] is True

    d3 = eval_dim3_cross_platform_and_privacy(tmp_path / "d3")
    assert d3["passed"] is True


def test_cli_one_step_wrap_end_to_end(tmp_path):
    import cli

    sample_dir = tmp_path / "logs"
    sample_dir.mkdir()
    (sample_dir / "claude.jsonl").write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    db_file = tmp_path / "wrap.db"
    out_dir = tmp_path / "wrapped_out"

    rc = cli.main(
        [
            "--db",
            str(db_file),
            "wrap",
            "--path",
            str(sample_dir),
            "--out",
            str(out_dir),
            "--yes",
            "--no-open",
        ]
    )
    assert rc == 0
    assert (out_dir / "agent_wrapped_report.json").exists()
    assert (out_dir / "agent_wrapped_sessions.csv").exists()
    assert (out_dir / "agent_wrapped_report.md").exists()
    assert (out_dir / "cards" / "agent_wrapped_share_series_contact_sheet.png").exists()
