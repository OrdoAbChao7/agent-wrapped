"""Headless cross-platform CLI for Agent Wrapped (no tkinter / GUI required).

Usage:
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
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit(
        f"Agent Wrapped 需要 Python 3.11+（当前为 {sys.version.split()[0]}）。"
        "请升级 Python 或使用 `uv run agent-wrapped doctor`。"
    )

from adapters.registry import pending_adapters, supported_adapters
from analysis.statistics import build_analytics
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
            print(f"已导出 {total} 张 4:5 中文卡片 -> {out_dir / 'cards'}")
    finally:
        db.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-wrapped",
        description="Agent Wrapped · 本地只读多 Agent 使用记录分析工具（无 GUI 依赖 CLI）",
    )
    parser.add_argument("--db", default=None, help="指定 SQLite 数据库路径")
    sub = parser.add_subparsers(dest="command", required=True)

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

    p_ex = sub.add_parser("export", help="导出 JSON / CSV / Markdown 或 4:5 中文卡片")
    p_ex.add_argument("--out", default="exports", help="输出目录（默认 ./exports）")
    p_ex.add_argument("--format", choices=["all", "json", "csv", "markdown", "cards"], default="all")
    p_ex.set_defaults(func=cmd_export)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
