from __future__ import annotations

import argparse
import queue
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit(
        f"Agent Wrapped 需要 Python 3.11+（当前为 {sys.version.split()[0]}）。"
        "请升级 Python 或使用 `uv run python app.py` 启动。"
    )

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError as exc:
    raise SystemExit(
        "未能加载 tkinter 图形库，无法启动桌面界面。\n"
        "- Ubuntu/Debian/WSL: sudo apt install python3-tk\n"
        "- macOS (Homebrew):  brew install python-tk\n"
        "- 或直接使用无界面命令行模式: python cli.py --help"
    ) from exc

from adapters.registry import pending_adapters, supported_adapters
from analysis.statistics import build_analytics
from discovery.scanner import DiscoveredSource, DiscoveryScanner, ScanPipeline, ScanSummary
from reports.exporter import export_csv, export_json, export_markdown, export_share_card_series, export_share_cards
from storage.database import Database
from storage.paths import default_db_path
from ui.components import format_number, format_timestamp

UI_FONT = "Segoe UI" if sys.platform.startswith("win") else ("PingFang SC" if sys.platform == "darwin" else "TkDefaultFont")
MONO_FONT = "Consolas" if sys.platform.startswith("win") else ("Menlo" if sys.platform == "darwin" else "TkFixedFont")

PALETTE = {
    "bg": "#0F141D",
    "panel": "#161D29",
    "card": "#1D2636",
    "border": "#2A364B",
    "text": "#EDF2F7",
    "muted": "#9AA8BE",
    "accent": "#4FD1C5",
    "accent_fg": "#081217",
    "warn": "#F6AD55",
    "danger": "#FC8181",
}


class AgentWrappedApp(tk.Tk):
    def __init__(self, db_path: str | Path | None = None):
        super().__init__()
        self.title("Agent Wrapped · 本地多 Agent 使用记录分析工具")
        self.geometry("1280x840")
        self.minsize(1060, 700)

        self.db = Database(default_db_path(db_path))
        self.sources: list[DiscoveredSource] = []
        self.excluded_dirs: list[str] = list(self.db.get_setting("excluded_dirs", []) or [])
        self.custom_dirs: list[str] = list(self.db.get_setting("custom_dirs", []) or [])
        self.last_scan_dirs: list[str] = list(self.db.get_setting("last_scan_dirs", []) or [])
        self.summary: dict = {}
        self.events: queue.Queue = queue.Queue()
        self.stop_scan_event = threading.Event()
        self.is_scanning = False
        self.current_page = "overview"

        # Agent comparison date filter state
        self.range_preset = tk.StringVar(value="全部")
        self.start_date_var = tk.StringVar(value="")
        self.end_date_var = tk.StringVar(value="")

        # Session list filter state
        self.session_agent_var = tk.StringVar(value="全部")
        self.session_status_var = tk.StringVar(value="全部")
        self.session_search_var = tk.StringVar(value="")
        self.show_scan_errors_var = tk.BooleanVar(value=False)

        self._configure_ttk()
        self._build_shell()
        self._refresh_summary()
        self.show_page("overview")
        self.after(100, self._poll_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_ttk(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Treeview",
            background=PALETTE["panel"],
            foreground=PALETTE["text"],
            fieldbackground=PALETTE["panel"],
            rowheight=26,
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background=PALETTE["card"],
            foreground=PALETTE["text"],
            relief="flat",
            font=(UI_FONT, 9, "bold"),
        )
        style.map("Treeview", background=[("selected", "#2B3B54")], foreground=[("selected", "#FFFFFF")])

    def _build_shell(self) -> None:
        self.configure(bg=PALETTE["bg"])
        self.sidebar = tk.Frame(self, bg=PALETTE["panel"], width=220)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        tk.Label(
            self.sidebar,
            text="AGENT\nWRAPPED",
            bg=PALETTE["panel"],
            fg=PALETTE["accent"],
            font=(UI_FONT, 20, "bold"),
            justify="left",
        ).pack(anchor="w", padx=22, pady=(24, 6))
        tk.Label(
            self.sidebar,
            text="本地多 Agent 使用分析",
            bg=PALETTE["panel"],
            fg=PALETTE["muted"],
            font=(UI_FONT, 9),
        ).pack(anchor="w", padx=22, pady=(0, 24))

        self.nav: dict[str, tk.Button] = {}
        nav_items = [
            ("overview", "总览"),
            ("agents", "Agent 对比"),
            ("sessions", "会话列表"),
            ("settings", "设置与扫描"),
        ]
        for key, label in nav_items:
            btn = tk.Button(
                self.sidebar,
                text=label,
                anchor="w",
                bd=0,
                relief="flat",
                padx=22,
                pady=11,
                bg=PALETTE["panel"],
                fg=PALETTE["muted"],
                activebackground=PALETTE["card"],
                activeforeground=PALETTE["text"],
                font=(UI_FONT, 10, "bold"),
                cursor="hand2",
                command=lambda k=key: self.show_page(k),
            )
            btn.pack(fill="x")
            self.nav[key] = btn

        # Status / privacy footer in sidebar
        footer = tk.Frame(self.sidebar, bg=PALETTE["panel"])
        footer.pack(side="bottom", fill="x", padx=18, pady=18)
        self.status_badge = tk.Label(
            footer,
            text="就绪",
            bg=PALETTE["card"],
            fg=PALETTE["accent"],
            font=(UI_FONT, 9, "bold"),
            padx=10,
            pady=6,
            anchor="w",
            wraplength=170,
            justify="left",
        )
        self.status_badge.pack(fill="x", pady=(0, 10))
        tk.Label(
            footer,
            text="本地只读 · 网络关闭\n不读取凭证与 Cookie",
            bg=PALETTE["panel"],
            fg=PALETTE["muted"],
            font=(UI_FONT, 8),
            justify="left",
        ).pack(anchor="w")

        self.content = tk.Frame(self, bg=PALETTE["bg"])
        self.content.pack(side="left", fill="both", expand=True)
        self.page = tk.Frame(self.content, bg=PALETTE["bg"])
        self.page.pack(fill="both", expand=True)

    def _on_close(self) -> None:
        self.stop_scan_event.set()
        try:
            self.db.close()
        except Exception:
            pass
        self.destroy()

    def clear_page(self) -> None:
        for child in self.page.winfo_children():
            child.destroy()

    def _refresh_summary(self, start_date: str | None = None, end_date: str | None = None) -> dict:
        sessions = self.db.list_sessions(include_inactive=False, start_date=start_date, end_date=end_date)
        scan_states = self.db.list_scan_states(include_inactive=True)
        last_at = self.db.last_scanned_at()
        summary = build_analytics(
            sessions=sessions,
            last_scanned_at=last_at,
            scan_states=scan_states,
            start_date=start_date,
            end_date=end_date,
        )
        if not start_date and not end_date:
            self.summary = summary
        return summary

    def header(self, title: str, subtitle: str = "") -> tk.Frame:
        top = tk.Frame(self.page, bg=PALETTE["bg"])
        top.pack(fill="x", padx=28, pady=(22, 12))
        tk.Label(top, text=title, bg=PALETTE["bg"], fg=PALETTE["text"], font=(UI_FONT, 22, "bold")).pack(anchor="w")
        if subtitle:
            tk.Label(top, text=subtitle, bg=PALETTE["bg"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(anchor="w", pady=(3, 0))
        return top

    def metric_card(self, parent: tk.Widget, label: str, value: str, accent: str | None = None) -> tk.Frame:
        box = tk.Frame(parent, bg=PALETTE["card"], padx=14, pady=12, highlightbackground=PALETTE["border"], highlightthickness=1)
        tk.Label(box, text=label, bg=PALETTE["card"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(anchor="w")
        tk.Label(box, text=value, bg=PALETTE["card"], fg=accent or PALETTE["text"], font=(UI_FONT, 18, "bold")).pack(anchor="w", pady=(6, 0))
        return box

    def btn(self, parent: tk.Widget, text: str, command, primary: bool = False, danger: bool = False) -> tk.Button:
        bg = PALETTE["accent"] if primary else (PALETTE["danger"] if danger else PALETTE["card"])
        fg = PALETTE["accent_fg"] if (primary or danger) else PALETTE["text"]
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=PALETTE["border"],
            activeforeground=PALETTE["text"],
            bd=0,
            padx=14,
            pady=7,
            font=(UI_FONT, 9, "bold" if primary else "normal"),
            cursor="hand2",
        )

    def show_page(self, name: str) -> None:
        self.current_page = name
        self.clear_page()
        for key, button in self.nav.items():
            active = key == name
            button.configure(
                bg=PALETTE["card"] if active else PALETTE["panel"],
                fg=PALETTE["accent"] if active else PALETTE["muted"],
            )
        getattr(self, f"page_{name}")()

    # ------------------------------------------------------------------
    # Page 1: 总览
    # ------------------------------------------------------------------
    def page_overview(self) -> None:
        self._refresh_summary()
        self.header("总览", "本地自动发现 · 统一解析 · 增量 SQLite 索引（纯本地运行，不上传任何数据）")

        actions = tk.Frame(self.page, bg=PALETTE["bg"])
        actions.pack(fill="x", padx=28, pady=(0, 14))
        self.btn(actions, "发现本地目录并确认", self.start_discovery, primary=True).pack(side="left", padx=(0, 8))
        self.btn(actions, "增量重新扫描", self.trigger_incremental_rescan).pack(side="left", padx=(0, 8))
        self.btn(actions, "导入 ChatGPT 导出 (.json / .zip)", self.import_chatgpt_export).pack(side="left", padx=(0, 8))
        self.btn(actions, "导出 Markdown", self.export_md_dialog).pack(side="left", padx=(0, 8))
        self.btn(actions, "导出 CSV", self.export_csv_dialog).pack(side="left", padx=(0, 8))
        self.btn(actions, "导出 JSON", self.export_json_dialog).pack(side="left")
        self.btn(actions, "导出中文分享卡片", self.export_share_cards_dialog).pack(side="left", padx=(8, 0))

        cards = tk.Frame(self.page, bg=PALETTE["bg"])
        cards.pack(fill="x", padx=28, pady=(0, 16))
        metrics = [
            ("总会话数", format_number(self.summary.get("session_count", 0)), PALETTE["accent"]),
            ("总消息数", format_number(self.summary.get("message_count", 0)), PALETTE["text"]),
            ("活跃日期数", format_number(self.summary.get("active_days", 0)), PALETTE["text"]),
            ("Agent 数量", format_number(self.summary.get("agent_count", 0)), PALETTE["accent"]),
            ("Token 总量", format_number(self.summary.get("total_tokens", 0)), PALETTE["warn"]),
            ("最近扫描时间", format_timestamp(self.summary.get("last_scanned_at")), PALETTE["muted"]),
        ]
        for idx, (lbl, val, color) in enumerate(metrics):
            card = self.metric_card(cards, lbl, val, color)
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 8, 0))
            cards.columnconfigure(idx, weight=1)

        # Agent session counts table
        mid = tk.Frame(self.page, bg=PALETTE["panel"], padx=16, pady=14)
        mid.pack(fill="both", expand=True, padx=28, pady=(0, 14))
        tk.Label(mid, text="各 Agent 会话数量", bg=PALETTE["panel"], fg=PALETTE["text"], font=(UI_FONT, 12, "bold")).pack(anchor="w", pady=(0, 8))

        cols = ("agent", "sessions", "messages", "tokens", "tools")
        tree = ttk.Treeview(mid, columns=cols, show="headings", height=8)
        headers = {"agent": "Agent", "sessions": "会话数", "messages": "消息数", "tokens": "Token 总量", "tools": "工具调用"}
        for c in cols:
            tree.heading(c, text=headers[c])
            tree.column(c, width=160 if c == "agent" else 120, anchor="w" if c == "agent" else "e")
        for row in self.summary.get("agent_comparison", []):
            tree.insert(
                "",
                "end",
                values=(
                    row["agent"],
                    format_number(row["session_count"]),
                    format_number(row["message_count"]),
                    format_number(row["total_tokens"]),
                    format_number(row["tool_call_count"]),
                ),
            )
        tree.pack(fill="both", expand=True)

        # Current scan directories + support status summary
        info = tk.Frame(self.page, bg=PALETTE["panel"], padx=16, pady=12)
        info.pack(fill="x", padx=28, pady=(0, 20))
        scan_dirs = self._active_scan_dirs()
        dir_text = " | ".join(scan_dirs[:4]) + (f" ... 共 {len(scan_dirs)} 个目录" if len(scan_dirs) > 4 else "")
        if not scan_dirs:
            dir_text = "尚未执行扫描（请点击“发现本地目录并确认”或前往“设置与扫描”）"
        tk.Label(info, text=f"本次/最近扫描目录: {dir_text}", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9), wraplength=960, justify="left").pack(anchor="w")
        sup_names = "、".join(a.agent_name for a in supported_adapters())
        pend_names = "、".join(a.agent_name for a in pending_adapters())
        tk.Label(info, text=f"已支持适配器: {sup_names}", bg=PALETTE["panel"], fg=PALETTE["accent"], font=(UI_FONT, 9)).pack(anchor="w", pady=(4, 0))
        tk.Label(info, text=f"待适配平台: {pend_names}", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 8)).pack(anchor="w", pady=(2, 0))

    # ------------------------------------------------------------------
    # Page 2: Agent 对比
    # ------------------------------------------------------------------
    def page_agents(self) -> None:
        self.header("Agent 对比", "按 Agent 统计会话数、消息数、Token 与工具调用，支持时间范围筛选。")

        bar = tk.Frame(self.page, bg=PALETTE["panel"], padx=14, pady=10)
        bar.pack(fill="x", padx=28, pady=(0, 12))
        tk.Label(bar, text="时间范围:", bg=PALETTE["panel"], fg=PALETTE["text"], font=(UI_FONT, 9)).pack(side="left", padx=(0, 6))
        preset = ttk.Combobox(
            bar,
            textvariable=self.range_preset,
            values=["全部", "近 7 天", "近 30 天", "近 90 天", "今年", "自定义"],
            state="readonly",
            width=10,
        )
        preset.pack(side="left", padx=(0, 12))
        preset.bind("<<ComboboxSelected>>", lambda _e: self._apply_date_preset())

        tk.Label(bar, text="开始日期:", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(side="left")
        tk.Entry(bar, textvariable=self.start_date_var, width=12, bg=PALETTE["card"], fg=PALETTE["text"], insertbackground=PALETTE["text"], bd=0).pack(side="left", padx=(4, 10), ipady=3)
        tk.Label(bar, text="结束日期:", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(side="left")
        tk.Entry(bar, textvariable=self.end_date_var, width=12, bg=PALETTE["card"], fg=PALETTE["text"], insertbackground=PALETTE["text"], bd=0).pack(side="left", padx=(4, 12), ipady=3)
        self.btn(bar, "应用筛选", lambda: self.show_page("agents"), primary=True).pack(side="left")

        start_d = self.start_date_var.get().strip() or None
        end_d = self.end_date_var.get().strip() or None
        filtered = self._refresh_summary(start_date=start_d, end_date=end_d)

        body = tk.Frame(self.page, bg=PALETTE["panel"], padx=14, pady=14)
        body.pack(fill="both", expand=True, padx=28, pady=(0, 20))

        cols = ("agent", "sessions", "messages", "input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens", "total_tokens", "tools", "models")
        tree = ttk.Treeview(body, columns=cols, show="headings")
        labels = {
            "agent": "Agent",
            "sessions": "会话数",
            "messages": "消息数",
            "input_tokens": "输入 Token",
            "output_tokens": "输出 Token",
            "cached_tokens": "缓存 Token",
            "reasoning_tokens": "推理 Token",
            "total_tokens": "总 Token",
            "tools": "工具调用",
            "models": "常见模型",
        }
        widths = {
            "agent": 130,
            "sessions": 80,
            "messages": 80,
            "input_tokens": 105,
            "output_tokens": 105,
            "cached_tokens": 100,
            "reasoning_tokens": 100,
            "total_tokens": 115,
            "tools": 85,
            "models": 200,
        }
        for c in cols:
            tree.heading(c, text=labels[c])
            tree.column(c, width=widths[c], anchor="w" if c in {"agent", "models"} else "e")

        for row in filtered.get("agent_comparison", []):
            tree.insert(
                "",
                "end",
                values=(
                    row["agent"],
                    format_number(row["session_count"]),
                    format_number(row["message_count"]),
                    format_number(row["input_tokens"]),
                    format_number(row["output_tokens"]),
                    format_number(row["cached_input_tokens"]),
                    format_number(row["reasoning_tokens"]),
                    format_number(row["total_tokens"]),
                    format_number(row["tool_call_count"]),
                    ", ".join(row["top_models"]) if row["top_models"] else "-",
                ),
            )
        yscroll = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=yscroll.set)
        tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")

    def _apply_date_preset(self) -> None:
        choice = self.range_preset.get()
        today = datetime.now().date()
        if choice == "全部":
            self.start_date_var.set("")
            self.end_date_var.set("")
        elif choice == "近 7 天":
            self.start_date_var.set((today - timedelta(days=7)).isoformat())
            self.end_date_var.set(today.isoformat())
        elif choice == "近 30 天":
            self.start_date_var.set((today - timedelta(days=30)).isoformat())
            self.end_date_var.set(today.isoformat())
        elif choice == "近 90 天":
            self.start_date_var.set((today - timedelta(days=90)).isoformat())
            self.end_date_var.set(today.isoformat())
        elif choice == "今年":
            self.start_date_var.set(f"{today.year}-01-01")
            self.end_date_var.set(today.isoformat())
        if choice != "自定义":
            self.show_page("agents")

    # ------------------------------------------------------------------
    # Page 3: 会话列表
    # ------------------------------------------------------------------
    def page_sessions(self) -> None:
        self.header("会话列表", "查看所有已解析会话及待适配/错误文件状态。")

        bar = tk.Frame(self.page, bg=PALETTE["panel"], padx=14, pady=10)
        bar.pack(fill="x", padx=28, pady=(0, 10))

        agent_choices = ["全部"] + sorted(self.summary.get("agents", {}).keys())
        tk.Label(bar, text="Agent:", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(side="left")
        ttk.Combobox(bar, textvariable=self.session_agent_var, values=agent_choices, state="readonly", width=15).pack(side="left", padx=(4, 10))

        tk.Label(bar, text="状态:", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(side="left")
        ttk.Combobox(bar, textvariable=self.session_status_var, values=["全部", "parsed", "partial", "unparsed", "error"], state="readonly", width=10).pack(side="left", padx=(4, 10))

        tk.Label(bar, text="搜索:", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(side="left")
        search_entry = tk.Entry(bar, textvariable=self.session_search_var, width=22, bg=PALETTE["card"], fg=PALETTE["text"], insertbackground=PALETTE["text"], bd=0)
        search_entry.pack(side="left", padx=(4, 10), ipady=3)
        search_entry.bind("<Return>", lambda _e: self.show_page("sessions"))

        self.btn(bar, "筛选", lambda: self.show_page("sessions"), primary=True).pack(side="left", padx=(0, 10))
        tk.Checkbutton(
            bar,
            text="包含待适配/异常文件",
            variable=self.show_scan_errors_var,
            bg=PALETTE["panel"],
            fg=PALETTE["text"],
            selectcolor=PALETTE["card"],
            activebackground=PALETTE["panel"],
            activeforeground=PALETTE["text"],
            command=lambda: self.show_page("sessions"),
        ).pack(side="left")

        paned = tk.PanedWindow(self.page, orient="vertical", bg=PALETTE["bg"], sashwidth=6, bd=0)
        paned.pack(fill="both", expand=True, padx=28, pady=(0, 18))

        top_frame = tk.Frame(paned, bg=PALETTE["panel"])
        paned.add(top_frame, height=400)

        cols = ("agent", "title", "project", "created_at", "updated_at", "messages", "tokens", "status", "error")
        tree = ttk.Treeview(top_frame, columns=cols, show="headings")
        headers = {
            "agent": "Agent",
            "title": "标题",
            "project": "项目",
            "created_at": "创建时间",
            "updated_at": "更新时间",
            "messages": "消息数",
            "tokens": "Token 数量",
            "status": "解析状态",
            "error": "解析错误",
        }
        widths = {
            "agent": 115,
            "title": 240,
            "project": 115,
            "created_at": 135,
            "updated_at": 135,
            "messages": 65,
            "tokens": 95,
            "status": 75,
            "error": 180,
        }
        for c in cols:
            tree.heading(c, text=headers[c])
            tree.column(c, width=widths[c], anchor="e" if c in {"messages", "tokens"} else "w")

        sessions = self.db.list_sessions(
            include_inactive=False,
            agent=self.session_agent_var.get(),
            status=self.session_status_var.get(),
            search=self.session_search_var.get(),
        )
        row_map: dict[str, str] = {}
        for idx, row in enumerate(sessions):
            iid = f"s:{idx}"
            row_map[iid] = row["session_id"]
            tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    row.get("source_agent", ""),
                    str(row.get("title") or "")[:90],
                    row.get("project_name") or "-",
                    format_timestamp(row.get("created_at")),
                    format_timestamp(row.get("updated_at")),
                    format_number(row.get("message_count", 0)),
                    f"{format_number(row.get('total_tokens', 0))} ({row.get('accuracy_level', 'estimated')[:3]})",
                    row.get("parse_status", "parsed"),
                    row.get("parse_error", ""),
                ),
            )

        if self.show_scan_errors_var.get():
            for idx, st in enumerate(self.db.list_scan_states(include_inactive=True)):
                if st.get("status") not in {"unparsed", "error", "deleted"}:
                    continue
                if self.session_status_var.get() not in {"全部", st.get("status")}:
                    continue
                tree.insert(
                    "",
                    "end",
                    iid=f"f:{idx}",
                    values=(
                        st.get("adapter_name") or "未识别",
                        Path(st.get("source_file", "")).name,
                        "-",
                        "-",
                        format_timestamp(st.get("last_scanned_at")),
                        "0",
                        "0",
                        st.get("status", "unparsed"),
                        st.get("error_message", ""),
                    ),
                )

        yscroll = ttk.Scrollbar(top_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=yscroll.set)
        tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")

        detail_frame = tk.Frame(paned, bg=PALETTE["panel"], padx=12, pady=10)
        paned.add(detail_frame)
        tk.Label(detail_frame, text="会话详情（点击上方任意会话查看）", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9, "bold")).pack(anchor="w")
        detail_text = tk.Text(detail_frame, bg=PALETTE["card"], fg=PALETTE["text"], bd=0, padx=10, pady=8, font=(MONO_FONT, 9), wrap="word")
        detail_text.pack(fill="both", expand=True, pady=(6, 0))
        detail_text.configure(state="disabled")

        def on_select(_event=None):
            sel = tree.selection()
            if not sel:
                return
            iid = sel[0]
            detail_text.configure(state="normal")
            detail_text.delete("1.0", "end")
            sid = row_map.get(iid)
            if not sid:
                vals = tree.item(iid, "values")
                detail_text.insert("end", f"文件/记录状态: {vals[7]}\n说明: {vals[8]}\n")
                detail_text.configure(state="disabled")
                return
            info = self.db.get_session_detail(sid)
            if not info:
                detail_text.configure(state="disabled")
                return
            s = info["session"]
            msgs = info["messages"]
            usages = info["usages"]
            tools = info["tool_calls"]
            in_tok = sum(u["input_tokens"] for u in usages)
            out_tok = sum(u["output_tokens"] for u in usages)
            cache_tok = sum(u["cached_input_tokens"] for u in usages)
            tot_tok = sum(u["total_tokens"] for u in usages)
            detail_text.insert(
                "end",
                f"Session ID: {s['session_id']}\n"
                f"Agent: {s['source_agent']}  |  Model: {s['model']}  |  Parser: v{s['parser_version']}\n"
                f"Project: {s['project_name'] or '-'} ({s['project_path'] or '-'})\n"
                f"Source: {s['source_file']}\n"
                f"Tokens: total={tot_tok:,} (in={in_tok:,}, out={out_tok:,}, cached={cache_tok:,})  |  Tools: {len(tools)}\n"
                + "-" * 72 + "\n",
            )
            if tools:
                detail_text.insert("end", "工具调用:\n")
                for tc in tools[:15]:
                    flag = "OK" if tc["success"] == 1 else ("FAIL" if tc["success"] == 0 else "?")
                    detail_text.insert("end", f"  - [{flag}] {tc['tool_name']}: {tc['input_summary'][:120]}\n")
                detail_text.insert("end", "-" * 72 + "\n")
            for m in msgs[:20]:
                snippet = m["content"].replace("\n", " ")[:300]
                detail_text.insert("end", f"[{m['sequence']}] ({m['role']}) {snippet}\n")
            if len(msgs) > 20:
                detail_text.insert("end", f"... 其余 {len(msgs) - 20} 条消息已省略 ...\n")
            detail_text.configure(state="disabled")

        tree.bind("<<TreeviewSelect>>", on_select)

    # ------------------------------------------------------------------
    # Page 4: 设置与扫描
    # ------------------------------------------------------------------
    def page_settings(self) -> None:
        self.header("设置与扫描", "管理已发现目录、本次扫描目录、排除目录，执行增量扫描或导出分析结果。")

        # Top action buttons
        actions = tk.Frame(self.page, bg=PALETTE["bg"])
        actions.pack(fill="x", padx=28, pady=(0, 12))
        self.btn(actions, "发现本地目录", self.start_discovery, primary=True).pack(side="left", padx=(0, 8))
        self.btn(actions, "确认目录并开始扫描", self.start_confirmed_scan, primary=True).pack(side="left", padx=(0, 8))
        self.btn(actions, "重新扫描", self.trigger_incremental_rescan).pack(side="left", padx=(0, 8))
        self.btn(actions, "添加自定义目录", self.add_custom_dir).pack(side="left", padx=(0, 8))
        self.btn(actions, "导入 ChatGPT (.json/.zip)", self.import_chatgpt_export).pack(side="left", padx=(0, 8))
        if self.is_scanning:
            self.btn(actions, "暂停扫描", self.pause_scan, danger=True).pack(side="left", padx=(0, 8))
        self.btn(actions, "清空本地索引", self.clear_local_index, danger=True).pack(side="right")

        # Export row
        exp = tk.Frame(self.page, bg=PALETTE["panel"], padx=14, pady=10)
        exp.pack(fill="x", padx=28, pady=(0, 12))
        tk.Label(exp, text="数据导出:", bg=PALETTE["panel"], fg=PALETTE["text"], font=(UI_FONT, 9, "bold")).pack(side="left", padx=(0, 10))
        self.btn(exp, "导出 JSON", self.export_json_dialog).pack(side="left", padx=(0, 8))
        self.btn(exp, "导出 CSV", self.export_csv_dialog).pack(side="left", padx=(0, 8))
        self.btn(exp, "导出 Markdown", self.export_md_dialog).pack(side="left", padx=(0, 8))
        self.btn(exp, "导出中文分享卡片", self.export_share_cards_dialog).pack(side="left", padx=(0, 16))
        tk.Label(exp, text="所有导出仅保存在本地，网络默认关闭。", bg=PALETTE["panel"], fg=PALETTE["muted"], font=(UI_FONT, 9)).pack(side="left")

        # Main 2-column area: Left = Discovered & Scan Directories, Right = Excluded dirs + Log
        grid = tk.Frame(self.page, bg=PALETTE["bg"])
        grid.pack(fill="both", expand=True, padx=28, pady=(0, 18))
        grid.columnconfigure(0, weight=3)
        grid.columnconfigure(1, weight=2)
        grid.rowconfigure(0, weight=1)

        left = tk.Frame(grid, bg=PALETTE["panel"], padx=14, pady=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tk.Label(left, text="已发现目录与本次扫描目录（选中行可切换“纳入扫描 / 排除”）", bg=PALETTE["panel"], fg=PALETTE["text"], font=(UI_FONT, 10, "bold")).pack(anchor="w", pady=(0, 8))

        dcols = ("agent", "directory", "files", "support", "selected")
        self.dir_tree = ttk.Treeview(left, columns=dcols, show="headings", height=12)
        dheaders = {"agent": "Agent", "directory": "目录", "files": "候选文件", "support": "适配器", "selected": "本次扫描"}
        dwidths = {"agent": 110, "directory": 300, "files": 70, "support": 70, "selected": 75}
        for c in dcols:
            self.dir_tree.heading(c, text=dheaders[c])
            self.dir_tree.column(c, width=dwidths[c], anchor="e" if c == "files" else "w")
        for idx, src in enumerate(self.sources):
            self.dir_tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    src.agent_name,
                    src.directory,
                    src.file_count,
                    "已支持" if src.supported else "待适配",
                    "跳过" if src.skipped else "已纳入",
                ),
            )
        self.dir_tree.pack(fill="both", expand=True)

        lctrl = tk.Frame(left, bg=PALETTE["panel"])
        lctrl.pack(fill="x", pady=(8, 0))
        self.btn(lctrl, "切换选中目录扫描/跳过", self._toggle_selected_source).pack(side="left", padx=(0, 8))
        self.btn(lctrl, "将选中目录加入排除列表", self._exclude_selected_source).pack(side="left")

        right = tk.Frame(grid, bg=PALETTE["panel"], padx=14, pady=12)
        right.grid(row=0, column=1, sticky="nsew")
        tk.Label(right, text="排除目录", bg=PALETTE["panel"], fg=PALETTE["text"], font=(UI_FONT, 10, "bold")).pack(anchor="w")
        self.excluded_listbox = tk.Listbox(right, height=6, bg=PALETTE["card"], fg=PALETTE["text"], bd=0, selectbackground="#2B3B54")
        for item in self.excluded_dirs:
            self.excluded_listbox.insert("end", item)
        self.excluded_listbox.pack(fill="x", pady=(6, 6))

        ectrl = tk.Frame(right, bg=PALETTE["panel"])
        ectrl.pack(fill="x", pady=(0, 12))
        self.btn(ectrl, "添加排除目录", self.add_excluded_dir).pack(side="left", padx=(0, 8))
        self.btn(ectrl, "移除选中", self.remove_excluded_dir).pack(side="left")

        tk.Label(right, text="扫描日志与隐私保护状态", bg=PALETTE["panel"], fg=PALETTE["text"], font=(UI_FONT, 10, "bold")).pack(anchor="w")
        self.log_text = tk.Text(right, height=10, bg=PALETTE["card"], fg=PALETTE["muted"], bd=0, padx=8, pady=6, font=(MONO_FONT, 8))
        self.log_text.pack(fill="both", expand=True, pady=(6, 0))
        self.log_text.insert(
            "end",
            "安全策略: 跳过 .ssh / 浏览器 Cookie / 密码管理器 / token·secret·credential·password·private_key / 符号链接；默认不扫描整个用户目录。\n",
        )
        self.log_text.configure(state="disabled")

    def _active_scan_dirs(self) -> list[str]:
        if self.sources:
            return sorted({s.directory for s in self.sources if not s.skipped})
        return self.last_scan_dirs

    def _toggle_selected_source(self) -> None:
        if not hasattr(self, "dir_tree"):
            return
        for iid in self.dir_tree.selection():
            idx = int(iid)
            src = self.sources[idx]
            src.skipped = not src.skipped
            vals = list(self.dir_tree.item(iid, "values"))
            vals[-1] = "跳过" if src.skipped else "已纳入"
            self.dir_tree.item(iid, values=vals)

    def _exclude_selected_source(self) -> None:
        if not hasattr(self, "dir_tree"):
            return
        changed = False
        for iid in self.dir_tree.selection():
            idx = int(iid)
            directory = self.sources[idx].directory
            self.sources[idx].skipped = True
            if directory not in self.excluded_dirs:
                self.excluded_dirs.append(directory)
                changed = True
        if changed:
            self.db.set_setting("excluded_dirs", self.excluded_dirs)
            self.show_page("settings")

    def add_excluded_dir(self) -> None:
        path = filedialog.askdirectory(title="选择要排除的目录")
        if path and path not in self.excluded_dirs:
            self.excluded_dirs.append(path)
            self.db.set_setting("excluded_dirs", self.excluded_dirs)
            self.show_page("settings")

    def remove_excluded_dir(self) -> None:
        if not hasattr(self, "excluded_listbox"):
            return
        sel = self.excluded_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        self.excluded_dirs.pop(idx)
        self.db.set_setting("excluded_dirs", self.excluded_dirs)
        self.show_page("settings")

    def add_custom_dir(self) -> None:
        path = filedialog.askdirectory(title="选择自定义 Agent 数据目录")
        if not path:
            return
        if path not in self.custom_dirs:
            self.custom_dirs.append(path)
            self.db.set_setting("custom_dirs", self.custom_dirs)
        scanner = DiscoveryScanner(custom_paths=[path], excluded=self.excluded_dirs)
        discovered = scanner.discover()
        if not discovered:
            messagebox.showwarning("目录已跳过", "该目录为空、包含敏感路径或属于过宽根目录（如整个用户目录）。")
            return
        self.sources.extend(discovered)
        self.show_page("settings")

    def import_chatgpt_export(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择 ChatGPT 官方导出的 conversations.json 或 .zip 文件",
            filetypes=[("ChatGPT 导出文件", "*.json *.zip"), ("所有文件", "*.*")],
        )
        if not selected:
            return
        self.show_page("settings")
        self._set_status("正在导入 ChatGPT 导出…")

        def worker():
            pipeline = ScanPipeline(self.db, excluded=self.excluded_dirs)
            outcome, res = pipeline.scan_file(Path(selected), force=True, fallback_agent_hint="ChatGPT")
            self.events.put(("import_done", (selected, outcome, res)))

        threading.Thread(target=worker, daemon=True).start()

    def start_discovery(self) -> None:
        if self.is_scanning:
            return
        self.show_page("settings")
        self._set_status("正在发现本地目录…")

        def worker():
            scanner = DiscoveryScanner(excluded=self.excluded_dirs)
            found = scanner.discover(progress=lambda m: self.events.put(("log", m)))
            for custom in self.custom_dirs:
                found.extend(DiscoveryScanner(custom_paths=[custom], excluded=self.excluded_dirs).discover())
            self.events.put(("discovered", found))

        threading.Thread(target=worker, daemon=True).start()

    def start_confirmed_scan(self) -> None:
        if self.is_scanning:
            return
        if not self.sources:
            self.start_discovery()
            return
        selected = [s for s in self.sources if not s.skipped]
        if not selected:
            messagebox.showinfo("未选择目录", "请至少保留一个“已纳入”的目录。")
            return
        preview_dirs = "\n".join(f"- [{s.agent_name}] {s.directory} ({s.file_count} 文件)" for s in selected[:12])
        if not messagebox.askyesno("确认本次扫描目录", f"将只读扫描以下目录：\n\n{preview_dirs}\n\n确认继续？"):
            return
        self._run_scan_worker(selected)

    def trigger_incremental_rescan(self) -> None:
        if self.is_scanning:
            return
        if self.sources:
            selected = [s for s in self.sources if not s.skipped]
            if selected:
                self._run_scan_worker(selected)
                return
        # Discover first and ask confirmation before first scan
        self.start_discovery()

    def _run_scan_worker(self, selected: list[DiscoveredSource]) -> None:
        self.is_scanning = True
        self.stop_scan_event.clear()
        self.show_page("settings")
        self._set_status("增量扫描中…")

        def worker():
            pipeline = ScanPipeline(self.db, excluded=self.excluded_dirs)
            summary = pipeline.scan_sources(
                selected,
                force=False,
                progress=lambda m: self.events.put(("log", m)),
                stop_event=self.stop_scan_event,
            )
            self.events.put(("scan_done", summary))

        threading.Thread(target=worker, daemon=True).start()

    def pause_scan(self) -> None:
        self.stop_scan_event.set()
        self._set_status("正在安全暂停…")

    def clear_local_index(self) -> None:
        if not messagebox.askyesno("清空本地索引", "仅清空本地 SQLite 缓存与分析索引，不会修改任何原始 Agent 文件。确定清空？"):
            return
        self.db.clear_index()
        self._refresh_summary()
        self._set_status("索引已清空")
        self.show_page(self.current_page)

    def export_json_dialog(self) -> None:
        target = filedialog.asksaveasfilename(title="导出 JSON", defaultextension=".json", filetypes=[("JSON", "*.json")], initialfile="agent_usage_report.json")
        if target:
            export_json(self.db, target)
            messagebox.showinfo("导出成功", f"已导出 JSON 到:\n{target}")

    def export_csv_dialog(self) -> None:
        target = filedialog.asksaveasfilename(title="导出 CSV", defaultextension=".csv", filetypes=[("CSV", "*.csv")], initialfile="agent_sessions.csv")
        if target:
            export_csv(self.db, target)
            messagebox.showinfo("导出成功", f"已导出 CSV 到:\n{target}")

    def export_md_dialog(self) -> None:
        target = filedialog.asksaveasfilename(title="导出 Markdown", defaultextension=".md", filetypes=[("Markdown", "*.md")], initialfile="agent_usage_report.md")
        if target:
            export_markdown(self.db, target)
            messagebox.showinfo("导出成功", f"已导出 Markdown 到:\n{target}")

    def export_share_cards_dialog(self) -> None:
        target_dir = filedialog.askdirectory(title="选择中文分享卡片导出目录", mustexist=False)
        if not target_dir:
            return
        try:
            cards = export_share_card_series(self.db, target_dir)
            card_count = sum(len(paths) for paths in cards.values())
            contact_sheet = Path(target_dir) / "agent_wrapped_share_series_contact_sheet.png"
            self._set_status(f"已导出 {card_count} 张中文分享卡片")
            card_names = ", ".join(path.name for paths in cards.values() for path in paths)
            messagebox.showinfo(
                "分享卡片导出成功",
                f"已导出 {card_count} 张 4:5 中文卡片到:\n{target_dir}\n\n"
                "卡片按 Editorial、Receipt、BentoLight 三种风格各生成四页。\n"
                f"卡片: {card_names}\n\n联系页: {contact_sheet}",
            )
        except Exception as exc:
            self._set_status("分享卡片导出失败")
            messagebox.showerror("分享卡片导出失败", str(exc))
    def _set_status(self, text: str) -> None:
        if hasattr(self, "status_badge"):
            self.status_badge.configure(text=text)

    def _append_log(self, line: str) -> None:
        if hasattr(self, "log_text"):
            try:
                self.log_text.configure(state="normal")
                self.log_text.insert("end", line + "\n")
                self.log_text.see("end")
                self.log_text.configure(state="disabled")
            except tk.TclError:
                pass

    def _poll_events(self) -> None:
        try:
            while True:
                event, payload = self.events.get_nowait()
                if event == "log":
                    self._append_log(str(payload))
                    self._set_status(str(payload)[:36])
                elif event == "discovered":
                    self.sources = payload
                    self._set_status(f"已发现 {len(self.sources)} 个目录，请确认")
                    if self.current_page == "settings":
                        self.show_page("settings")
                elif event == "scan_done":
                    self.is_scanning = False
                    summary: ScanSummary = payload
                    self.last_scan_dirs = summary.scanned_dirs
                    self._refresh_summary()
                    self._set_status(
                        f"扫描完成: 解析 {summary.parsed_files + summary.partial_files} / 跳过 {summary.skipped_unchanged} / 待适配 {summary.unparsed_files}"
                    )
                    self.show_page("overview")
                elif event == "import_done":
                    path_str, outcome, res = payload
                    self._refresh_summary()
                    if outcome in {"parsed", "partial"}:
                        cnt = len(res.sessions) if res else 0
                        self._set_status(f"导入成功: {cnt} 个会话")
                        messagebox.showinfo("导入成功", f"已从 {Path(path_str).name} 导入 {cnt} 个会话。")
                        self.show_page("overview")
                    else:
                        err = res.error if res else "未识别格式"
                        self._set_status("导入未解析")
                        messagebox.showwarning("导入未完成", f"{Path(path_str).name}: {err}")
        except queue.Empty:
            pass
        self.after(100, self._poll_events)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agent Wrapped · 本地多 Agent 使用记录分析桌面端")
    parser.add_argument("--db", default=None, help="指定 SQLite 索引文件路径（默认自动使用用户数据目录）")
    args = parser.parse_args(argv)
    app = AgentWrappedApp(db_path=args.db)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
