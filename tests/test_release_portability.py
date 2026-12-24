"""Release-readiness portability, directory-resilience, and real-world edge-case tests.

Verifies that Agent Wrapped reliably discovers, reads, and parses local Agent data
on unseen user machines across OS layouts, modified/custom directories, env-var
overrides, non-ASCII/special-character paths, >32KB first-line JSONL records,
live-locked WAL SQLite databases, and empty machines.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest
import zstandard as zstd

import cli
from adapters.antigravity import AntigravityAdapter
from adapters.claude_code import ClaudeCodeAdapter
from adapters.codex_cli import CodexCLIAdapter
from adapters.copilot import GitHubCopilotAdapter
from adapters.cursor import CursorAdapter
from adapters.opencode import OpenCodeAdapter
from adapters.pi_agent import PiAgentAdapter
from adapters.registry import default_adapters, detect_adapter
from adapters.standard_jsonl import StandardHarnessAdapter
from analysis.statistics import build_analytics
from discovery.file_filter import is_sensitive
from discovery.scanner import DiscoveryScanner, ScanPipeline
from reports.html_card_renderer import REQUIRED_ASSETS
from storage.database import Database
from storage.paths import resource_root

FIXTURES = Path(__file__).parent / "fixtures"


# ------------------------------------------------------------------
# Helpers for building realistic cross-platform SQLite fixtures
# ------------------------------------------------------------------
def _make_cursor_global_db(db_path: Path, composer_id: str = "comp-rel-1", tokens: int = 120) -> Path:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value BLOB)")
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        (
            f"composerData:{composer_id}",
            json.dumps(
                {
                    "composerId": composer_id,
                    "name": "Cursor Portable Session",
                    "createdAt": 1773200000000,
                    "lastUpdatedAt": 1773200060000,
                    "modelConfig": {"modelName": "claude-4-sonnet"},
                    "fullConversationHeadersOnly": [
                        {"bubbleId": "b1", "type": 1},
                        {"bubbleId": "b2", "type": 2},
                    ],
                }
            ),
        ),
    )
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        (
            f"bubbleId:{composer_id}:b1",
            json.dumps({"bubbleId": "b1", "type": 1, "text": "Audit scanner", "tokenCount": {"inputTokens": tokens // 2, "outputTokens": 0}}),
        ),
    )
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        (
            f"bubbleId:{composer_id}:b2",
            json.dumps({"bubbleId": "b2", "type": 2, "text": "Scanner verified", "tokenCount": {"inputTokens": 0, "outputTokens": tokens - tokens // 2}}),
        ),
    )
    con.commit()
    con.close()
    return db_path


def _make_cursor_workspace_db(ws_dir: Path, composer_id: str = "comp-rel-1", folder_uri: str = "file:///C:/Projects/cursor-app") -> Path:
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "workspace.json").write_text(json.dumps({"folder": folder_uri}), encoding="utf-8")
    db_path = ws_dir / "state.vscdb"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "INSERT INTO ItemTable VALUES (?, ?)",
        (
            "composer.composerData",
            json.dumps({"allComposers": [{"composerId": composer_id, "name": "Cursor Portable Session", "createdAt": 1773200000000}]}),
        ),
    )
    con.commit()
    con.close()
    return db_path


def _make_opencode_db(db_path: Path, session_id: str = "oc-rel-1", total_tokens: int = 3500) -> Path:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE session (id TEXT PRIMARY KEY, title TEXT, directory TEXT, time_created INTEGER, time_updated INTEGER)")
    con.execute("CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("INSERT INTO session VALUES (?, 'OpenCode Portable', '/work/opencode-proj', 1773200000000, 1773200060000)", (session_id,))
    con.execute("INSERT INTO message VALUES ('m1', ?, 1773200001000, ?)", (session_id, json.dumps({"role": "user"})))
    con.execute(
        "INSERT INTO message VALUES ('m2', ?, 1773200005000, ?)",
        (
            session_id,
            json.dumps(
                {
                    "role": "assistant",
                    "modelID": "glm-5.3-flash",
                    "tokens": {"total": total_tokens, "input": 500, "output": 200, "reasoning": 0, "cache": {"read": total_tokens - 700, "write": 0}},
                }
            ),
        ),
    )
    con.execute("INSERT INTO part VALUES ('p1', 'm1', ?, 1773200001000, ?)", (session_id, json.dumps({"type": "text", "text": "Hi"})))
    con.execute("INSERT INTO part VALUES ('p2', 'm2', ?, 1773200005000, ?)", (session_id, json.dumps({"type": "text", "text": "Hello"})))
    con.commit()
    con.close()
    return db_path


def _make_copilot_cli_db(db_path: Path, session_id: str = "cop-cli-1", in_tok: int = 2000, out_tok: int = 150) -> Path:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, cwd TEXT, repository TEXT, host_type TEXT, branch TEXT, summary TEXT, created_at TEXT, updated_at TEXT)")
    con.execute("CREATE TABLE turns (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, user_message TEXT, assistant_response TEXT, timestamp TEXT)")
    con.execute(
        "CREATE TABLE assistant_usage_events (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, model TEXT, copilot_usage_model TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, reasoning_tokens INTEGER, event_id TEXT)"
    )
    con.execute("INSERT INTO sessions VALUES (?, '/work/cop', 'org/cop', 'local', 'main', 'Copilot CLI test', '2026-09-15T13:19:00Z', '2026-09-15T13:20:00Z')", (session_id,))
    con.execute("INSERT INTO turns VALUES (1, ?, 0, 'Explain', 'Done', '2026-09-15T13:19:10Z')", (session_id,))
    con.execute("INSERT INTO assistant_usage_events VALUES (1, ?, 0, 'gpt-5', 'gpt-5', ?, ?, 1000, 0, 0, 'e1')", (session_id, in_tok, out_tok))
    con.commit()
    con.close()
    return db_path


def _clear_agent_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "CLAUDE_CONFIG_DIR",
        "CODEX_HOME",
        "CURSOR_USER_DATA_DIR",
        "CURSOR_DATA_DIR",
        "COPILOT_HOME",
        "VSCODE_USER_DATA_DIR",
        "VSCODE_APPDATA",
        "OPENCODE_DATA_DIR",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "ANTIGRAVITY_DATA_DIR",
        "ANTIGRAVITY_HOME",
        "GEMINI_HOME",
        "PI_CODING_AGENT_DIR",
        "AGENT_WRAPPED_LOGS_DIR",
        "AGENT_WRAPPED_DB",
    ):
        monkeypatch.delenv(key, raising=False)


def _patch_fake_home(monkeypatch: pytest.MonkeyPatch, fake_home: Path) -> None:
    _clear_agent_env(monkeypatch)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    monkeypatch.setenv("APPDATA", str(fake_home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(fake_home / "AppData" / "Local"))


# ------------------------------------------------------------------
# 1. Full Simulated Unseen Machine Auto-Discovery (Fake $HOME)
# ------------------------------------------------------------------
def test_fake_home_auto_discovery_reads_all_8_local_agents_with_cjk_user(tmp_path, monkeypatch):
    fake_home = tmp_path / "测试 用户 Alice"
    fake_home.mkdir()
    _patch_fake_home(monkeypatch, fake_home)

    # 1) Claude Code inside an encoded project slug containing "token" + a subagent + a decoy oauth_token.json
    claude_proj = fake_home / ".claude" / "projects" / "C--Users-Alice-my-token-counter"
    (claude_proj / "11111111-2222-3333-4444-555555555555" / "subagents").mkdir(parents=True)
    (claude_proj / "11111111-2222-3333-4444-555555555555.jsonl").write_text(
        '{"type":"user","sessionId":"11111111-2222-3333-4444-555555555555","cwd":"C:/Users/Alice/my-token-counter","timestamp":"2026-08-01T10:00:00Z","message":{"role":"user","content":"Count tokens"}}\n'
        '{"type":"assistant","sessionId":"11111111-2222-3333-4444-555555555555","timestamp":"2026-08-01T10:00:05Z","message":{"id":"cm1","role":"assistant","model":"claude-sonnet-4-5","content":"Done","usage":{"input_tokens":100,"cache_read_input_tokens":400,"output_tokens":50}}}\n',
        encoding="utf-8",
    )
    (claude_proj / "11111111-2222-3333-4444-555555555555" / "subagents" / "agent-sub1.jsonl").write_text(
        '{"type":"user","sessionId":"11111111-2222-3333-4444-555555555555","timestamp":"2026-08-01T10:01:00Z","message":{"role":"user","content":"Subtask"}}\n'
        '{"type":"assistant","sessionId":"11111111-2222-3333-4444-555555555555","timestamp":"2026-08-01T10:01:05Z","message":{"id":"cm2","role":"assistant","model":"claude-sonnet-4-5","content":"Subdone","usage":{"input_tokens":200,"cache_read_input_tokens":300,"output_tokens":50}}}\n',
        encoding="utf-8",
    )
    # Must be blocked by privacy filter even inside valid Claude project dir
    (claude_proj / "oauth_token.json").write_text('{"access_token":"never-read"}', encoding="utf-8")

    # 2) Codex CLI: plain .jsonl in sessions/ + .jsonl.zst in archived_sessions/
    codex_sess = fake_home / ".codex" / "sessions" / "2026" / "08" / "02"
    codex_arch = fake_home / ".codex" / "archived_sessions"
    codex_sess.mkdir(parents=True)
    codex_arch.mkdir(parents=True)
    (codex_sess / "rollout-1.jsonl").write_text((FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    zst_payload = (
        '{"type":"session_meta","timestamp":"2026-08-03T10:00:00Z","payload":{"id":"codex-zst-1","cwd":"/work/zst"}}\n'
        '{"type":"response_item","timestamp":"2026-08-03T10:00:01Z","payload":{"type":"message","role":"user","content":"Archived chat"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-08-03T10:00:02Z","payload":{"model":"gpt-5.4","response_id":"zr1","usage":{"input_tokens":600,"output_tokens":100,"total_tokens":700}}}\n'
    ).encode("utf-8")
    (codex_arch / "rollout-zst.jsonl.zst").write_bytes(zstd.ZstdCompressor().compress(zst_payload))

    # 3) Cursor globalStorage + workspaceStorage (platform-specific base)
    if sys.platform.startswith("win"):
        cursor_user = fake_home / "AppData" / "Roaming" / "Cursor" / "User"
        vscode_user = fake_home / "AppData" / "Roaming" / "Code" / "User"
        opencode_dir = fake_home / "AppData" / "Local" / "opencode"
    elif sys.platform == "darwin":
        cursor_user = fake_home / "Library" / "Application Support" / "Cursor" / "User"
        vscode_user = fake_home / "Library" / "Application Support" / "Code" / "User"
        opencode_dir = fake_home / "Library" / "Application Support" / "opencode"
    else:
        cursor_user = fake_home / ".config" / "Cursor" / "User"
        vscode_user = fake_home / ".config" / "Code" / "User"
        opencode_dir = fake_home / ".local" / "share" / "opencode"

    _make_cursor_global_db(cursor_user / "globalStorage" / "state.vscdb", composer_id="comp-rel-1", tokens=120)
    _make_cursor_workspace_db(cursor_user / "workspaceStorage" / "ws1", composer_id="comp-rel-1")

    # 4) GitHub Copilot: VS Code workspaceStorage + emptyWindowChatSessions + Copilot CLI SQLite
    cop_ws = vscode_user / "workspaceStorage" / "ws-cop"
    (cop_ws / "chatSessions").mkdir(parents=True)
    (cop_ws / "workspace.json").write_text('{"folder":"file:///work/cop-repo"}', encoding="utf-8")
    (cop_ws / "chatSessions" / "s1.json").write_text((FIXTURES / "copilot_session.json").read_text(encoding="utf-8"), encoding="utf-8")
    _make_copilot_cli_db(fake_home / ".copilot" / "session-store.db", session_id="cop-cli-1", in_tok=2000, out_tok=150)

    # 5) OpenCode: both opencode.db and opencode-beta.db
    _make_opencode_db(opencode_dir / "opencode.db", session_id="oc-main", total_tokens=3000)
    _make_opencode_db(opencode_dir / "opencode-beta.db", session_id="oc-beta", total_tokens=1500)

    # 6) Antigravity: transcript.jsonl + duplicate trap transcript_full.jsonl
    ag_logs = fake_home / ".gemini" / "antigravity" / "brain" / "conv-real-1" / ".system_generated" / "logs"
    ag_logs.mkdir(parents=True)
    ag_txt = (
        '{"step_index":0,"type":"USER_INPUT","created_at":"2026-08-04T10:00:00Z","content":"Check release"}\n'
        '{"step_index":1,"type":"PLANNER_RESPONSE","status":"DONE","created_at":"2026-08-04T10:00:05Z","model":"gemini-3-pro","content":"All clear","input_tokens":500,"cache_read_tokens":1500,"output_tokens":100}\n'
    )
    (ag_logs / "transcript.jsonl").write_text(ag_txt, encoding="utf-8")
    (ag_logs / "transcript_full.jsonl").write_text(ag_txt, encoding="utf-8")

    # 7) Pi Agent inside encoded slug containing "token" AND without model_change/cacheRead
    pi_dir = fake_home / ".pi" / "agent" / "sessions" / "--Users-Alice-token-lab--"
    pi_dir.mkdir(parents=True)
    (pi_dir / "2026-08-05_pi1.jsonl").write_text(
        '{"type":"session","version":1,"id":"pi-rel-1","timestamp":"2026-08-05T10:00:00Z","cwd":"/Users/Alice/token-lab"}\n'
        '{"type":"message","id":"pm1","parentId":"pi-rel-1","timestamp":"2026-08-05T10:00:01Z","message":{"role":"user","content":"Hello Pi"}}\n'
        '{"type":"message","id":"pm2","parentId":"pm1","timestamp":"2026-08-05T10:00:03Z","message":{"role":"assistant","model":"local-llm","content":"Hi Alice","usage":{"input":400,"output":100,"totalTokens":500}}}\n',
        encoding="utf-8",
    )

    # 8) Standard Harness v1 in ~/.agent-wrapped/logs
    v1_dir = fake_home / ".agent-wrapped" / "logs"
    v1_dir.mkdir(parents=True)
    (v1_dir / "custom.jsonl").write_text(
        '{"schema":"agent-wrapped/v1","type":"session","agent":"MyHarness","session_id":"h1","timestamp":"2026-08-06T10:00:00Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"h1","role":"user","content":"Go","timestamp":"2026-08-06T10:00:01Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"h1","role":"assistant","content":"Done","usage":{"input_tokens":300,"output_tokens":50,"total_tokens":350},"timestamp":"2026-08-06T10:00:02Z"}\n',
        encoding="utf-8",
    )

    # Run full auto-discovery + scan pipeline!
    sources = DiscoveryScanner().discover()
    active = [s for s in sources if not s.skipped]
    discovered_agents = {s.agent_name for s in active}
    assert {
        "Claude Code",
        "Codex CLI",
        "Cursor",
        "GitHub Copilot",
        "OpenCode",
        "Antigravity",
        "Pi Agent",
        "Custom Harness",
    }.issubset(discovered_agents)

    # Ensure oauth_token.json was never included in candidate files
    all_candidates = [f for s in active for f in s.files]
    assert not any("oauth_token.json" in f for f in all_candidates)
    assert not any("transcript_full.jsonl" in f for f in all_candidates)

    db = Database(tmp_path / "stranger.db")
    try:
        summary = ScanPipeline(db).scan_sources(active)
        assert summary.error_files == 0
        sessions = db.list_sessions()
        stats = build_analytics(sessions)
        assert stats["agent_count"] == 8
        # Claude(550+550) + Codex(275+700) + Cursor(120) + Copilot(100+2150) + OpenCode(3000+1500) + Antigravity(2100) + Pi(500) + MyHarness(350) = 11895
        assert stats["total_tokens"] == 11_895
        # Verify Cursor workspace stub enriched project_name WITHOUT clobbering globalStorage messages
        cursor_sess = [s for s in sessions if s["source_agent"] == "Cursor"]
        assert len(cursor_sess) == 1
        assert cursor_sess[0]["project_name"] == "cursor-app"
        assert cursor_sess[0]["message_count"] == 2
        assert cursor_sess[0]["total_tokens"] == 120
    finally:
        db.close()


# ------------------------------------------------------------------
# 2. Relocated / Renamed Directories & Env-Var Override Resilience
# ------------------------------------------------------------------
def test_env_var_overrides_and_renamed_dirs_for_all_adapters(tmp_path, monkeypatch):
    fake_home = tmp_path / "empty_home"
    fake_home.mkdir()
    _patch_fake_home(monkeypatch, fake_home)

    custom_root = tmp_path / "自定义磁盘路径" / "moved_agents"
    # Point every env var to non-standard directory names
    claude_dir = custom_root / "my_claude_projects" / "projects"
    codex_dir = custom_root / "my_codex_store" / "sessions"
    cursor_dir = custom_root / "portable_cursor"
    copilot_cli_dir = custom_root / "my_copilot_cli_data"  # NOT named ".copilot"!
    vscode_dir = custom_root / "portable_vscode"
    opencode_dir = custom_root / "my_opencode"
    agy_dir = custom_root / "my_agy"
    pi_dir = custom_root / "my_pi_sessions" / "sessions"
    v1_dir = custom_root / "my_harness_out"

    claude_dir.mkdir(parents=True)
    codex_dir.mkdir(parents=True)
    copilot_cli_dir.mkdir(parents=True)
    (vscode_dir / "User" / "workspaceStorage" / "w1" / "chatSessions").mkdir(parents=True)
    opencode_dir.mkdir(parents=True)
    (agy_dir / "brain" / "c-env" / ".system_generated" / "logs").mkdir(parents=True)
    pi_dir.mkdir(parents=True)
    v1_dir.mkdir(parents=True)

    (claude_dir / "c1.jsonl").write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    (codex_dir / "r1.jsonl").write_text((FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    _make_cursor_global_db(cursor_dir / "User" / "globalStorage" / "state.vscdb", composer_id="comp-env", tokens=80)
    _make_copilot_cli_db(copilot_cli_dir / "session-store.db", session_id="cop-env", in_tok=500, out_tok=50)
    (vscode_dir / "User" / "workspaceStorage" / "w1" / "chatSessions" / "s.json").write_text(
        (FIXTURES / "copilot_session.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    _make_opencode_db(opencode_dir / "opencode.db", session_id="oc-env", total_tokens=900)
    (agy_dir / "brain" / "c-env" / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        '{"step_index":0,"type":"USER_INPUT","created_at":"2026-08-04T10:00:00Z","content":"Hi"}\n'
        '{"step_index":1,"type":"PLANNER_RESPONSE","status":"DONE","created_at":"2026-08-04T10:00:05Z","model":"g3","content":"Yo","input_tokens":100,"cache_read_tokens":200,"output_tokens":50}\n',
        encoding="utf-8",
    )
    (pi_dir / "p1.jsonl").write_text(
        '{"type":"session","version":1,"id":"pi-env","timestamp":"2026-08-05T10:00:00Z","cwd":"/work/p"}\n'
        '{"type":"message","id":"m1","parentId":"pi-env","timestamp":"2026-08-05T10:00:01Z","message":{"role":"user","content":"Go"}}\n',
        encoding="utf-8",
    )
    (v1_dir / "h.jsonl").write_text(
        '{"schema":"agent-wrapped/v1","type":"session","agent":"EnvHarness","session_id":"e1","timestamp":"2026-08-06T10:00:00Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"e1","role":"user","content":"Run","timestamp":"2026-08-06T10:00:01Z"}\n',
        encoding="utf-8",
    )

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))  # direct projects dir!
    monkeypatch.setenv("CODEX_HOME", str(codex_dir))  # direct sessions dir!
    monkeypatch.setenv("CURSOR_USER_DATA_DIR", str(cursor_dir))
    monkeypatch.setenv("COPILOT_HOME", str(copilot_cli_dir))
    monkeypatch.setenv("VSCODE_USER_DATA_DIR", str(vscode_dir))
    monkeypatch.setenv("OPENCODE_DATA_DIR", str(opencode_dir))
    monkeypatch.setenv("ANTIGRAVITY_HOME", str(agy_dir))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(pi_dir))  # direct sessions dir!
    monkeypatch.setenv("AGENT_WRAPPED_LOGS_DIR", str(v1_dir))

    sources = DiscoveryScanner().discover()
    active = [s for s in sources if not s.skipped and s.file_count > 0]
    db = Database(tmp_path / "env_override.db")
    try:
        summary = ScanPipeline(db).scan_sources(active)
        assert summary.error_files == 0
        agents_found = {s["source_agent"] for s in db.list_sessions()}
        assert agents_found == {
            "Claude Code",
            "Codex CLI",
            "Cursor",
            "GitHub Copilot",
            "OpenCode",
            "Antigravity",
            "Pi Agent",
            "EnvHarness",
        }
    finally:
        db.close()


def test_custom_path_scan_survives_arbitrary_folder_renames_logs_dir_and_noise_flood(tmp_path):
    """If a user copies/renames agent folders into a backup dir (including `logs/`,
    `tokenizer/`, `cookiecutter/`, and 1500 noisy .md/.txt files), `--path` still
    discovers and parses EVERY agent accurately without session ID collisions."""
    backup = tmp_path / "任意备份目录"
    (backup / "tokenizer" / "a").mkdir(parents=True)
    (backup / "cookiecutter-app" / "b").mkdir(parents=True)
    (backup / "logs" / "sub").mkdir(parents=True)
    (backup / "moved_agy_1").mkdir(parents=True)
    (backup / "moved_agy_2" / "logs").mkdir(parents=True)
    (backup / "noise_docs").mkdir(parents=True)

    # 1,500 noisy .md/.txt/.log files that must NOT crowd out real agent files
    for i in range(1500):
        (backup / "noise_docs" / f"note_{i:04d}.md").write_text("# unrelated note\n", encoding="utf-8")

    # Relocated agent files under completely non-standard folder names
    (backup / "tokenizer" / "a" / "any_claude.jsonl").write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    (backup / "cookiecutter-app" / "b" / "any_codex.jsonl").write_text((FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    _make_cursor_global_db(backup / "logs" / "sub" / "renamed_cursor.vscdb", composer_id="c-moved", tokens=60)
    _make_opencode_db(backup / "logs" / "moved_oc.db", session_id="oc-moved", total_tokens=400)
    (backup / "logs" / "harness_v1.jsonl").write_text(
        '{"schema":"agent-wrapped/v1","type":"session","agent":"MovedHarness","session_id":"mh1","timestamp":"2026-08-06T10:00:00Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"usage","session_id":"mh1","message_id":"u1","input_tokens":100,"output_tokens":50,"total_tokens":150}\n',
        encoding="utf-8",
    )

    # Two Antigravity transcripts moved OUT of `.system_generated/logs/` must NOT collide on `antigravity:transcript`!
    ag_body = (
        '{"step_index":0,"type":"USER_INPUT","created_at":"2026-08-04T10:00:00Z","content":"Moved transcript"}\n'
        '{"step_index":1,"type":"PLANNER_RESPONSE","status":"DONE","created_at":"2026-08-04T10:00:05Z","model":"g3","content":"Ok","input_tokens":50,"cache_read_tokens":50,"output_tokens":20}\n'
    )
    (backup / "moved_agy_1" / "transcript.jsonl").write_text(ag_body, encoding="utf-8")
    (backup / "moved_agy_2" / "logs" / "transcript.jsonl").write_text(ag_body, encoding="utf-8")

    # ChatGPT ZIP inside backup dir
    with zipfile.ZipFile(backup / "my_gpt_backup.zip", "w") as zf:
        zf.write(FIXTURES / "chatgpt_conversations.json", arcname="nested/conversations.json")

    sources = DiscoveryScanner(custom_paths=[backup]).discover()
    assert len(sources) == 1
    assert sources[0].parseable_count == 8

    db = Database(tmp_path / "relocated.db")
    try:
        summary = ScanPipeline(db).scan_sources(sources)
        assert summary.parsed_files == 8
        sessions = db.list_sessions()
        ag_ids = {s["session_id"] for s in sessions if s["source_agent"] == "Antigravity"}
        assert ag_ids == {"antigravity:moved_agy_1", "antigravity:moved_agy_2"}
        assert {s["source_agent"] for s in sessions} == {
            "Claude Code",
            "Codex CLI",
            "Cursor",
            "OpenCode",
            "Antigravity",
            "MovedHarness",
            "ChatGPT",
        }
    finally:
        db.close()


# ------------------------------------------------------------------
# 3. Large First-Line (>48 KB) JSONL Detection & Parsing Stress Test
# ------------------------------------------------------------------
def test_large_first_line_over_32kb_is_detected_by_all_jsonl_adapters(tmp_path):
    """Real coding agent logs frequently exceed 32KB on line 1 (large diffs, system
    instructions, snapshots). Every JSONL adapter must still detect & parse them."""
    big_blob = "X" * 52_000  # > 32,768 byte registry preview buffer

    files_expected: list[tuple[Path, str]] = []

    f_claude = tmp_path / "big_claude.jsonl"
    f_claude.write_text(
        json.dumps({"type": "user", "sessionId": "big-c1", "timestamp": "2026-08-01T10:00:00Z", "message": {"role": "user", "content": big_blob}}) + "\n"
        + json.dumps({"type": "assistant", "sessionId": "big-c1", "timestamp": "2026-08-01T10:00:05Z", "message": {"id": "m1", "role": "assistant", "model": "claude-sonnet-4-5", "content": "ok", "usage": {"input_tokens": 5000, "output_tokens": 20}}}) + "\n",
        encoding="utf-8",
    )
    files_expected.append((f_claude, "claude_code"))

    f_codex = tmp_path / "big_codex.jsonl"
    f_codex.write_text(
        json.dumps({"type": "session_meta", "timestamp": "2026-08-01T10:00:00Z", "payload": {"id": "big-cx1", "cwd": "/repo", "base_instructions": big_blob}}) + "\n"
        + json.dumps({"type": "response_item", "timestamp": "2026-08-01T10:00:02Z", "payload": {"type": "message", "role": "user", "content": "hi"}}) + "\n",
        encoding="utf-8",
    )
    files_expected.append((f_codex, "codex_cli"))

    f_cop = tmp_path / "big_copilot.jsonl"
    f_cop.write_text(
        json.dumps({"kind": 0, "v": {"version": 3, "sessionId": "big-cop1", "creationDate": 1773200000000, "responderUsername": "GitHub Copilot", "customTitle": big_blob[:100], "requests": [{"requestId": "r1", "message": {"text": big_blob}, "response": [{"value": "done"}]}]}}) + "\n",
        encoding="utf-8",
    )
    files_expected.append((f_cop, "github_copilot"))

    f_ag = tmp_path / "big_ag.jsonl"
    f_ag.write_text(
        json.dumps({"step_index": 0, "type": "USER_INPUT", "created_at": "2026-08-01T10:00:00Z", "content": big_blob}) + "\n"
        + json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-08-01T10:00:05Z", "model": "g3", "content": "ok", "input_tokens": 100, "output_tokens": 20}) + "\n",
        encoding="utf-8",
    )
    files_expected.append((f_ag, "antigravity"))

    f_pi = tmp_path / "big_pi.jsonl"
    f_pi.write_text(
        json.dumps({"type": "session", "version": 1, "id": "big-pi1", "timestamp": "2026-08-01T10:00:00Z", "cwd": "/repo", "extra": big_blob}) + "\n"
        + json.dumps({"type": "message", "id": "m1", "parentId": "big-pi1", "timestamp": "2026-08-01T10:00:01Z", "message": {"role": "user", "content": "hi"}}) + "\n",
        encoding="utf-8",
    )
    files_expected.append((f_pi, "pi_agent"))

    f_v1 = tmp_path / "big_v1.jsonl"
    f_v1.write_text(
        json.dumps({"schema": "agent-wrapped/v1", "type": "turn", "agent": "BigHarness", "session_id": "bv1", "role": "user", "content": big_blob, "timestamp": "2026-08-01T10:00:00Z"}) + "\n",
        encoding="utf-8",
    )
    files_expected.append((f_v1, "standard_v1"))

    adapters = default_adapters()
    for path, expected_name in files_expected:
        adp, det = detect_adapter(path, adapters)
        assert adp is not None and adp.adapter_name == expected_name, f"{path.name} failed detection: {det}"
        res = adp.parse(path)
        assert res.status == "parsed", f"{path.name} failed parse: {res.error}"
        assert len(res.sessions) == 1


# ------------------------------------------------------------------
# 4. Active Write-Locked WAL SQLite & Special-Character Path Test
# ------------------------------------------------------------------
def test_readonly_sqlite_adapters_handle_special_chars_and_active_wal_lock(tmp_path):
    """Simulates Cursor / OpenCode / Copilot CLI running live (holding WAL write lock)
    inside a path containing Chinese, spaces, '#', '%', and parentheses."""
    tricky_dir = tmp_path / "用户 #1 (测试 100%)"
    tricky_dir.mkdir(parents=True)

    cur_db = _make_cursor_global_db(tricky_dir / "state.vscdb", composer_id="c-lock", tokens=200)
    oc_db = _make_opencode_db(tricky_dir / "opencode.db", session_id="oc-lock", total_tokens=1000)
    cop_db = _make_copilot_cli_db(tricky_dir / "session-store.db", session_id="cop-lock", in_tok=600, out_tok=40)

    cases = [
        (cur_db, CursorAdapter(), "cursor"),
        (oc_db, OpenCodeAdapter(), "opencode"),
        (cop_db, GitHubCopilotAdapter(), "github_copilot"),
    ]
    for db_path, adapter, expected_name in cases:
        # Hold an open WAL write lock from another connection
        locker = sqlite3.connect(db_path)
        locker.execute("PRAGMA journal_mode=WAL")
        locker.execute("BEGIN IMMEDIATE")
        try:
            det = adapter.detect(db_path)
            assert det.matched is True, f"{expected_name} failed detect under WAL lock"
            res = adapter.parse(db_path)
            assert res.status == "parsed", f"{expected_name} failed parse under WAL lock: {res.error}"
            assert len(res.sessions) == 1
        finally:
            locker.rollback()
            locker.close()


# ------------------------------------------------------------------
# 5. Privacy Boundaries, Cross-Platform Paths, & Empty-Machine UX
# ------------------------------------------------------------------
def test_privacy_boundaries_distinguish_secrets_from_legitimate_dev_dirs():
    # Must ALWAYS remain blocked
    assert is_sensitive(Path("C:/Users/demo/.ssh/id_rsa"))
    assert is_sensitive(Path("C:/Users/demo/AppData/Local/Google/Chrome/User Data/Default/Cookies"))
    assert is_sensitive(Path("C:/Users/demo/AppData/Roaming/1Password/vault.json"))
    assert is_sensitive(Path("C:/Users/demo/project/.env"))
    assert is_sensitive(Path("C:/Users/demo/project/.env.local"))
    assert is_sensitive(Path("C:/Users/demo/my_secrets/chat.jsonl"))
    assert is_sensitive(Path("C:/Users/demo/oauth_token/chat.jsonl"))
    assert is_sensitive(Path("C:/Users/demo/.claude/oauth_token.json"))
    assert is_sensitive(Path("C:/Users/demo/.claude/projects/C--Work-token-counter/oauth_token.json"))
    assert is_sensitive(Path("C:/Users/demo/.codex/api_secret.json"))
    assert is_sensitive(Path("C:/Users/demo/project/accessToken.json"))
    assert is_sensitive(Path("C:/Users/demo/project/mySecret.json"))

    # Legitimate developer & Agent paths must NOT be falsely blocked
    assert not is_sensitive(Path("C:/Users/demo/tokenizer/session.jsonl"))
    assert not is_sensitive(Path("C:/Users/demo/cookiecutter-app/session.jsonl"))
    assert not is_sensitive(Path("C:/Users/demo/.claude/projects/C--Work-token-counter/11111111-2222-3333-4444-555555555555.jsonl"))
    assert not is_sensitive(Path("/Users/bob/.claude/projects/-Users-bob-token-service/abc.jsonl"))
    assert not is_sensitive(Path("/Users/bob/.pi/agent/sessions/--Users-bob-token-lab--/2026-01-01.jsonl"))
    assert not is_sensitive(Path("C:/Users/demo/.gemini/antigravity/brain/conv-1/.system_generated/logs/transcript.jsonl"))
    assert not is_sensitive(Path("C:/Users/demo/.agent-wrapped/logs/harness.jsonl"))


@pytest.mark.parametrize("platform_name", ["win32", "darwin", "linux"])
def test_os_platform_data_dirs_and_xdg_resolution(platform_name, tmp_path, monkeypatch):
    fake_home = tmp_path / f"home_{platform_name}"
    fake_home.mkdir()
    _patch_fake_home(monkeypatch, fake_home)
    monkeypatch.setattr(sys, "platform", platform_name)
    if platform_name == "linux":
        monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_home / ".xdg_cfg"))
        monkeypatch.setenv("XDG_DATA_HOME", str(fake_home / ".xdg_data"))

    cursor_dirs = CursorAdapter().data_dirs()
    copilot_dirs = GitHubCopilotAdapter().data_dirs()
    opencode_dirs = OpenCodeAdapter().data_dirs()
    claude_dirs = ClaudeCodeAdapter().data_dirs()
    codex_dirs = CodexCLIAdapter().data_dirs()

    assert cursor_dirs and copilot_dirs and opencode_dirs and claude_dirs and codex_dirs
    if platform_name == "darwin":
        assert any("Library" in str(p) and "Cursor" in str(p) for p in cursor_dirs)
        assert any("Library" in str(p) and "Code" in str(p) for p in copilot_dirs)
    elif platform_name == "linux":
        assert any(".xdg_cfg" in str(p) and "Cursor" in str(p) for p in cursor_dirs)
        assert any(".xdg_cfg" in str(p) and "Code" in str(p) for p in copilot_dirs)
        assert any(".xdg_data" in str(p) and "opencode" in str(p) for p in opencode_dirs)


def test_empty_machine_and_empty_agent_dirs_graceful_cli_exit(tmp_path, monkeypatch):
    fake_home = tmp_path / "brand_new_user"
    fake_home.mkdir()
    _patch_fake_home(monkeypatch, fake_home)

    db_file = tmp_path / "empty.db"
    out_dir = tmp_path / "out_empty"

    # Case A: Brand-new machine with ZERO agent directories
    assert cli.main(["--db", str(db_file), "discover", "--json"]) == 0
    assert cli.main(["--db", str(db_file), "wrap", "--yes", "--no-open", "--no-cards", "--out", str(out_dir)]) == 0

    # Case B: Agent directory exists (`~/.claude/projects`) but has 0 files
    (fake_home / ".claude" / "projects").mkdir(parents=True)
    assert cli.main(["--db", str(db_file), "wrap", "--yes", "--no-open", "--no-cards", "--out", str(out_dir)]) == 0
    assert (out_dir / "agent_wrapped_report.json").exists()
    assert (out_dir / "agent_wrapped_report.md").exists()


def test_packaged_required_assets_all_exist():
    assets_dir = resource_root() / "assets"
    assert assets_dir.is_dir()
    missing = [name for name in REQUIRED_ASSETS if not (assets_dir / name).is_file()]
    assert missing == [], f"Missing required card assets: {missing}"
