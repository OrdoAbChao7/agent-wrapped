from __future__ import annotations

import queue
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from adapters.registry import default_adapters
from analysis.statistics import build_report
from discovery.scanner import DiscoveryScanner, DiscoveredSource
from reports.share_card_new import export_share_card
from storage.database import Database


THEMES = {
    "Aurora": {"bg": "#080B12", "panel": "#101625", "card": "#151E31", "text": "#F4F7FA", "muted": "#93A4BD", "cyan": "#65F6E8", "purple": "#9B7BFF", "pink": "#FF66C4"},
    "Cyber": {"bg": "#06080D", "panel": "#10131D", "card": "#161C2A", "text": "#F4F7FA", "muted": "#94A0B8", "cyan": "#33DCFF", "purple": "#FFD54F", "pink": "#FF5294"},
    "Nebula": {"bg": "#0E0918", "panel": "#191028", "card": "#21163A", "text": "#F4F7FA", "muted": "#B2A3CB", "cyan": "#C489FF", "purple": "#70B3FF", "pink": "#FF8FD1"},
}


class AgentWrappedApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Agent Wrapped · Local AI Usage Report")
        self.geometry("1260x820")
        self.minsize(1040, 700)
        self.db = Database(Path(__file__).with_name("agent_wrapped.db"))
        self.sources: list[DiscoveredSource] = []
        self.selected_sources: dict[str, tk.BooleanVar] = {}
        self.summary: dict = {}
        self.events: queue.Queue = queue.Queue()
        self.theme_name = tk.StringVar(value="Aurora")
        self._build_shell()
        self.show_page("home")
        self.after(100, self._poll_events)

    @property
    def theme(self):
        return THEMES[self.theme_name.get()]

    def _build_shell(self):
        self.configure(bg=self.theme["bg"])
        self.sidebar = tk.Frame(self, bg=self.theme["panel"], width=220)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        tk.Label(self.sidebar, text="AGENT\nWRAPPED", bg=self.theme["panel"], fg=self.theme["cyan"], font=("Segoe UI", 22, "bold"), justify="left").pack(anchor="w", padx=24, pady=(28, 8))
        tk.Label(self.sidebar, text="LOCAL AI USAGE REPORT", bg=self.theme["panel"], fg=self.theme["muted"], font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=24, pady=(0, 28))
        self.nav = {}
        items = [("home", "⌂  扫描首页"), ("discovery", "◈  数据源发现"), ("overview", "✦  总览报告"), ("agents", "◉  Agent 对比"), ("timeline", "◷  时间分析"), ("topics", "◌  主题分析"), ("personality", "✧  AI 人格"), ("share", "▣  分享卡片"), ("settings", "⚙  设置与隐私")]
        for key, label in items:
            btn = tk.Button(self.sidebar, text=label, anchor="w", bd=0, relief="flat", padx=22, pady=11, bg=self.theme["panel"], fg=self.theme["muted"], activebackground=self.theme["card"], activeforeground=self.theme["text"], font=("Segoe UI", 10), command=lambda k=key: self.show_page(k))
            btn.pack(fill="x")
            self.nav[key] = btn
        tk.Label(self.sidebar, text="LOCAL FIRST\nNO UPLOADS", bg=self.theme["panel"], fg=self.theme["cyan"], justify="left", font=("Segoe UI", 8, "bold")).pack(side="bottom", anchor="w", padx=24, pady=26)
        self.content = tk.Frame(self, bg=self.theme["bg"])
        self.content.pack(side="left", fill="both", expand=True)
        self.page = tk.Frame(self.content, bg=self.theme["bg"])
        self.page.pack(fill="both", expand=True)

    def clear_page(self):
        for child in self.page.winfo_children():
            child.destroy()

    def header(self, eyebrow: str, title: str, description: str = ""):
        top = tk.Frame(self.page, bg=self.theme["bg"])
        top.pack(fill="x", padx=42, pady=(34, 12))
        tk.Label(top, text=eyebrow.upper(), bg=self.theme["bg"], fg=self.theme["cyan"], font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(top, text=title, bg=self.theme["bg"], fg=self.theme["text"], font=("Segoe UI", 28, "bold")).pack(anchor="w", pady=(4, 0))
        if description:
            tk.Label(top, text=description, bg=self.theme["bg"], fg=self.theme["muted"], font=("Segoe UI", 10)).pack(anchor="w", pady=(4, 0))

    def card(self, parent, title: str, value: str = "", accent: str | None = None):
        box = tk.Frame(parent, bg=self.theme["card"], padx=18, pady=16)
        box.pack_propagate(False)
        if title:
            tk.Label(box, text=title.upper(), bg=self.theme["card"], fg=self.theme["muted"], font=("Segoe UI", 8, "bold")).pack(anchor="w")
        if value:
            tk.Label(box, text=value, bg=self.theme["card"], fg=accent or self.theme["text"], font=("Segoe UI", 22, "bold")).pack(anchor="w", pady=(8, 0))
        return box

    def primary_button(self, parent, text, command):
        return tk.Button(parent, text=text, command=command, bg=self.theme["cyan"], fg="#071017", activebackground=self.theme["text"], activeforeground="#071017", bd=0, padx=22, pady=10, font=("Segoe UI", 10, "bold"), cursor="hand2")

    def show_page(self, name: str):
        self.clear_page()
        for key, button in self.nav.items():
            button.configure(bg=self.theme["card"] if key == name else self.theme["panel"], fg=self.theme["text"] if key == name else self.theme["muted"])
        getattr(self, f"page_{name}")()

    def page_home(self):
        self.header("Agent Wrapped 2026", "你的 AI 使用年报", "本地扫描 · 统一解析 · 隐私优先 · 一键分享")
        hero = tk.Frame(self.page, bg=self.theme["card"], padx=30, pady=28)
        hero.pack(fill="x", padx=42, pady=18)
        tk.Label(hero, text="准备好看看这一年，你和多少个 Agent 一起工作了吗？", bg=self.theme["card"], fg=self.theme["text"], font=("Segoe UI", 18, "bold")).pack(anchor="w")
        tk.Label(hero, text="程序会按顺序检查 AppData、常见配置目录和工作区。扫描前你可以逐项确认目录，原始文件保持不变。", bg=self.theme["card"], fg=self.theme["muted"], font=("Segoe UI", 10), wraplength=760, justify="left").pack(anchor="w", pady=(10, 20))
        row = tk.Frame(hero, bg=self.theme["card"])
        row.pack(anchor="w")
        self.primary_button(row, "开始扫描", self.start_discovery).pack(side="left")
        tk.Button(row, text="加载模拟数据", command=self.load_sample, bg=self.theme["panel"], fg=self.theme["text"], bd=0, padx=20, pady=10, font=("Segoe UI", 10)).pack(side="left", padx=12)
        stats = tk.Frame(self.page, bg=self.theme["bg"])
        stats.pack(fill="x", padx=42, pady=14)
        values = [("已发现 Agent", self.summary.get("agent_count", 0), self.theme["cyan"]), ("总对话", self.summary.get("conversation_count", 0), self.theme["purple"]), ("总 Token", f"{self.summary.get('total_tokens', 0):,}", self.theme["pink"]), ("活跃天数", self.summary.get("active_days", 0), self.theme["cyan"])]
        for title, value, accent in values:
            box = self.card(stats, title, str(value), accent)
            box.configure(width=180, height=100)
            box.pack(side="left", padx=(0, 14))
        notice = tk.Frame(self.page, bg=self.theme["panel"], padx=20, pady=16)
        notice.pack(fill="x", padx=42, pady=22)
        tk.Label(notice, text="隐私边界", bg=self.theme["panel"], fg=self.theme["cyan"], font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(notice, text="不上传对话内容 · 不读取 Cookie、密码、API Key 和 Token · 网络默认关闭 · 分享卡片隐藏正文和私人路径", bg=self.theme["panel"], fg=self.theme["text"], font=("Segoe UI", 10)).pack(anchor="w", pady=(6, 0))

    def page_discovery(self):
        self.header("Discovery", "扫描目录确认", "请确认以下目录。取消勾选即可跳过某个 Agent 或目录。")
        body = tk.Frame(self.page, bg=self.theme["bg"])
        body.pack(fill="both", expand=True, padx=42, pady=10)
        columns = ("agent", "directory", "files", "parseable", "updated", "status")
        tree = ttk.Treeview(body, columns=columns, show="headings", height=18)
        labels = {"agent": "Agent", "directory": "检测到的目录", "files": "文件数", "parseable": "可解析", "updated": "最近更新时间", "status": "状态"}
        for column in columns:
            tree.heading(column, text=labels[column])
            tree.column(column, width=120 if column != "directory" else 420, anchor="w")
        tree.pack(fill="both", expand=True)
        self.selected_sources = {}
        for index, source in enumerate(self.sources):
            var = tk.BooleanVar(value=not source.skipped)
            self.selected_sources[str(index)] = var
            status = "待确认" if source.needs_confirmation else "已确认"
            tree.insert("", "end", iid=str(index), values=(source.agent_name, source.directory, source.file_count, source.parseable_count, source.latest_mtime[:19].replace("T", " "), status))
        controls = tk.Frame(self.page, bg=self.theme["bg"])
        controls.pack(fill="x", padx=42, pady=16)
        self.primary_button(controls, "确认并解析", lambda: self.start_parse(tree)).pack(side="left")
        tk.Button(controls, text="跳过选中目录", command=lambda: self.toggle_skip(tree), bg=self.theme["panel"], fg=self.theme["text"], bd=0, padx=18, pady=10).pack(side="left", padx=12)
        tk.Button(controls, text="添加自定义目录", command=self.add_custom_path, bg=self.theme["panel"], fg=self.theme["text"], bd=0, padx=18, pady=10).pack(side="left", padx=12)

    def toggle_skip(self, tree):
        for iid in tree.selection():
            index = int(iid)
            self.sources[index].skipped = not self.sources[index].skipped
            values = list(tree.item(iid, "values"))
            values[-1] = "已跳过" if self.sources[index].skipped else "待确认"
            tree.item(iid, values=values)

    def page_progress(self):
        self.header("Analysis", "正在解析本地数据", "每个文件独立处理，单个损坏文件不会中断整个扫描。")
        self.progress_label = tk.Label(self.page, text="准备中…", bg=self.theme["bg"], fg=self.theme["text"], font=("Segoe UI", 13))
        self.progress_label.pack(anchor="w", padx=42, pady=(30, 10))
        self.progress = ttk.Progressbar(self.page, mode="indeterminate", length=700)
        self.progress.pack(anchor="w", padx=42, pady=8)
        self.progress.start(12)
        self.error_text = tk.Text(self.page, height=12, bg=self.theme["panel"], fg=self.theme["muted"], bd=0, padx=15, pady=15)
        self.error_text.pack(fill="both", expand=True, padx=42, pady=22)
        self.error_text.insert("end", "扫描日志\n")
        self.error_text.configure(state="disabled")

    def page_overview(self):
        self.header("Report", "总览报告", self.summary.get("headline", "先完成一次扫描，再查看报告"))
        body = tk.Frame(self.page, bg=self.theme["bg"])
        body.pack(fill="both", expand=True, padx=42)
        metrics = [("使用过的 Agent", self.summary.get("agent_count", 0), self.theme["cyan"]), ("总对话数", self.summary.get("conversation_count", 0), self.theme["purple"]), ("总 Token", f"{self.summary.get('total_tokens', 0):,}", self.theme["pink"]), ("活跃天数", self.summary.get("active_days", 0), self.theme["cyan"])]
        for title, value, accent in metrics:
            box = self.card(body, title, str(value), accent)
            box.configure(width=190, height=105)
            box.pack(side="left", padx=(0, 14), pady=(10, 18))
        panel = tk.Frame(self.page, bg=self.theme["panel"], padx=22, pady=20)
        panel.pack(fill="both", expand=True, padx=42, pady=(0, 28))
        tk.Label(panel, text="年度信号", bg=self.theme["panel"], fg=self.theme["cyan"], font=("Segoe UI", 12, "bold")).pack(anchor="w")
        signals = [f"最常使用的 Agent  ·  {self.summary.get('top_agent', '暂无')}", f"AI 使用人格  ·  {self.summary.get('personality', '暂无')}", f"最长连续使用  ·  {self.summary.get('longest_streak', 0)} 天", f"最活跃日期  ·  {self.summary.get('busiest_date', '暂无')}", f"深夜使用比例  ·  {self.summary.get('late_night_ratio', 0) * 100:.1f}%"]
        for signal in signals:
            tk.Label(panel, text=signal, bg=self.theme["panel"], fg=self.theme["text"], font=("Segoe UI", 12)).pack(anchor="w", pady=6)

    def page_agents(self):
        self.header("Report", "Agent 使用对比", "跨 Agent 统计来自统一会话结构。")
        self.simple_rank_page(self.summary.get("agents", {}), self.summary.get("tokens_by_agent", {}), "对话数")

    def page_topics(self):
        self.header("Report", "主题分析", "根据标题和本地正文关键词进行规则分类，不调用外部模型。")
        self.simple_rank_page(self.summary.get("topics", {}), {}, "对话数")

    def page_timeline(self):
        self.header("Report", "时间分析", "查看月度趋势、星期分布和一天中的使用时段。")
        self.simple_rank_page(self.summary.get("monthly", {}), self.summary.get("hours", {}), "对话数")

    def simple_rank_page(self, primary: dict, secondary: dict, label: str):
        panel = tk.Frame(self.page, bg=self.theme["panel"], padx=24, pady=20)
        panel.pack(fill="both", expand=True, padx=42, pady=(6, 28))
        if not primary:
            tk.Label(panel, text="暂无数据。完成扫描后这里会显示统计。", bg=self.theme["panel"], fg=self.theme["muted"], font=("Segoe UI", 12)).pack(anchor="w")
            return
        max_value = max(primary.values()) or 1
        for name, value in sorted(primary.items(), key=lambda x: x[1], reverse=True):
            row = tk.Frame(panel, bg=self.theme["panel"])
            row.pack(fill="x", pady=8)
            tk.Label(row, text=str(name), width=22, anchor="w", bg=self.theme["panel"], fg=self.theme["text"], font=("Segoe UI", 11)).pack(side="left")
            bar = tk.Frame(row, bg=self.theme["card"], height=18, width=520)
            bar.pack(side="left")
            fill = tk.Frame(bar, bg=self.theme["cyan"], height=18, width=max(10, int(520 * value / max_value)))
            fill.place(x=0, y=0)
            tk.Label(row, text=f"{value} {label}", bg=self.theme["panel"], fg=self.theme["muted"], font=("Segoe UI", 10)).pack(side="left", padx=14)
        if secondary:
            tk.Label(panel, text="辅助分布", bg=self.theme["panel"], fg=self.theme["purple"], font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(28, 8))
            tk.Label(panel, text="  ".join(f"{k}: {v}" for k, v in sorted(secondary.items(), key=lambda x: str(x[0]))), bg=self.theme["panel"], fg=self.theme["muted"], wraplength=900, justify="left").pack(anchor="w")

    def page_personality(self):
        self.header("Report", "AI 使用人格", "标签完全由本地统计结果生成。")
        panel = tk.Frame(self.page, bg=self.theme["card"], padx=32, pady=32)
        panel.pack(fill="x", padx=42, pady=20)
        tk.Label(panel, text=self.summary.get("personality", "等待扫描"), bg=self.theme["card"], fg=self.theme["pink"], font=("Segoe UI", 30, "bold")).pack(anchor="w")
        tk.Label(panel, text=self.summary.get("headline", "完成扫描后会生成规则式人格标签。"), bg=self.theme["card"], fg=self.theme["text"], font=("Segoe UI", 12), wraplength=900, justify="left").pack(anchor="w", pady=(12, 22))
        tk.Label(panel, text="年度成就", bg=self.theme["card"], fg=self.theme["cyan"], font=("Segoe UI", 12, "bold")).pack(anchor="w")
        for badge in self.summary.get("achievements", []):
            tk.Label(panel, text=f"✦  {badge}", bg=self.theme["card"], fg=self.theme["text"], font=("Segoe UI", 11)).pack(anchor="w", pady=4)

    def page_share(self):
        self.header("Export", "分享卡片", "生成 9:16 PNG 长图。卡片只包含聚合统计。")
        panel = tk.Frame(self.page, bg=self.theme["panel"], padx=26, pady=24)
        panel.pack(fill="x", padx=42, pady=18)
        tk.Label(panel, text="主题", bg=self.theme["panel"], fg=self.theme["muted"], font=("Segoe UI", 10)).pack(side="left")
        ttk.Combobox(panel, textvariable=self.theme_name, values=list(THEMES), state="readonly", width=14).pack(side="left", padx=10)
        self.primary_button(panel, "导出 PNG", self.export_card).pack(side="left", padx=10)
        self.share_result = tk.Label(self.page, text="", bg=self.theme["bg"], fg=self.theme["cyan"], font=("Segoe UI", 11))
        self.share_result.pack(anchor="w", padx=42, pady=10)

    def page_settings(self):
        self.header("Settings", "设置与隐私", "所有开关都只影响本地扫描行为。")
        panel = tk.Frame(self.page, bg=self.theme["panel"], padx=24, pady=24)
        panel.pack(fill="x", padx=42, pady=14)
        settings = [("网络访问", "默认关闭。程序不会上传对话内容。"), ("敏感路径过滤", "已开启。跳过密码、Cookie、Token、密钥和凭证路径。"), ("增量扫描", "已开启。只解析新增或发生变化的文件。"), ("原始文件", "只读访问，不修改原始对话文件。")]
        for title, desc in settings:
            row = tk.Frame(panel, bg=self.theme["panel"])
            row.pack(fill="x", pady=9)
            tk.Label(row, text="●", bg=self.theme["panel"], fg=self.theme["cyan"], font=("Segoe UI", 12)).pack(side="left")
            tk.Label(row, text=title, width=18, anchor="w", bg=self.theme["panel"], fg=self.theme["text"], font=("Segoe UI", 11, "bold")).pack(side="left")
            tk.Label(row, text=desc, bg=self.theme["panel"], fg=self.theme["muted"], font=("Segoe UI", 10)).pack(side="left")

    def start_discovery(self):
        self.show_page("progress")
        self.progress_label.configure(text="正在发现本地 Agent 目录…")
        threading.Thread(target=self._discover_worker, daemon=True).start()

    def _discover_worker(self):
        scanner = DiscoveryScanner()
        sources = scanner.discover(progress=lambda message: self.events.put(("log", message)))
        self.events.put(("discovered", sources))

    def add_custom_path(self):
        path = filedialog.askdirectory(title="选择要扫描的 Agent 工作区")
        if path:
            self.sources.extend(DiscoveryScanner(custom_paths=[path]).discover())
            self.show_page("discovery")

    def start_parse(self, tree):
        selected = []
        for index, source in enumerate(self.sources):
            if source.skipped:
                continue
            item = tree.item(str(index))
            if item and item.get("values"):
                selected.append(source)
        if not selected:
            messagebox.showinfo("没有目录", "请至少选择一个目录。")
            return
        self.show_page("progress")
        threading.Thread(target=self._parse_worker, args=(selected,), daemon=True).start()

    def _parse_worker(self, sources):
        adapters = default_adapters()
        total = sum(len(s.files or []) for s in sources)
        done = 0
        errors = []
        for source in sources:
            for filename in source.files or []:
                path = Path(filename)
                done += 1
                self.events.put(("log", f"[{done}/{total}] {path.name}"))
                if not self.db.is_changed(str(path)):
                    continue
                adapter = next((a for a in adapters if a.can_handle(path)), None)
                if adapter is None:
                    reason = f"已识别为 {source.agent_name}，格式待适配" if source.agent_name != "Other / Generic" else "无适配器"
                    errors.append(f"{path}: {reason}")
                    self.db.record_scan(str(path), "unparsed", reason)
                    continue
                result = adapter.parse(path)
                if result.conversations:
                    for row in result.conversations:
                        if row.source_agent == "Other / Generic" and source.agent_name != "Other / Generic":
                            row.source_agent = source.agent_name
                    self.db.upsert(result.conversations)
                    self.db.record_scan(str(path), "parsed")
                else:
                    errors.append(f"{path}: {result.error}")
                    self.db.record_scan(str(path), result.status, result.error)
        self.events.put(("parsed", errors))

    def load_sample(self):
        sample_dir = Path(__file__).with_name("sample_data")
        files = [sample_dir / "chatgpt_sample.json", sample_dir / "generic_sessions.jsonl"]
        source = DiscoveredSource("Sample Agents", str(sample_dir), len(files), len(files), "2026-03-21", files=[str(f) for f in files])
        self.show_page("progress")
        threading.Thread(target=self._parse_worker, args=([source],), daemon=True).start()

    def export_card(self):
        if not self.summary:
            messagebox.showinfo("暂无报告", "请先扫描或加载模拟数据。")
            return
        target = filedialog.asksaveasfilename(title="导出 Agent Wrapped 分享卡片", defaultextension=".png", filetypes=[("PNG 图片", "*.png")], initialfile="agent_wrapped_share.png")
        if target:
            try:
                export_share_card(self.summary, target, self.theme_name.get())
                self.share_result.configure(text=f"已导出到 {target}")
            except RuntimeError as exc:
                messagebox.showerror("导出失败", str(exc))

    def _poll_events(self):
        try:
            while True:
                event, payload = self.events.get_nowait()
                if event == "log" and hasattr(self, "error_text"):
                    self.error_text.configure(state="normal")
                    self.error_text.insert("end", payload + "\n")
                    self.error_text.see("end")
                    self.error_text.configure(state="disabled")
                    if hasattr(self, "progress_label"):
                        self.progress_label.configure(text=payload)
                elif event == "discovered":
                    self.sources = payload
                    self.show_page("discovery")
                elif event == "parsed":
                    if hasattr(self, "progress"):
                        self.progress.stop()
                    self.summary = build_report(self.db.all_conversations())
                    self.show_page("overview")
                    if payload:
                        messagebox.showwarning("部分文件待适配", "部分文件已跳过，详情可在扫描日志查看。\n" + "\n".join(payload[:5]))
        except queue.Empty:
            pass
        self.after(100, self._poll_events)


if __name__ == "__main__":
    app = AgentWrappedApp()
    app.mainloop()
