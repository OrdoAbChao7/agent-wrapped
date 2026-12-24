"""4-Dimensional Migration & Portability Evaluation Suite for Agent Wrapped.

Verifies objectively that recognition, token accounting, cross-platform discovery,
and extreme-data card rendering transfer reliably to unseen machines and custom Harnesses:

  Dim 1 — Recognition Confusion Matrix (Precision, Recall, 0% False Positive Rate)
  Dim 2 — Token Accounting, Subagent/Fork Non-Overwrite, Idempotency & Concurrency
  Dim 3 — Cross-Platform Path / Env Var / Read-Only SQLite / Privacy Boundary Check
  Dim 4 — Extreme-Data Card Rendering Stress Test (6 boundary profiles, 1080x1350)

Usage:
    python evals/run_migration_eval.py [--out DIR] [--full-cards] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import stat
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.opencode import OpenCodeAdapter
from adapters.pi_agent import PiAgentAdapter
from adapters.registry import default_adapters, detect_adapter
from adapters.standard_jsonl import StandardHarnessAdapter
from analysis.statistics import build_analytics
from discovery.file_filter import is_safe_scan_target, is_sensitive, is_too_broad_root
from discovery.probe import probe_file
from discovery.scanner import DiscoveredSource, ScanPipeline
from reports.share_card_series import THEMES, render_card_series
from storage.database import Database
from storage.paths import default_db_path, resource_root

FIXTURES = ROOT / "tests" / "fixtures"


def _make_cursor_db(path: Path) -> Path:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value BLOB)")
    con.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        (
            "composerData:eval-c1",
            json.dumps(
                {
                    "composerId": "eval-c1",
                    "name": "Eval Cursor",
                    "createdAt": 1773200000000,
                    "lastUpdatedAt": 1773200060000,
                    "fullConversationHeadersOnly": [{"bubbleId": "b1", "type": 1}, {"bubbleId": "b2", "type": 2}],
                }
            ),
        ),
    )
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        ("bubbleId:eval-c1:b1", json.dumps({"bubbleId": "b1", "type": 1, "text": "Hello", "tokenCount": {"inputTokens": 100, "outputTokens": 0}})),
    )
    con.execute(
        "INSERT INTO cursorDiskKV VALUES (?, ?)",
        ("bubbleId:eval-c1:b2", json.dumps({"bubbleId": "b2", "type": 2, "text": "World", "tokenCount": {"inputTokens": 0, "outputTokens": 50}})),
    )
    con.commit()
    con.close()
    return path


def _make_opencode_db(path: Path) -> Path:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE session (id TEXT PRIMARY KEY, title TEXT, directory TEXT, time_created INTEGER, time_updated INTEGER)")
    con.execute("CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, session_id TEXT, time_created INTEGER, data TEXT)")
    con.execute("INSERT INTO session VALUES ('oc-e1', 'Eval OpenCode', '/work/demo', 1773200000000, 1773200060000)")
    con.execute("INSERT INTO message VALUES ('m1', 'oc-e1', 1773200001000, ?)", (json.dumps({"role": "user"}),))
    con.execute(
        "INSERT INTO message VALUES ('m2', 'oc-e1', 1773200005000, ?)",
        (
            json.dumps(
                {
                    "role": "assistant",
                    "modelID": "glm-5.3-flash",
                    "tokens": {"total": 5000, "input": 300, "output": 100, "reasoning": 0, "cache": {"read": 4600, "write": 0}},
                }
            ),
        ),
    )
    con.execute("INSERT INTO part VALUES ('p1', 'm1', 'oc-e1', 1773200001000, ?)", (json.dumps({"type": "text", "text": "Run eval"}),))
    con.execute("INSERT INTO part VALUES ('p2', 'm2', 'oc-e1', 1773200005000, ?)", (json.dumps({"type": "text", "text": "Eval passed"}),))
    con.commit()
    con.close()
    return path


def _make_copilot_cli_db(path: Path) -> Path:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, cwd TEXT, repository TEXT, host_type TEXT, branch TEXT, summary TEXT, created_at TEXT, updated_at TEXT)")
    con.execute("CREATE TABLE turns (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, user_message TEXT, assistant_response TEXT, timestamp TEXT)")
    con.execute(
        "CREATE TABLE assistant_usage_events (id INTEGER PRIMARY KEY, session_id TEXT, turn_index INTEGER, model TEXT, copilot_usage_model TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, reasoning_tokens INTEGER, event_id TEXT)"
    )
    con.execute("INSERT INTO sessions VALUES ('cp-1', '/work/app', 'org/app', 'local', 'main', 'Eval Copilot CLI', '2026-08-01T08:00:00Z', '2026-08-01T08:05:00Z')")
    con.execute("INSERT INTO turns VALUES (1, 'cp-1', 0, 'Hi', 'Hello', '2026-08-01T08:01:00Z')")
    con.execute("INSERT INTO assistant_usage_events VALUES (1, 'cp-1', 0, 'gpt-5.6', 'gpt-5.6', 4000, 200, 3500, 500, 20, 'e1')")
    con.commit()
    con.close()
    return path


def _build_corpus(work: Path) -> tuple[list[tuple[str, Path, str]], list[tuple[str, Path]]]:
    """Return (positives: [(label, path, expected_adapter)], hard_negatives: [(label, path)])."""
    pos: list[tuple[str, Path, str]] = []
    neg: list[tuple[str, Path]] = []

    # 1. Claude Code (normal + subagent + corrupted)
    p_claude = work / "claude" / "11111111-2222-3333-4444-555555555555.jsonl"
    p_claude.parent.mkdir(parents=True)
    p_claude.write_text((FIXTURES / "claude_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    pos.append(("Claude Code JSONL", p_claude, "claude_code"))

    # 2. Codex CLI (normal + zst compressed)
    p_codex = work / "codex" / "rollout-eval.jsonl"
    p_codex.parent.mkdir(parents=True)
    codex_txt = (FIXTURES / "codex_rollout.jsonl").read_text(encoding="utf-8")
    p_codex.write_text(codex_txt, encoding="utf-8")
    pos.append(("Codex CLI JSONL", p_codex, "codex_cli"))

    try:
        import zstandard as zstd

        p_codex_zst = work / "codex" / "rollout-eval.jsonl.zst"
        p_codex_zst.write_bytes(zstd.ZstdCompressor().compress(codex_txt.encode("utf-8")))
        pos.append(("Codex CLI ZST", p_codex_zst, "codex_cli"))
    except ImportError:
        pass

    # 3. Cursor SQLite
    pos.append(("Cursor SQLite", _make_cursor_db(work / "state.vscdb"), "cursor"))

    # 4. GitHub Copilot (VS Code JSON, JSONL, & CLI SQLite)
    p_cp_json = work / "copilot_sess.json"
    p_cp_json.write_text((FIXTURES / "copilot_session.json").read_text(encoding="utf-8"), encoding="utf-8")
    pos.append(("Copilot VS Code JSON", p_cp_json, "github_copilot"))

    p_cp_jsonl = work / "copilot_sess.jsonl"
    p_cp_jsonl.write_text((FIXTURES / "copilot_session.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    pos.append(("Copilot VS Code JSONL", p_cp_jsonl, "github_copilot"))

    pos.append(("Copilot CLI SQLite", _make_copilot_cli_db(work / "session-store.db"), "github_copilot"))

    # 5. OpenCode SQLite
    pos.append(("OpenCode SQLite", _make_opencode_db(work / "opencode.db"), "opencode"))

    # 6. Antigravity transcript.jsonl
    p_ag = work / "ag-conv-1" / ".system_generated" / "logs" / "transcript.jsonl"
    p_ag.parent.mkdir(parents=True)
    ag_txt = (
        '{"step_index":0,"type":"USER_INPUT","created_at":"2026-08-01T10:00:00Z","content":"Run test"}\n'
        '{"step_index":1,"type":"PLANNER_RESPONSE","status":"DONE","created_at":"2026-08-01T10:00:05Z","model":"gemini-4-neon","content":"Done","input_tokens":1000,"cache_read_tokens":9000,"output_tokens":100}\n'
    )
    p_ag.write_text(ag_txt, encoding="utf-8")
    pos.append(("Antigravity transcript", p_ag, "antigravity"))

    # 7. Pi Agent JSONL
    p_pi = work / "pi_sess.jsonl"
    p_pi.write_text(
        '{"type":"session","version":1,"id":"pi-eval-1","timestamp":"2026-08-02T10:00:00Z","cwd":"/repo"}\n'
        '{"type":"model_change","id":"mc1","parentId":"pi-eval-1","timestamp":"2026-08-02T10:00:00Z","modelId":"deepseek-v4"}\n'
        '{"type":"message","id":"m1","parentId":"mc1","timestamp":"2026-08-02T10:00:01Z","message":{"role":"user","content":[{"type":"text","text":"Hi"}]}}\n'
        '{"type":"message","id":"m2","parentId":"m1","timestamp":"2026-08-02T10:00:03Z","message":{"role":"assistant","model":"deepseek-v4","content":[{"type":"text","text":"Ok"}],"usage":{"input":500,"output":50,"cacheRead":2000,"cacheWrite":0,"totalTokens":2550}}}\n',
        encoding="utf-8",
    )
    pos.append(("Pi Agent JSONL", p_pi, "pi_agent"))

    # 8. Custom Harness standard v1 JSONL
    p_std = work / "my_harness.jsonl"
    p_std.write_text(
        '{"schema":"agent-wrapped/v1","type":"session","agent":"MyCustomHarness","session_id":"h-1","title":"Custom Run","model":"custom-r1","timestamp":"2026-08-03T11:00:00Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"h-1","role":"user","content":"Analyze repo","timestamp":"2026-08-03T11:00:01Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"turn","session_id":"h-1","role":"assistant","content":"Done","usage":{"input_tokens":800,"cached_input_tokens":1200,"output_tokens":100,"total_tokens":2100},"tool_calls":[{"tool_name":"grep","success":true}],"timestamp":"2026-08-03T11:00:04Z"}\n',
        encoding="utf-8",
    )
    pos.append(("Custom Harness v1", p_std, "standard_v1"))

    # 9. ChatGPT JSON + ZIP
    p_cgpt = work / "conversations.json"
    p_cgpt.write_text((FIXTURES / "chatgpt_conversations.json").read_text(encoding="utf-8"), encoding="utf-8")
    pos.append(("ChatGPT JSON", p_cgpt, "chatgpt_export"))

    p_cgpt_zip = work / "chatgpt.zip"
    with zipfile.ZipFile(p_cgpt_zip, "w") as zf:
        zf.write(p_cgpt, arcname="conversations.json")
    pos.append(("ChatGPT ZIP", p_cgpt_zip, "chatgpt_export"))

    # --- HARD NEGATIVES (must NEVER be matched by any supported adapter!) ---
    hn1 = work / "claude" / "settings.json"
    hn1.write_text('{"theme":"dark","fontSize":14}', encoding="utf-8")
    neg.append(("Config JSON inside claude/", hn1))

    hn2 = work / "codex" / "random.jsonl"
    hn2.write_text('{"level":"info","msg":"server started"}\n{"level":"warn","msg":"retry"}\n', encoding="utf-8")
    neg.append(("Generic app log JSONL inside codex/", hn2))

    hn3 = work / "ag-conv-1" / ".system_generated" / "logs" / "transcript_full.jsonl"
    hn3.write_text(ag_txt, encoding="utf-8")
    neg.append(("Antigravity transcript_full.jsonl duplicate trap", hn3))

    hn4 = work / "unrelated.db"
    c = sqlite3.connect(hn4)
    c.execute("CREATE TABLE notes (id INT, body TEXT)")
    c.execute("INSERT INTO notes VALUES (1, 'not an agent')")
    c.commit()
    c.close()
    neg.append(("Unrelated SQLite DB", hn4))

    hn5 = work / "encrypted.db"
    hn5.write_bytes(b"\x99\x01\xde\xad\xbe\xef" * 100)
    neg.append(("Encrypted non-SQLite .db (Trae-like)", hn5))

    hn6 = work / "unknown_harness.jsonl"
    hn6.write_text('{"step":1,"actor":"my_custom_unregistered","prompt":"hi","resp":"yo"}\n', encoding="utf-8")
    neg.append(("Unregistered custom harness JSONL", hn6))

    hn7 = work / "empty.jsonl"
    hn7.write_text("", encoding="utf-8")
    neg.append(("Empty JSONL", hn7))

    return pos, neg


def eval_dim1_recognition(work: Path) -> dict[str, Any]:
    pos, neg = _build_corpus(work)
    adapters = default_adapters()
    tp = fp = fn = tn = 0
    details: list[dict[str, Any]] = []

    for label, path, expected in pos:
        adp, det = detect_adapter(path, adapters)
        got = adp.adapter_name if (adp and adp.supported) else None
        ok = got == expected
        if ok:
            tp += 1
        else:
            fn += 1
        details.append({"kind": "positive", "label": label, "expected": expected, "got": got, "ok": ok, "confidence": round(det.confidence, 2)})

    for label, path in neg:
        adp, det = detect_adapter(path, adapters)
        got = adp.adapter_name if (adp and adp.supported) else None
        ok = got is None
        if ok:
            tn += 1
        else:
            fp += 1
        details.append({"kind": "hard_negative", "label": label, "expected": None, "got": got, "ok": ok, "confidence": round(det.confidence, 2)})

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    passed = (precision == 1.0) and (recall == 1.0) and (fpr == 0.0)
    return {
        "passed": passed,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "fpr": round(fpr, 4),
        "details": details,
    }


def eval_dim2_accounting_and_idempotency(work: Path) -> dict[str, Any]:
    sub = work / "dim2"
    sub.mkdir(parents=True, exist_ok=True)
    # Heterogeneous exact-token corpus:
    # 1. Antigravity (exclusive input): 1000 + 9000 + 100 = 10100
    f_ag = sub / "conv1" / ".system_generated" / "logs" / "transcript.jsonl"
    f_ag.parent.mkdir(parents=True)
    f_ag.write_text(
        '{"step_index":0,"type":"USER_INPUT","created_at":"2026-08-01T10:00:00Z","content":"go"}\n'
        '{"step_index":1,"type":"PLANNER_RESPONSE","status":"DONE","created_at":"2026-08-01T10:00:05Z","model":"g4","content":"ok","input_tokens":1000,"cache_read_tokens":9000,"output_tokens":100}\n',
        encoding="utf-8",
    )
    # 2. Codex parent + forked subagent (2 session_meta lines!) + continuation segment: 1100 + 2200 + 550 = 3850
    f_c1 = sub / "rollout-a.jsonl"
    f_c2 = sub / "rollout-b.jsonl"
    f_c3 = sub / "rollout-a_11111111-2222-3333-4444-555555555555.jsonl"
    f_c1.write_text(
        '{"type":"session_meta","timestamp":"2026-08-02T10:00:00Z","payload":{"id":"t-a","session_id":"t-a"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-08-02T10:00:01Z","payload":{"response_id":"r1","usage":{"input_tokens":1000,"cached_input_tokens":500,"output_tokens":100,"total_tokens":1100}}}\n',
        encoding="utf-8",
    )
    f_c2.write_text(
        '{"type":"session_meta","timestamp":"2026-08-02T10:01:00Z","payload":{"id":"t-b","session_id":"t-a","forked_from_id":"t-a"}}\n'
        '{"type":"session_meta","timestamp":"2026-08-02T10:00:00Z","payload":{"id":"t-a","session_id":"t-a"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-08-02T10:01:02Z","payload":{"response_id":"r2","usage":{"input_tokens":2000,"cached_input_tokens":800,"output_tokens":200,"total_tokens":2200}}}\n',
        encoding="utf-8",
    )
    f_c3.write_text(
        '{"type":"session_meta","timestamp":"2026-08-02T10:05:00Z","payload":{"id":"t-a","session_id":"t-a"}}\n'
        '{"type":"token_usage_record","timestamp":"2026-08-02T10:05:01Z","payload":{"response_id":"r3","usage":{"input_tokens":500,"cached_input_tokens":200,"output_tokens":50,"total_tokens":550}}}\n',
        encoding="utf-8",
    )
    # 3. Custom Harness v1: 2100
    f_v1 = sub / "custom.jsonl"
    f_v1.write_text(
        '{"schema":"agent-wrapped/v1","type":"session","agent":"EvalHarness","session_id":"eh-1","timestamp":"2026-08-03T10:00:00Z"}\n'
        '{"schema":"agent-wrapped/v1","type":"usage","session_id":"eh-1","message_id":"u1","input_tokens":800,"cached_input_tokens":1200,"output_tokens":100,"total_tokens":2100}\n',
        encoding="utf-8",
    )

    expected_total = 10100 + 1100 + 2200 + 550 + 2100
    expected_sessions = 5
    all_files = [str(f_ag), str(f_c1), str(f_c2), str(f_c3), str(f_v1)]
    src = DiscoveredSource("Mixed", str(sub), len(all_files), files=all_files)

    db = Database(sub / "eval.db")
    try:
        pipe = ScanPipeline(db)
        s1 = pipe.scan_sources([src])
        stats1 = build_analytics(db.list_sessions())
        # Second incremental scan must skip all unchanged files
        s2 = pipe.scan_sources([src])
        # Concurrent 4-thread forced rescan must produce exact same counts (0 duplicates)
        errs: list[Exception] = []

        def worker():
            try:
                ScanPipeline(db).scan_sources([src], force=True)
            except Exception as exc:
                errs.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        stats_conc = build_analytics(db.list_sessions())

        # Deletion stale test
        f_v1.unlink()
        src_del = DiscoveredSource("Mixed", str(sub), len(all_files) - 1, files=all_files[:-1])
        s_del = pipe.scan_sources([src_del])
        stats_del = build_analytics(db.list_sessions())

        checks = {
            "exact_token_sum": stats1["total_tokens"] == expected_total,
            "exact_session_count": stats1["session_count"] == expected_sessions,
            "incremental_skip_all": s2.skipped_unchanged == len(all_files) and s2.parsed_files == 0,
            "concurrent_zero_dup": (not errs) and stats_conc["total_tokens"] == expected_total and stats_conc["session_count"] == expected_sessions,
            "deletion_stale_cleanup": s_del.deleted_files == 1 and stats_del["session_count"] == expected_sessions - 1 and stats_del["total_tokens"] == expected_total - 2100,
        }
        return {
            "passed": all(checks.values()),
            "expected_tokens": expected_total,
            "observed_tokens": stats1["total_tokens"],
            "expected_sessions": expected_sessions,
            "observed_sessions": stats1["session_count"],
            "checks": checks,
        }
    finally:
        db.close()


def eval_dim3_cross_platform_and_privacy(work: Path) -> dict[str, Any]:
    # 1. Privacy filters + broad-root guard
    priv_ok = all(
        [
            is_sensitive(Path("/home/user/.ssh/id_ed25519")),
            is_sensitive(Path("C:/Users/demo/AppData/Local/Google/Chrome/User Data/Default/Cookies")),
            is_sensitive(Path("/Users/demo/auth_token.json")),
            is_sensitive(Path("/Users/demo/private_key.pem")),
            is_too_broad_root(Path.home()),
        ]
    )

    # 2. Chinese + space path & strict read-only SQLite (OS S_IREAD)
    cn_dir = work / "测试 目录 With Spaces"
    cn_dir.mkdir(parents=True)
    ro_db = _make_opencode_db(cn_dir / "opencode.db")
    os.chmod(ro_db, stat.S_IREAD)
    before_mtime = ro_db.stat().st_mtime
    try:
        res = OpenCodeAdapter().parse(ro_db)
        ro_ok = (res.status == "parsed") and (ro_db.stat().st_mtime == before_mtime) and not Path(f"{ro_db}-wal").exists()
    finally:
        os.chmod(ro_db, stat.S_IWRITE | stat.S_IREAD)

    # 3. Privacy-safe probe NEVER leaks secret message body
    secret_canary = "TOP_SECRET_USER_PROMPT_CANARY_98765"
    unparsed_f = cn_dir / "custom_unknown.jsonl"
    unparsed_f.write_text(f'{{"actor":"bot","text":"{secret_canary}","usage":{{"prompt_tokens":10}}}}\n', encoding="utf-8")
    pr = probe_file(unparsed_f)
    probe_json = json.dumps(pr.to_dict(), ensure_ascii=False)
    probe_privacy_ok = (secret_canary not in probe_json) and ("prompt_tokens" in pr.usage_keys) and (pr.matched_adapter is None)

    # 4. Env var overrides for portable paths
    old_env = {k: os.environ.get(k) for k in ("XDG_DATA_HOME", "PI_CODING_AGENT_DIR", "AGENT_WRAPPED_LOGS_DIR", "AGENT_WRAPPED_DB")}
    try:
        os.environ["XDG_DATA_HOME"] = str(cn_dir)
        os.environ["PI_CODING_AGENT_DIR"] = str(cn_dir)
        os.environ["AGENT_WRAPPED_LOGS_DIR"] = str(cn_dir)
        os.environ["AGENT_WRAPPED_DB"] = str(cn_dir / "portable.db")
        env_ok = all(
            [
                (cn_dir / "opencode") in OpenCodeAdapter().data_dirs(),
                (cn_dir / "sessions") in PiAgentAdapter().data_dirs(),
                cn_dir in StandardHarnessAdapter().data_dirs(),
                default_db_path() == (cn_dir / "portable.db"),
                resource_root().exists(),
            ]
        )
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    checks = {
        "privacy_and_home_guards": priv_ok,
        "readonly_sqlite_cjk_space_path": ro_ok,
        "probe_zero_content_leak": probe_privacy_ok,
        "portable_env_overrides": env_ok,
    }
    return {"passed": all(checks.values()), "checks": checks}


def eval_dim4_extreme_card_stress(full_cards: bool = False) -> dict[str, Any]:
    profiles: list[tuple[str, dict[str, Any]]] = [
        (
            "0_empty_db",
            {
                "year": 2026,
                "session_count": 0,
                "message_count": 0,
                "tool_call_count": 0,
                "active_days": 0,
                "longest_streak": 0,
                "agent_count": 0,
                "total_tokens": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cached_input_tokens": 0,
                "reasoning_tokens": 0,
                "agent_comparison": [],
                "monthly": {},
                "hours": {},
                "top_models": [],
                "top_tools": {},
            },
        ),
        (
            "1_tiny_single_agent",
            {
                "year": 2026,
                "session_count": 1,
                "message_count": 2,
                "tool_call_count": 0,
                "active_days": 1,
                "longest_streak": 1,
                "agent_count": 1,
                "total_tokens": 512,
                "input_tokens": 300,
                "output_tokens": 212,
                "cached_input_tokens": 0,
                "reasoning_tokens": 0,
                "agent_comparison": [{"agent": "Cursor", "session_count": 1, "message_count": 2, "total_tokens": 512, "tool_call_count": 0}],
                "monthly": {"2026-08": 1},
                "hours": {23: 1},
                "top_models": ["claude-4-sonnet"],
                "top_tools": {},
            },
        ),
        (
            "2_massive_8agents_100B_99cache",
            {
                "year": 2026,
                "session_count": 12480,
                "message_count": 985432,
                "tool_call_count": 654321,
                "active_days": 365,
                "longest_streak": 240,
                "busiest_date": "2026-10-18",
                "agent_count": 8,
                "total_tokens": 128_500_000_000,
                "input_tokens": 500_000_000,
                "output_tokens": 700_000_000,
                "cached_input_tokens": 127_100_000_000,
                "reasoning_tokens": 200_000_000,
                "agent_comparison": [
                    {"agent": f"Agent-{i}", "session_count": 3000 - i * 300, "message_count": 150000 - i * 10000, "total_tokens": 25_000_000_000 // (i + 1), "tool_call_count": 90000 - i * 8000}
                    for i in range(8)
                ],
                "monthly": {f"2026-{m:02d}": 500 + m * 80 for m in range(1, 13)},
                "hours": {h: (h * 37) % 180 + 10 for h in range(24)},
                "top_models": ["gpt-6.2-ultra-thinking-preview-2026-12", "claude-opus-4-6-extended", "gemini-4-neon-high", "deepseek-v4.1-flash"],
                "top_tools": {"exec_command": 310000, "read_file": 180000, "apply_patch": 95000, "grep_search": 69321},
            },
        ),
        (
            "3_ultralong_cjk_names",
            {
                "year": 2026,
                "session_count": 42,
                "message_count": 420,
                "tool_call_count": 188,
                "active_days": 14,
                "longest_streak": 9,
                "busiest_date": "2026-09-09",
                "agent_count": 2,
                "total_tokens": 8_888_888,
                "input_tokens": 4_000_000,
                "output_tokens": 888_888,
                "cached_input_tokens": 4_000_000,
                "reasoning_tokens": 0,
                "personality": "超长中文自建多智能体全栈工程架构师与自动化构建大师",
                "headline": "在连续不断的高强度跨仓库多语言工程实践中，与自建超长名称 Harness 框架深度协作完成百次迭代。",
                "agent_comparison": [
                    {"agent": "自建企业级超长名称智能体工作台Harness-Enterprise-Pro", "session_count": 30, "message_count": 300, "total_tokens": 6_000_000, "tool_call_count": 120},
                    {"agent": "VeryLongCustomEnglishAgentHarnessFrameworkV2", "session_count": 12, "message_count": 120, "total_tokens": 2_888_888, "tool_call_count": 68},
                ],
                "monthly": {"2026-09": 42},
                "hours": {2: 42},
                "top_models": ["enterprise-internal-super-long-model-identifier-v99-preview"],
                "top_tools": {"super_long_custom_mcp_tool_name_for_stress_test": 188},
            },
        ),
        (
            "4_estimated_only_no_cache",
            {
                "year": 2026,
                "session_count": 18,
                "message_count": 90,
                "tool_call_count": 12,
                "active_days": 6,
                "longest_streak": 3,
                "agent_count": 1,
                "total_tokens": 45_000,
                "input_tokens": 25_000,
                "output_tokens": 20_000,
                "cached_input_tokens": 0,
                "reasoning_tokens": 0,
                "agent_comparison": [{"agent": "ChatGPT", "session_count": 18, "message_count": 90, "total_tokens": 45_000, "tool_call_count": 12}],
                "monthly": {"2026-03": 10, "2026-04": 8},
                "hours": {14: 18},
                "top_models": ["gpt-4o"],
                "top_tools": {"browser": 12},
            },
        ),
        (
            "5_single_hour_burst",
            {
                "year": 2026,
                "session_count": 120,
                "message_count": 600,
                "tool_call_count": 350,
                "active_days": 1,
                "longest_streak": 1,
                "busiest_date": "2026-12-23",
                "agent_count": 3,
                "total_tokens": 99_000_000,
                "input_tokens": 10_000_000,
                "output_tokens": 4_000_000,
                "cached_input_tokens": 80_000_000,
                "reasoning_tokens": 5_000_000,
                "agent_comparison": [
                    {"agent": "Codex CLI", "session_count": 70, "message_count": 350, "total_tokens": 60_000_000, "tool_call_count": 200},
                    {"agent": "Pi Agent", "session_count": 30, "message_count": 150, "total_tokens": 25_000_000, "tool_call_count": 100},
                    {"agent": "MyHarness", "session_count": 20, "message_count": 100, "total_tokens": 14_000_000, "tool_call_count": 50},
                ],
                "monthly": {"2026-12": 120},
                "hours": {0: 120},
                "top_models": ["gpt-5.6-luna", "deepseek-v4"],
                "top_tools": {"bash": 200, "edit": 150},
            },
        ),
    ]

    rendered = 0
    failures: list[str] = []
    for idx, (name, rep) in enumerate(profiles):
        themes_to_run = THEMES if full_cards else (THEMES[idx % len(THEMES)],)
        for theme in themes_to_run:
            try:
                pages = render_card_series(rep, theme=theme)
                if len(pages) != 4:
                    failures.append(f"{name}/{theme}: expected 4 pages, got {len(pages)}")
                for p_idx, img in enumerate(pages, start=1):
                    # Rendered at 2x supersampling (2160x2700) before downscale
                    if img.size != (2160, 2700):
                        failures.append(f"{name}/{theme}/p{p_idx}: unexpected size {img.size}")
                    rendered += 1
            except Exception as exc:
                failures.append(f"{name}/{theme}: {type(exc).__name__}: {exc}")

    return {
        "passed": len(failures) == 0,
        "profiles_tested": len(profiles),
        "pages_rendered": rendered,
        "failures": failures,
    }


def run_all_evals(*, full_cards: bool = False) -> dict[str, Any]:
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="aw_migration_eval_") as tmp:
        work = Path(tmp)
        dim1 = eval_dim1_recognition(work)
        dim2 = eval_dim2_accounting_and_idempotency(work)
        dim3 = eval_dim3_cross_platform_and_privacy(work)
    dim4 = eval_dim4_extreme_card_stress(full_cards=full_cards)
    elapsed = round(time.time() - t0, 2)
    overall = all(d["passed"] for d in (dim1, dim2, dim3, dim4))
    return {
        "overall_passed": overall,
        "elapsed_seconds": elapsed,
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "dim1_recognition": dim1,
        "dim2_accounting_idempotency": dim2,
        "dim3_cross_platform_privacy": dim3,
        "dim4_extreme_card_stress": dim4,
    }


def format_markdown(report: dict[str, Any]) -> str:
    d1 = report["dim1_recognition"]
    d2 = report["dim2_accounting_idempotency"]
    d3 = report["dim3_cross_platform_privacy"]
    d4 = report["dim4_extreme_card_stress"]
    badge = "PASS" if report["overall_passed"] else "FAIL"
    lines = [
        f"# Agent Wrapped 迁移与识别能力测评报告 ({badge})",
        "",
        f"- 平台：`{report['platform']}` | Python：`{report['python']}` | 耗时：`{report['elapsed_seconds']}s`",
        "",
        "## 四维测评总览",
        "",
        "| 维度 | 结果 | 关键指标 |",
        "| :--- | :---: | :--- |",
        f"| 1. 识别混淆矩阵 | {'PASS' if d1['passed'] else 'FAIL'} | Precision={d1['precision']*100:.1f}%, Recall={d1['recall']*100:.1f}%, FPR={d1['fpr']*100:.1f}% (TP={d1['tp']}, TN={d1['tn']}, FP={d1['fp']}, FN={d1['fn']}) |",
        f"| 2. Token 真值与幂等并发 | {'PASS' if d2['passed'] else 'FAIL'} | {d2['observed_tokens']:,}/{d2['expected_tokens']:,} tokens, {d2['observed_sessions']}/{d2['expected_sessions']} sessions, 全部检查={all(d2['checks'].values())} |",
        f"| 3. 跨平台环境与隐私边界 | {'PASS' if d3['passed'] else 'FAIL'} | 只读 SQLite + 中文路径 + 嗅探零正文泄露 + 环境变量覆盖 |",
        f"| 4. 极端数据卡片压测 | {'PASS' if d4['passed'] else 'FAIL'} | {d4['profiles_tested']} 组边界数据, {d4['pages_rendered']} 页 2× 超采样卡片, 失败={len(d4['failures'])} |",
        "",
        "## 维度 1 明细（正样本与困难负样本）",
        "",
        "| 类别 | 样本 | 预期 | 实际识别 | 置信度 | 结果 |",
        "| :--- | :--- | :--- | :--- | ---: | :---: |",
    ]
    for row in d1["details"]:
        lines.append(
            f"| {row['kind']} | {row['label']} | `{row['expected']}` | `{row['got']}` | {row['confidence']:.2f} | {'PASS' if row['ok'] else 'FAIL'} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = argparse.ArgumentParser(description="Run Agent Wrapped 4D migration & portability evaluation suite")
    parser.add_argument("--out", default=None, help="Optional directory to write eval_report.json and eval_report.md")
    parser.add_argument("--full-cards", action="store_true", help="Render all 4 themes x 4 pages for all 6 extreme profiles (96 pages)")
    parser.add_argument("--json", action="store_true", help="Print JSON summary to stdout")
    args = parser.parse_args(argv)

    report = run_all_evals(full_cards=args.full_cards)
    if args.out:
        out = Path(args.out).expanduser()
        out.mkdir(parents=True, exist_ok=True)
        (out / "eval_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (out / "eval_report.md").write_text(format_markdown(report), encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_markdown(report))
    return 0 if report["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
