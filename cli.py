"""Headless cross-platform CLI for Agent Wrapped (no tkinter / GUI required).

Usage:
    python cli.py wrap [--out DIR] [--yes] [--no-open]
    python cli.py doctor
    python cli.py discover
    python cli.py scan [--yes] [--force] [--db PATH]
    python cli.py stats [--start YYYY-MM-DD] [--end YYYY-MM-DD]
    python cli.py export --out DIR [--format all|json|csv|markdown|cards]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit(
        f"Agent Wrapped 需要 Python 3.11+（当前为 {sys.version.split()[0]}）。"
        "请升级 Python 或使用 `uv run agent-wrapped doctor`。"
    )


def _ensure_utf8_stdio() -> None:
    """Prevent UnicodeEncodeError when printing Chinese output on non-UTF-8 Windows consoles (e.g. cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_utf8_stdio()

from adapters.registry import pending_adapters, supported_adapters
from analysis.statistics import build_analytics
from discovery.probe import probe_target
from discovery.scanner import DiscoveryScanner, ScanPipeline
from reports.exporter import export_csv, export_json, export_markdown, export_share_card_series
from reports.share_card_new import font_diagnostics
from storage.database import Database
from storage.paths import default_db_path, resource_root


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def cmd_doctor(args: argparse.Namespace) -> int:
    db_path = default_db_path(args.db)
    fonts = font_diagnostics()
    checks = {
        "python": sys.version.split()[0],
        "python_ok": sys.version_info >= (3, 11),
        "platform": sys.platform,
        "pillow_installed": _has_module("PIL"),
        "zstandard_installed": _has_module("zstandard"),
        "tkinter_installed": _has_module("tkinter"),
        "resource_root": str(resource_root()),
        "assets_dir_exists": fonts["assets_dir_exists"],
        "cjk_font": fonts["cjk_font"],
        "latin_font": fonts["latin_font"],
        "mono_font": fonts["mono_font"],
        "db_path": str(db_path),
        "db_dir_writable": os.access(db_path.parent, os.W_OK),
        "supported_adapters": [a.agent_name for a in supported_adapters()],
        "pending_adapters": [a.agent_name for a in pending_adapters()],
    }

    if args.json:
        print(json.dumps(checks, ensure_ascii=False, indent=2))
        return 0 if (checks["python_ok"] and checks["pillow_installed"] and checks["db_dir_writable"]) else 1

    print("=== Agent Wrapped 环境自检 (doctor) ===")
    print(f"  Python 版本:    {checks['python']} ({'OK' if checks['python_ok'] else '需要 >= 3.11'})")
    print(f"  运行平台:       {checks['platform']}")
    print(f"  Pillow (图像):  {'OK' if checks['pillow_installed'] else '缺失 -> pip install Pillow'}")
    print(f"  zstandard:      {'OK' if checks['zstandard_installed'] else '缺失 -> pip install zstandard (Codex .zst 需要)'}")
    print(f"  tkinter (GUI):  {'OK' if checks['tkinter_installed'] else '未安装（可使用 cli.py 无界面运行）'}")
    print(f"  视觉素材目录:   {'OK' if checks['assets_dir_exists'] else '缺失'} ({checks['resource_root']})")
    print(f"  中文字体:       {checks['cjk_font'] or '未检测到系统 CJK 字体（Linux 可安装 fonts-noto-cjk）'}")
    print(f"  索引数据库:     {checks['db_path']} ({'可写' if checks['db_dir_writable'] else '不可写!'})")
    print(f"  已支持适配器:   {', '.join(checks['supported_adapters'])}")
    return 0 if (checks["python_ok"] and checks["pillow_installed"] and checks["db_dir_writable"]) else 1


def cmd_discover(args: argparse.Namespace) -> int:
    scanner = DiscoveryScanner(custom_paths=args.path or None, excluded=args.exclude or None)
    sources = scanner.discover()
    if args.json:
        print(json.dumps([s.to_dict() for s in sources], ensure_ascii=False, indent=2))
        return 0
    if not sources:
        print("未在默认位置发现本地 Agent 数据目录。可使用 `--path <目录>` 指定自定义目录。")
        return 0
    print(f"共发现 {len(sources)} 个本地目录：")
    for s in sources:
        status = "已纳入" if not s.skipped else "待适配/跳过"
        print(f"  [{status}] {s.agent_name:16s} | {s.file_count:5d} 文件 | {s.directory}")
    return 0


def _open_folder(path: Path) -> bool:
    """Open output folder in the OS file manager (best-effort, never raises)."""
    try:
        resolved = path.resolve()
        if sys.platform.startswith("win"):
            os.startfile(str(resolved))  # type: ignore[attr-defined]
            return True
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(resolved)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        subprocess.Popen(["xdg-open", str(resolved)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def _make_progress_printer(interval: float = 0.25):
    last_t = 0.0
    is_tty = sys.stdout.isatty()

    def _cb(msg: str) -> None:
        nonlocal last_t
        now = time.monotonic()
        if now - last_t < interval:
            return
        last_t = now
        clipped = msg[:76]
        if is_tty:
            sys.stdout.write(f"\r  正在扫描: {clipped:<76}")
            sys.stdout.flush()
        else:
            print(f"  正在扫描: {clipped}", flush=True)

    return _cb


def cmd_wrap(args: argparse.Namespace) -> int:
    """One-step out-of-the-box workflow: discover -> confirm -> scan -> stats -> export cards."""
    print("=== Agent Wrapped · 一键生成本地多 Agent 年度报告与卡片 ===")
    print("隐私保障：所有原始日志严格只读，网络默认关闭，零数据上传。\n")

    t0 = time.monotonic()
    scanner = DiscoveryScanner(custom_paths=args.path or None, excluded=args.exclude or None)
    sources = scanner.discover()
    active = [s for s in sources if not s.skipped]
    pending = [s for s in sources if s.skipped]

    if not active:
        print("未在默认位置发现已支持的本地 Agent 数据目录。")
        if pending:
            print("发现以下待适配平台目录（安全跳过）：")
            for s in pending:
                print(f"  - [{s.agent_name}] {s.directory} ({s.file_count} 文件)")
        print("提示：可使用 `agent-wrapped wrap --path <你的日志目录>` 指定自定义目录。")
        return 0

    total_candidates = sum(s.file_count for s in active)
    print(f"已发现 {len(active)} 个已支持目录（共 {total_candidates:,} 个候选文件）：")
    for s in active:
        print(f"  • [{s.agent_name:14s}] {s.file_count:5d} 文件 | {s.directory}")
    if pending:
        print(f"另跳过 {len(pending)} 个待适配目录（不会误解析）：" + "、".join(sorted({s.agent_name for s in pending})))

    if not args.yes and sys.stdin.isatty():
        reply = input("\n按回车开始只读扫描并生成报告卡片 [Y/n] ").strip().lower()
        if reply in {"n", "no"}:
            print("已取消。")
            return 0

    db_path = default_db_path(args.db)
    db = Database(db_path)
    try:
        pipe = ScanPipeline(db, excluded=args.exclude or None)
        cb = _make_progress_printer()
        summary = pipe.scan_sources(active, force=args.force, progress=cb)
        if sys.stdout.isatty():
            sys.stdout.write("\r" + " " * 92 + "\r")
            sys.stdout.flush()
        print(
            f"\n扫描完成（{time.monotonic() - t0:.1f}s）：解析 {summary.parsed_files + summary.partial_files} | "
            f"增量跳过 {summary.skipped_unchanged} | 待适配 {summary.unparsed_files} | 错误 {summary.error_files}"
        )

        sessions = db.list_sessions(include_inactive=False, start_date=args.start, end_date=args.end)
        stats = build_analytics(
            sessions=sessions,
            last_scanned_at=db.last_scanned_at(),
            scan_states=db.list_scan_states(include_inactive=True),
            start_date=args.start,
            end_date=args.end,
        )
        print("\n=== 统计总览 ===")
        print(
            f"  会话 {stats['session_count']:,} 次  |  消息 {stats['message_count']:,} 条  |  "
            f"工具 {stats['tool_call_count']:,} 次  |  活跃 {stats['active_days']:,} 天  |  "
            f"Token 总量 {stats['total_tokens']:,}"
        )
        for row in stats.get("agent_comparison", []):
            print(
                f"    - {row['agent']:16s} | 会话 {row['session_count']:5,} | "
                f"工具 {row['tool_call_count']:7,} | Token {row['total_tokens']:,}"
            )

        out_dir = Path(args.out).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        export_json(db, out_dir / "agent_wrapped_report.json")
        export_csv(db, out_dir / "agent_wrapped_sessions.csv")
        export_markdown(db, out_dir / "agent_wrapped_report.md")

        cards_dir = out_dir / "cards"
        if not args.no_cards:
            print("\n正在生成 4 套风格 × 4 页中文分享卡片…", flush=True)
            cards = export_share_card_series(db, cards_dir, start_date=args.start, end_date=args.end)
            card_cnt = sum(len(v) for v in cards.values())
            print(f"已完成！共导出 {card_cnt} 张卡片 + 全览图 + JSON/CSV/Markdown -> {out_dir.resolve()}")
        else:
            print(f"\n已完成！已导出 JSON/CSV/Markdown -> {out_dir.resolve()}")

        if not args.no_open and sys.stdout.isatty():
            _open_folder(cards_dir if (not args.no_cards and cards_dir.exists()) else out_dir)
    finally:
        db.close()
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    scanner = DiscoveryScanner(custom_paths=args.path or None, excluded=args.exclude or None)
    sources = scanner.discover()
    active = [s for s in sources if not s.skipped]
    if not active:
        print("没有可扫描的已支持目录。")
        return 0

    print("本次将只读扫描以下目录：")
    for s in active:
        print(f"  - [{s.agent_name}] {s.directory} ({s.file_count} 文件)")

    if not args.yes and sys.stdin.isatty():
        reply = input("确认开始只读扫描？[y/N] ").strip().lower()
        if reply not in {"y", "yes"}:
            print("已取消扫描。")
            return 0

    db = Database(default_db_path(args.db))
    try:
        pipeline = ScanPipeline(db, excluded=args.exclude or None)
        summary = pipeline.scan_sources(active, force=args.force)
        print(
            f"扫描完成: 解析={summary.parsed_files}, 部分={summary.partial_files}, "
            f"跳过未变={summary.skipped_unchanged}, 待适配={summary.unparsed_files}, "
            f"错误={summary.error_files}, 入库会话={summary.sessions_saved}"
        )
    finally:
        db.close()
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    db = Database(default_db_path(args.db))
    try:
        sessions = db.list_sessions(include_inactive=False, start_date=args.start, end_date=args.end)
        stats = build_analytics(
            sessions=sessions,
            last_scanned_at=db.last_scanned_at(),
            scan_states=db.list_scan_states(include_inactive=True),
            start_date=args.start,
            end_date=args.end,
        )
    finally:
        db.close()

    if args.json:
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return 0

    print("=== Agent Wrapped 统计总览 ===")
    print(f"  总会话数:   {stats['session_count']:,}")
    print(f"  总消息数:   {stats['message_count']:,}")
    print(f"  工具调用:   {stats['tool_call_count']:,}")
    print(f"  活跃天数:   {stats['active_days']:,} 天")
    print(f"  Token 总量: {stats['total_tokens']:,}")
    print(f"  覆盖平台:   {stats['agent_count']}")
    for row in stats.get("agent_comparison", []):
        print(
            f"    - {row['agent']:16s} | 会话 {row['session_count']:5,} | "
            f"消息 {row['message_count']:7,} | 工具 {row['tool_call_count']:7,} | Token {row['total_tokens']:,}"
        )
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    db = Database(default_db_path(args.db))
    try:
        fmt = args.format
        if fmt in {"all", "json"}:
            p = export_json(db, out_dir / "agent_wrapped_report.json")
            print(f"已导出 JSON: {p}")
        if fmt in {"all", "csv"}:
            p = export_csv(db, out_dir / "agent_wrapped_sessions.csv")
            print(f"已导出 CSV:  {p}")
        if fmt in {"all", "markdown"}:
            p = export_markdown(db, out_dir / "agent_wrapped_report.md")
            print(f"已导出 MD:   {p}")
        if fmt in {"all", "cards"}:
            cards = export_share_card_series(db, out_dir / "cards")
            total = sum(len(v) for v in cards.values())
            print(f"已导出 {total} 张 9:16 中文卡片 -> {out_dir / 'cards'}")
    finally:
        db.close()
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    reports = []
    if args.from_db:
        db = Database(default_db_path(args.db))
        try:
            unparsed = [s for s in db.list_scan_states(include_inactive=False) if s.get("status") in {"unparsed", "error"}]
        finally:
            db.close()
        for st in unparsed[: args.limit]:
            reports.extend(probe_target(Path(st["source_file"]), limit=1))
    else:
        if not args.target:
            print("请提供文件/目录路径，或传入 `--from-db` 嗅探当前索引中的待适配文件。")
            return 1
        reports = probe_target(Path(args.target).expanduser(), limit=args.limit)

    if args.json:
        print(json.dumps([r.to_dict() for r in reports], ensure_ascii=False, indent=2))
        return 0
    if not reports:
        print("未找到可嗅探的安全候选文件。")
        return 0

    print(f"=== 脱敏格式嗅探报告（共 {len(reports)} 个文件，绝不输出任何正文） ===")
    for r in reports:
        match_str = f"{r.matched_adapter} ({r.matched_agent}, {r.confidence:.2f})" if r.matched_adapter else "未匹配 (unparsed)"
        print(f"\n• {r.file_name} [{r.file_kind}, {r.file_size:,} B] -> {match_str}")
        if r.top_level_keys:
            print(f"    顶层字段: {', '.join(r.top_level_keys[:15])}")
        if r.record_types:
            print(f"    记录类型: {', '.join(r.record_types[:12])}")
        if r.usage_keys:
            print(f"    用量键名: {', '.join(r.usage_keys[:12])}")
        if r.sqlite_tables:
            tbl_preview = ", ".join(f"{t}({len(cols)}列)" for t, cols in list(r.sqlite_tables.items())[:8])
            print(f"    SQLite表: {tbl_preview}")
        print(f"    建议:     {r.recommendation}")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    from evals.run_migration_eval import format_markdown, run_all_evals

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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-wrapped",
        description="Agent Wrapped · 本地只读多 Agent 使用记录分析工具（无 GUI 依赖 CLI）",
    )
    parser.add_argument("--db", default=None, help="指定 SQLite 数据库路径")
    sub = parser.add_subparsers(dest="command", required=False)

    p_wrap = sub.add_parser("wrap", help="一键开箱即用：自动发现 → 增量扫描 → 汇总统计 → 导出报告与 16 张（4 套×4 页）9:16 中文卡片")
    p_wrap.add_argument("--out", default="agent-wrapped-output", help="输出目录（默认 ./agent-wrapped-output）")
    p_wrap.add_argument("--path", action="append", help="额外自定义目录（可多次传入）")
    p_wrap.add_argument("--exclude", action="append", help="排除目录（可多次传入）")
    p_wrap.add_argument("--start", default=None, help="开始日期 YYYY-MM-DD")
    p_wrap.add_argument("--end", default=None, help="结束日期 YYYY-MM-DD")
    p_wrap.add_argument("--force", action="store_true", help="忽略增量缓存，强制重扫")
    p_wrap.add_argument("-y", "--yes", action="store_true", help="跳过确认直接开始")
    p_wrap.add_argument("--no-cards", action="store_true", help="仅导出 JSON/CSV/Markdown，不渲染图片卡片")
    p_wrap.add_argument("--no-open", action="store_true", help="完成后不自动打开输出文件夹")
    p_wrap.set_defaults(func=cmd_wrap)

    p_doc = sub.add_parser("doctor", help="检查 Python、依赖、字体与写入权限")
    p_doc.add_argument("--json", action="store_true", help="以 JSON 输出自检结果")
    p_doc.set_defaults(func=cmd_doctor)

    p_dis = sub.add_parser("discover", help="发现本地 Agent 日志目录（只读，不扫描内容）")
    p_dis.add_argument("--path", action="append", help="额外自定义目录（可多次传入）")
    p_dis.add_argument("--exclude", action="append", help="排除目录（可多次传入）")
    p_dis.add_argument("--json", action="store_true", help="以 JSON 输出")
    p_dis.set_defaults(func=cmd_discover)

    p_scan = sub.add_parser("scan", help="执行本地只读增量扫描并写入 SQLite")
    p_scan.add_argument("--path", action="append", help="额外自定义目录")
    p_scan.add_argument("--exclude", action="append", help="排除目录")
    p_scan.add_argument("--force", action="store_true", help="忽略增量缓存，强制重扫")
    p_scan.add_argument("-y", "--yes", action="store_true", help="跳过交互确认直接开始扫描")
    p_scan.set_defaults(func=cmd_scan)

    p_st = sub.add_parser("stats", help="查看本地索引的汇总统计")
    p_st.add_argument("--start", default=None, help="开始日期 YYYY-MM-DD")
    p_st.add_argument("--end", default=None, help="结束日期 YYYY-MM-DD")
    p_st.add_argument("--json", action="store_true", help="以 JSON 输出")
    p_st.set_defaults(func=cmd_stats)

    p_ex = sub.add_parser("export", help="导出 JSON / CSV / Markdown 或 9:16 中文卡片")
    p_ex.add_argument("--out", default="exports", help="输出目录（默认 ./exports）")
    p_ex.add_argument("--format", choices=["all", "json", "csv", "markdown", "cards"], default="all")
    p_ex.set_defaults(func=cmd_export)

    p_pr = sub.add_parser("probe", help="脱敏嗅探未知/自建 Harness 文件结构（绝不输出正文）")
    p_pr.add_argument("target", nargs="?", default=None, help="要嗅探的文件或目录路径")
    p_pr.add_argument("--from-db", action="store_true", help="直接嗅探本地索引中所有 unparsed/error 文件")
    p_pr.add_argument("--limit", type=int, default=15, help="最多嗅探文件数（默认 15）")
    p_pr.add_argument("--json", action="store_true", help="以 JSON 输出")
    p_pr.set_defaults(func=cmd_probe)

    p_ev = sub.add_parser("eval", help="运行四维迁移与识别准确率评测套件")
    p_ev.add_argument("--out", default=None, help="可选：保存 eval_report.json 与 eval_report.md 的目录")
    p_ev.add_argument("--full-cards", action="store_true", help="对 6 组极端数据全量渲染 4 套×4 页（共 96 页）")
    p_ev.add_argument("--json", action="store_true", help="以 JSON 输出")
    p_ev.set_defaults(func=cmd_eval)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        # Running `agent-wrapped` with no subcommand defaults to one-step `wrap`!
        args = parser.parse_args(["wrap"])
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
