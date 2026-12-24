"""End-to-end packaged installation smoke test (simulates an unseen user machine).

Runs the installed `agent-wrapped` console entrypoint from a temporary working directory
completely outside the source tree against:
  1. A clean fake user HOME (with Chinese + space characters) containing all 8 local
     auto-discovered Agent platforms + privacy decoys + duplicate traps.
  2. A brand-new empty fake HOME (zero Agent directories).
  3. A relocated custom `--path` backup directory (with `logs/` and renamed folders).

Verifies `doctor`, `discover`, `wrap`, exact token accounting, JSON/CSV/Markdown exports,
and all 4 themes x 4 pages PNG share cards + contact sheet.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import zstandard as zstd


def _build_cursor_global(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value BLOB)")
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        (
            "composerData:smoke-c1",
            json.dumps(
                {
                    "composerId": "smoke-c1",
                    "name": "Smoke Cursor",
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
        ("bubbleId:smoke-c1:b1", json.dumps({"bubbleId": "b1", "type": 1, "text": "Hello", "tokenCount": {"inputTokens": 60, "outputTokens": 0}})),
    )
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        ("bubbleId:smoke-c1:b2", json.dumps({"bubbleId": "b2", "type": 2, "text": "World", "tokenCount": {"inputTokens": 0, "outputTokens": 40}})),
    )
    con.commit()
    con.close()


def _build_cursor_ws(ws_dir: Path) -> None:
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "workspace.json").write_text('{"folder":"file:///work/smoke-cursor-proj"}', encoding="utf-8")
    con = sqlite3.connect(ws_dir / "state.vscdb")
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "INSERT INTO ItemTable VALUES (?, ?)",
        ("composer.composerData", json.dumps({"allComposers": [{"composerId": "smoke-c1", "name": "Smoke Cursor", "createdAt": 1773200000000}]})),
    )
    con.commit()
    con.close()


def _build_opencode(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE session (id TEXT PRIMARY KEY, title TEXT, directory TEXT, time_created INTEGER, time_updated INTEGER)")
    con.execute("CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("INSERT INTO session VALUES ('oc-s1', 'Smoke OpenCode', '/work/oc', 1773200000000, 1773200060000)")
    con.execute("INSERT INTO message VALUES ('m1', 'oc-s1', 1773200001000, ?)", (json.dumps({"role": "user"}),))
    con.execute(
        "INSERT INTO message VALUES ('m2', 'oc-s1', 1773200005000, ?)",
        (json.dumps({"role": "assistant", "modelID": "glm-5", "tokens": {"total": 1000, "input": 200, "output": 100, "cache": {"read": 700, "write": 0}}}),),
    )
    con.execute("INSERT INTO part VALUES ('p1', 'm1', 'oc-s1', 1773200001000, ?)", (json.dumps({"type": "text", "text": "Hi"}),))
    con.execute("INSERT INTO part VALUES ('p2', 'm2', 'oc-s1', 1773200005000, ?)", (json.dumps({"type": "text", "text": "Done"}),))
    con.commit()
    con.close()


def _build_copilot_cli(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, cwd TEXT, repository TEXT, host_type TEXT, branch TEXT, summary TEXT, created_at TEXT, updated_at TEXT)")
    con.execute("CREATE TABLE turns (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, user_message TEXT, assistant_response TEXT, timestamp TEXT)")
    con.execute(
        "CREATE TABLE assistant_usage_events (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, model TEXT, copilot_usage_model TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, reasoning_tokens INTEGER, event_id TEXT)"
    )
    con.execute("INSERT INTO sessions VALUES ('cop-s1', '/work/cop', 'org/cop', 'local', 'main', 'Smoke Copilot', '2026-09-15T10:00:00Z', '2026-09-15T10:01:00Z')")
    con.execute("INSERT INTO turns VALUES (1, 'cop-s1', 0, 'Hi', 'Yo', '2026-09-15T10:00:05Z')")
    con.execute("INSERT INTO assistant_usage_events VALUES (1, 'cop-s1', 0, 'gpt-5', 'gpt-5', 500, 100, 200, 0, 0, 'e1')")
    con.commit()
    con.close()


def _clean_env(fake_home: Path) -> dict[str, str]:
    env = dict(os.environ)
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
        env.pop(key, None)
    env["HOME"] = str(fake_home)
    env["USERPROFILE"] = str(fake_home)
    env["APPDATA"] = str(fake_home / "AppData" / "Roaming")
    env["LOCALAPPDATA"] = str(fake_home / "AppData" / "Local")
    env["PYTHONUTF8"] = "1"
    return env


def _populate_fake_home(fake_home: Path) -> int:
    """Populate fake_home with all 8 local platforms; returns exact expected total tokens."""
    # 1. Claude Code (550 tokens) + decoy oauth_token.json
    c_proj = fake_home / ".claude" / "projects" / "C--Work-token-counter"
    c_proj.mkdir(parents=True)
    (c_proj / "11111111-2222-3333-4444-555555555555.jsonl").write_text(
        '{"type":"user","sessionId":"11111111-2222-3333-4444-555555555555","cwd":"/work/token-counter","timestamp":"2026-08-01T10:00:00Z","message":{"role":"user","content":"Check"}}\n'
        '{"type":"assistant","sessionId":"11111111-2222-3333-4444-555555555555","timestamp":"2026-08-01T10:00:05Z","message":{"id":"m1","role":"assistant","model":"claude-sonnet-4-5","content":"OK","usage":{"input_tokens":100,"cache_read_input_tokens":400,"output_tokens":50}}}\n',
        encoding="utf-8",
    )
    (c_proj / "oauth_token.json").write_text('{"secret":"never-read"}', encoding="utf-8")

    # 2. Codex CLI plain (300) + .jsonl.zst (700)
    cx_s = fake_home / ".codex" / "sessions" / "2026" / "08" / "02"
    cx_a = fake_home / ".codex" / "archived_sessions"
    cx_s.mkdir(parents=True)
    cx_a.mkdir(parents=True)
    (cx_s / "rollout-1.jsonl").write_text(
        '{"type":"session_meta","timestamp":"2026-08-02T10:00:00Z","payload":{"id":"cx-s1","cwd":"/work/cx"}}\n'
        '{"type":"response_item","timestamp":"2026-08-02T10:00:01Z","payload":{"type":"message","role":"user","content":"Go"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-08-02T10:00:02Z","payload":{"model":"gpt-5.4","response_id":"r1","usage":{"input_tokens":250,"output_tokens":50,"total_tokens":300}}}\n',
        encoding="utf-8",
    )
    zst_data = (
        '{"type":"session_meta","timestamp":"2026-08-03T10:00:00Z","payload":{"id":"cx-z1","cwd":"/work/cx"}}\n'
        '{"type":"response_item","timestamp":"2026-08-03T10:00:01Z","payload":{"type":"message","role":"user","content":"Archived"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-08-03T10:00:02Z","payload":{"model":"gpt-5.4","response_id":"r2","usage":{"input_tokens":600,"output_tokens":100,"total_tokens":700}}}\n'
    ).encode("utf-8")
    (cx_a / "rollout-zst.jsonl.zst").write_bytes(zstd.ZstdCompressor().compress(zst_data))

    # 3-5. OS-specific bases for Cursor, VS Code Copilot, OpenCode
    if sys.platform.startswith("win"):
        cur_user = fake_home / "AppData" / "Roaming" / "Cursor" / "User"
        code_user = fake_home / "AppData" / "Roaming" / "Code" / "User"
        oc_dir = fake_home / "AppData" / "Local" / "opencode"
    elif sys.platform == "darwin":
        cur_user = fake_home / "Library" / "Application Support" / "Cursor" / "User"
        code_user = fake_home / "Library" / "Application Support" / "Code" / "User"
        oc_dir = fake_home / "Library" / "Application Support" / "opencode"
    else:
        cur_user = fake_home / ".config" / "Cursor" / "User"
        code_user = fake_home / ".config" / "Code" / "User"
        oc_dir = fake_home / ".local" / "share" / "opencode"

    # Cursor (100 tokens)
    _build_cursor_global(cur_user / "globalStorage" / "state.vscdb")
    _build_cursor_ws(cur_user / "workspaceStorage" / "ws1")

    # Copilot VS Code (150 tokens) + CLI (600 tokens)
    cop_ws = code_user / "workspaceStorage" / "ws1" / "chatSessions"
    cop_ws.mkdir(parents=True)
    (cop_ws.parent / "workspace.json").write_text('{"folder":"file:///work/cop"}', encoding="utf-8")
    (cop_ws / "s1.json").write_text(
        json.dumps(
            {
                "version": 3,
                "sessionId": "cop-vsc-1",
                "creationDate": 1773200000000,
                "responderUsername": "GitHub Copilot",
                "requests": [
                    {
                        "requestId": "r1",
                        "timestamp": 1773200001000,
                        "modelId": "gpt-4.1",
                        "message": {"text": "Help"},
                        "response": [{"value": "Sure"}],
                        "result": {"metadata": {"usage": {"promptTokens": 100, "outputTokens": 50, "totalTokens": 150}}},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    _build_copilot_cli(fake_home / ".copilot" / "session-store.db")

    # OpenCode (1000 tokens)
    _build_opencode(oc_dir / "opencode.db")

    # Antigravity (800 tokens) + transcript_full trap
    ag_dir = fake_home / ".gemini" / "antigravity" / "brain" / "conv-smoke-1" / ".system_generated" / "logs"
    ag_dir.mkdir(parents=True)
    ag_txt = (
        '{"step_index":0,"type":"USER_INPUT","created_at":"2026-08-04T10:00:00Z","content":"Smoke"}\n'
        '{"step_index":1,"type":"PLANNER_RESPONSE","status":"DONE","created_at":"2026-08-04T10:00:05Z","model":"gemini-3-pro","content":"OK","input_tokens":200,"cache_read_tokens":500,"output_tokens":100}\n'
    )
    (ag_dir / "transcript.jsonl").write_text(ag_txt, encoding="utf-8")
    (ag_dir / "transcript_full.jsonl").write_text(ag_txt, encoding="utf-8")

    # Pi Agent (400 tokens)
    pi_dir = fake_home / ".pi" / "agent" / "sessions" / "--Users-Smoke-token-lab--"
    pi_dir.mkdir(parents=True)
    (pi_dir / "p1.jsonl").write_text(
        '{"type":"session","version":1,"id":"pi-s1","timestamp":"2026-08-05T10:00:00Z","cwd":"/work/pi"}\n'
        '{"type":"message","id":"m1","parentId":"pi-s1","timestamp":"2026-08-05T10:00:01Z","message":{"role":"user","content":"Hi"}}\n'
        '{"type":"message","id":"m2","parentId":"m1","timestamp":"2026-08-05T10:00:02Z","message":{"role":"assistant","model":"local","content":"Hey","usage":{"input":300,"output":100,"totalTokens":400}}}\n',
        encoding="utf-8",
    )

    # Custom Harness v1 (250 tokens)
    v1_dir = fake_home / ".agent-wrapped" / "logs"
    v1_dir.mkdir(parents=True)
    (v1_dir / "h1.jsonl").write_text(
        '{"schema":"agent-wrapped/v1","type":"session","agent":"SmokeHarness","session_id":"sh1","timestamp":"2026-08-06T10:00:00Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"sh1","role":"user","content":"Run","timestamp":"2026-08-06T10:00:01Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"sh1","role":"assistant","content":"Done","usage":{"input_tokens":200,"output_tokens":50,"total_tokens":250},"timestamp":"2026-08-06T10:00:02Z"}\n',
        encoding="utf-8",
    )

    return 550 + 300 + 700 + 100 + 150 + 600 + 1000 + 800 + 400 + 250


def _run(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return proc


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test packaged `agent-wrapped` outside source checkout.")
    parser.add_argument("--exe", default=None, help="Path to installed `agent-wrapped` executable (defaults to PATH lookup).")
    parser.add_argument("--no-cards", action="store_true", help="Skip PNG card rendering (faster quick smoke).")
    args = parser.parse_args()

    exe = args.exe or shutil.which("agent-wrapped")
    if not exe:
        raise SystemExit("ERROR: `agent-wrapped` executable not found on PATH. Install wheel first.")

    with tempfile.TemporaryDirectory(prefix="aw_pkg_smoke_") as tmp_str:
        tmp = Path(tmp_str)
        work_cwd = tmp / "outside_repo_cwd"
        work_cwd.mkdir()

        # --- Scenario 1: Full unseen machine (CJK + spaces in HOME) ---
        fake_home = tmp / "陌生用户 测试"
        fake_home.mkdir()
        expected_tokens = _populate_fake_home(fake_home)
        env = _clean_env(fake_home)

        doc = json.loads(_run([exe, "doctor", "--json"], cwd=work_cwd, env=env).stdout)
        assert doc["python_ok"] is True, doc
        assert doc["pillow_installed"] is True, doc
        assert doc["zstandard_installed"] is True, doc
        assert doc["assets_dir_exists"] is True, doc
        assert doc["db_dir_writable"] is True, doc

        disc = json.loads(_run([exe, "discover", "--json"], cwd=work_cwd, env=env).stdout)
        active_agents = {item["agent_name"] for item in disc if not item["skipped"]}
        assert {
            "Claude Code",
            "Codex CLI",
            "Cursor",
            "GitHub Copilot",
            "OpenCode",
            "Antigravity",
            "Pi Agent",
            "Custom Harness",
        }.issubset(active_agents), f"Missing agents in discover: {active_agents}"

        out_dir = work_cwd / "wrapped_output"
        wrap_cmd = [exe, "wrap", "--yes", "--no-open", "--out", str(out_dir)]
        if args.no_cards:
            wrap_cmd.append("--no-cards")
        _run(wrap_cmd, cwd=work_cwd, env=env)

        report_json = out_dir / "agent_wrapped_report.json"
        assert report_json.exists()
        assert (out_dir / "agent_wrapped_sessions.csv").exists()
        assert (out_dir / "agent_wrapped_report.md").exists()

        data = json.loads(report_json.read_text(encoding="utf-8"))
        summary = data["summary"]
        assert summary["agent_count"] == 8, summary
        assert summary["session_count"] == 10, summary
        assert summary["total_tokens"] == expected_tokens, f"Expected {expected_tokens}, got {summary['total_tokens']}"

        if not args.no_cards:
            cards_dir = out_dir / "cards"
            assert (cards_dir / "agent_wrapped_share_series_contact_sheet.png").exists()
            pngs = [p for p in cards_dir.glob("*.png") if p.name.endswith(("_overview.png", "_agents.png", "_rhythm.png", "_workbench.png"))]
            assert len(pngs) == 16, f"Expected 16 card PNGs (4 themes x 4 pages), got {len(pngs)}"

        # --- Scenario 2: Brand-new empty machine (0 Agent dirs) ---
        empty_home = tmp / "empty_machine"
        empty_home.mkdir()
        empty_env = _clean_env(empty_home)
        _run([exe, "wrap", "--yes", "--no-open", "--no-cards", "--out", str(work_cwd / "empty_out")], cwd=work_cwd, env=empty_env)

        # --- Scenario 3: Custom relocated `--path` with `logs/` subfolder ---
        reloc = tmp / "relocated_backup" / "logs"
        reloc.mkdir(parents=True)
        shutil.copy2(fake_home / ".agent-wrapped" / "logs" / "h1.jsonl", reloc / "h1.jsonl")
        reloc_out = work_cwd / "reloc_out"
        _run([exe, "wrap", "--path", str(tmp / "relocated_backup"), "--yes", "--no-open", "--no-cards", "--out", str(reloc_out)], cwd=work_cwd, env=empty_env)
        reloc_data = json.loads((reloc_out / "agent_wrapped_report.json").read_text(encoding="utf-8"))
        assert reloc_data["summary"]["total_tokens"] == 250, reloc_data["summary"]

    print(f"PACKAGED SMOKE TEST PASSED: 8/8 agents, 10/10 sessions, {expected_tokens:,} exact tokens, CJK fake-HOME + empty-HOME + relocated --path OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
