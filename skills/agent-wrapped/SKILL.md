---
name: agent-wrapped
description: Use when the user asks to generate an Agent Wrapped report, annual or periodic multi-Agent usage summary, token and tool-call statistics, or 4:5 Chinese shareable Wrapped cards across local coding agents (Claude Code, Codex CLI, Cursor, GitHub Copilot, OpenCode, Antigravity, Pi Agent, ChatGPT exports, or custom agent-wrapped/v1 JSONL logs).
---

# Agent Wrapped

Generate a local-first, privacy-preserving multi-Agent usage report and 4 styles × 4 pages (16 total) of Chinese Wrapped share cards without requiring the user to clone the repository.

## Privacy & Safety Rules

- **Strict read-only & offline**: Never modify source Agent logs or SQLite databases. Never upload raw conversation content to external APIs.
- **Delegate parsing to the CLI**: Do not write ad-hoc scripts to scrape `~/.claude`, `~/.codex`, Cursor `state.vscdb`, or other Agent logs. Always run the `agent-wrapped` CLI, which enforces read-only SQLite access (`mode=ro`) and skips sensitive paths (`.ssh`, browser cookies/cache, password managers, files containing `token`/`secret`/`credential`/`password`/`private_key`).
- **Summarize, never dump transcripts**: After generation, read only the aggregated report (`agent_wrapped_report.md` or summary metrics in `agent_wrapped_report.json`) to present insights.

## Runner Selection

Pick the first available command prefix:

1. **Zero-clone via `uvx` (default & recommended)**:
   ```bash
   uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped
   ```
   If the system default Python is older than 3.11, pin Python with `uvx`:
   ```bash
   uvx --python 3.11 --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped
   ```
2. **Already installed globally**: `agent-wrapped`
3. **Inside a local clone of `agent-wrapped`**: `uv run python cli.py` (or `.venv/bin/python cli.py` / `.venv\Scripts\python.exe cli.py`)
4. **No `uv` and not installed**: Offer to install `uv` (recommended) or install via `pip` (Python 3.11+):
   - macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - Fallback (`pip`): `pip install git+https://github.com/OrdoAbChao7/agent-wrapped`

Use `<RUNNER>` below to denote the selected command prefix.

## Workflow

### 1. Discover Local Agent Directories (Fast Preview)

Run read-only directory discovery first (reads no conversation content):

```bash
<RUNNER> discover
```

- Pass `--path <dir>` if the user specifies a custom log directory or ChatGPT export (`.json` / `.zip`).
- Pass `--exclude <dir>` if the user wants to skip specific directories.
- If no supported directories are found, inform the user and ask whether they have custom logs or a ChatGPT export to pass via `--path`.

### 2. Generate Report & 4:5 Share Cards

Run the one-step `wrap` command:

```bash
<RUNNER> wrap --yes --out ./agent-wrapped-output --no-open
```

Common optional flags (pass only what the user asked for):

| User intent | Flag |
|---|---|
| Custom date range (e.g. 2026 only, last 30 days) | `--start YYYY-MM-DD --end YYYY-MM-DD` |
| Custom output directory | `--out <dir>` |
| Extra log directory / ChatGPT export | `--path <dir_or_file>` (repeatable) |
| Exclude a directory | `--exclude <dir>` (repeatable) |
| Stats & text reports only (skip PNG cards) | `--no-cards` |
| Force full rescan (ignore incremental cache) | `--force` |
| Launch desktop GUI instead of CLI | Replace `agent-wrapped` with `agent-wrapped-gui` |

### 3. Present Results & Personalized Recap

1. Read `<out_dir>/agent_wrapped_report.md` (aggregated metrics only).
2. Present a concise, engaging Wrapped summary in the user's language covering:
   - Total sessions, messages, tool calls, active days, and total tokens
   - Per-Agent breakdown (e.g., Claude Code, Codex CLI, Cursor, Antigravity, Copilot, OpenCode, Pi Agent)
   - Notable habits/highlights (most active period, favorite tools/models, or multi-Agent patterns)
3. Provide the exact output paths:
   - **Share cards (4 styles × 4 pages = 16 PNGs + contact sheet + offline interactive HTML)**: `<out_dir>/cards/`
   - **Structured reports**: `agent_wrapped_report.md`, `agent_wrapped_report.json`, `agent_wrapped_sessions.csv`

## Troubleshooting & Diagnostics

- **Environment / font issues** (especially Chinese font rendering on Linux):
  ```bash
  <RUNNER> doctor --json
  ```
  If `cjk_font` is null on Linux, suggest `sudo apt install fonts-noto-cjk`.
- **Unrecognized or custom Agent logs**:
  Run schema-only redacted probing (never prints message content):
  ```bash
  <RUNNER> probe <file_or_dir>
  # Or inspect unparsed files already recorded in the local SQLite index:
  <RUNNER> probe --from-db
  ```
  If the user runs a custom Agent or harness, they can emit `agent-wrapped/v1` JSONL files into `~/.agent-wrapped/logs/*.jsonl` (or pass `--path`).
- **Windows UTF-8 console issues**: The CLI automatically reconfigures stdout/stderr to UTF-8; no manual codepage switch is needed.
