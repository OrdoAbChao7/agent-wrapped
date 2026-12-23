from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from analysis.statistics import build_analytics, build_report
from reports.batch_share_cards import FEATURED_THEMES, export_all_themes
from reports.html_card_renderer import export_html_card_series
from reports.share_card_series import THEMES as SERIES_THEMES, export_all_card_series
from storage.database import Database

CSV_COLUMNS = [
    "source_agent",
    "session_id",
    "title",
    "project_name",
    "project_path",
    "model",
    "created_at",
    "updated_at",
    "message_count",
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_creation_tokens",
    "reasoning_tokens",
    "total_tokens",
    "accuracy_level",
    "tool_call_count",
    "parse_status",
    "parse_error",
    "source_file",
]


def _collect_export_bundle(
    db: Database,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    sessions = db.list_sessions(include_inactive=False, start_date=start_date, end_date=end_date)
    scan_states = db.list_scan_states(include_inactive=True)
    summary = build_analytics(
        sessions=sessions,
        last_scanned_at=db.last_scanned_at(),
        scan_states=scan_states,
        start_date=start_date,
        end_date=end_date,
    )
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "sessions": sessions,
        "scan_states": scan_states,
    }


def export_json(
    db: Database,
    target_path: str | Path,
    start_date: str | None = None,
    end_date: str | None = None,
) -> Path:
    path = Path(target_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bundle = _collect_export_bundle(db, start_date=start_date, end_date=end_date)
    path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def export_csv(
    db: Database,
    target_path: str | Path,
    start_date: str | None = None,
    end_date: str | None = None,
) -> Path:
    path = Path(target_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sessions = db.list_sessions(include_inactive=False, start_date=start_date, end_date=end_date)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in sessions:
            writer.writerow({col: row.get(col, "") for col in CSV_COLUMNS})
    return path


def export_markdown(
    db: Database,
    target_path: str | Path,
    start_date: str | None = None,
    end_date: str | None = None,
) -> Path:
    path = Path(target_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bundle = _collect_export_bundle(db, start_date=start_date, end_date=end_date)
    summary = bundle["summary"]
    sessions = bundle["sessions"]
    scan_states = bundle["scan_states"]

    lines: list[str] = [
        "# 本地多 Agent 使用记录分析报告",
        "",
        f"- 导出时间: `{bundle['exported_at']}`",
        f"- 最近扫描时间: `{summary.get('last_scanned_at') or '暂无'}`",
    ]
    if start_date or end_date:
        lines.append(f"- 时间范围: `{start_date or '不限'} ~ {end_date or '不限'}`")

    lines.extend(
        [
            "",
            "## 总览指标",
            "",
            "| 指标 | 数值 |",
            "| --- | ---: |",
            f"| 总会话数 | {summary['session_count']:,} |",
            f"| 总消息数 | {summary['message_count']:,} |",
            f"| 活跃日期数 | {summary['active_days']:,} |",
            f"| Agent 数量 | {summary['agent_count']:,} |",
            f"| Token 总量 | {summary['total_tokens']:,} |",
            f"| 工具调用总量 | {summary['tool_call_count']:,} |",
            "",
            "## Agent 对比",
            "",
            "| Agent | 会话数 | 消息数 | 输入 Token | 输出 Token | 缓存 Token | 推理 Token | 总 Token | 工具调用 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for item in summary.get("agent_comparison", []):
        lines.append(
            f"| {item['agent']} | {item['session_count']:,} | {item['message_count']:,} | "
            f"{item['input_tokens']:,} | {item['output_tokens']:,} | {item['cached_input_tokens']:,} | "
            f"{item['reasoning_tokens']:,} | {item['total_tokens']:,} | {item['tool_call_count']:,} |"
        )
    if not summary.get("agent_comparison"):
        lines.append("| 暂无数据 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |")

    lines.extend(
        [
            "",
            "## 会话列表",
            "",
            "| Agent | 标题 | 项目 | 创建时间 | 更新时间 | 消息数 | Token 数量 | 状态 | 错误 |",
            "| --- | --- | --- | --- | --- | ---: | ---: | --- | --- |",
        ]
    )
    for row in sessions:
        title = str(row.get("title") or "").replace("|", "\\|").replace("\n", " ")[:80]
        project = str(row.get("project_name") or "").replace("|", "\\|")
        err = str(row.get("parse_error") or "").replace("|", "\\|")[:60]
        created = str(row.get("created_at") or "")[:19].replace("T", " ")
        updated = str(row.get("updated_at") or "")[:19].replace("T", " ")
        lines.append(
            f"| {row.get('source_agent', '')} | {title} | {project} | {created} | {updated} | "
            f"{int(row.get('message_count') or 0):,} | {int(row.get('total_tokens') or 0):,} | "
            f"{row.get('parse_status', '')} | {err} |"
        )
    if not sessions:
        lines.append("| 暂无会话 | - | - | - | - | 0 | 0 | - | - |")

    unparsed = [s for s in scan_states if s.get("status") in {"unparsed", "error", "deleted"}]
    if unparsed:
        lines.extend(
            [
                "",
                "## 待适配与异常文件",
                "",
                "| 文件 | 状态 | 说明 |",
                "| --- | --- | --- |",
            ]
        )
        for st in unparsed[:100]:
            fname = Path(st.get("source_file", "")).name.replace("|", "\\|")
            err = str(st.get("error_message") or "").replace("|", "\\|")
            lines.append(f"| {fname} | {st.get('status', '')} | {err} |")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path

def _build_card_report(
    db: Database,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Combine event-level SQLite analytics, legacy narrative fields, and top tools/models."""
    sessions = db.list_sessions(include_inactive=False, start_date=start_date, end_date=end_date)
    scan_states = db.list_scan_states(include_inactive=True)
    analytics = build_analytics(
        sessions=sessions,
        last_scanned_at=db.last_scanned_at(),
        scan_states=scan_states,
        start_date=start_date,
        end_date=end_date,
    )
    legacy = build_report(sessions)
    report: dict[str, Any] = {**legacy, **analytics}
    report["top_tools"] = db.top_tools(limit=8)
    report["top_models"] = db.top_models(limit=8)
    return report


def export_share_cards(
    db: Database,
    output_dir: str | Path,
    stem: str = "agent_wrapped_share",
    themes: list[str] | tuple[str, ...] | None = None,
    contact_sheet: bool = True,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Path]:
    """Render the Chinese-first 4:5 share cards from the current local index.

    The card renderer uses the richer legacy report shape, so this helper keeps
    the database export boundary in one place and derives that shape from the
    same filtered sessions used by the other exporters. The returned mapping
    contains one entry per theme. When contact_sheet is true, the comparison
    sheet is written beside those cards at <stem>_contact_sheet.png.
    """
    report = _build_card_report(db, start_date=start_date, end_date=end_date)
    directory = Path(output_dir)
    contact_sheet_path = directory / f"{stem}_contact_sheet.png" if contact_sheet else None
    return export_all_themes(
        report,
        directory,
        stem=stem,
        themes=themes or FEATURED_THEMES,
        contact_sheet_path=contact_sheet_path,
    )


def export_share_card_series(
    db: Database,
    output_dir: str | Path,
    stem: str = "agent_wrapped_share",
    themes: list[str] | tuple[str, ...] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    engine: str = "auto",
) -> dict[str, list[Path]]:
    """Export the four-page Chinese share-card series for each visual theme.

    Uses the local offline HTML+CSS+SVG renderer (`engine="auto"` / `"html"`) when a
    local Chromium/Edge browser is available, and automatically falls back to the
    zero-dependency Pillow renderer (`engine="pillow"`) on headless minimal hosts.
    """
    report = _build_card_report(db, start_date=start_date, end_date=end_date)
    selected = tuple(themes or SERIES_THEMES)
    if engine == "pillow":
        return export_all_card_series(report, Path(output_dir), stem=stem, themes=selected)
    return export_html_card_series(report, Path(output_dir), stem=stem, themes=selected)
