# Agent Wrapped

Agent Wrapped 是一个本地运行的 AI Agent 使用分析工具。它会发现本机常见的对话、会话和日志目录，经过用户确认后解析为统一数据，生成跨 Agent 年度报告与 9:16 分享长图。

## 快速开始

需要 Python 3.11 或更高版本。Windows 用户可以双击 start.bat，或在终端执行：

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    .venv\Scripts\python app.py

macOS/Linux：

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python app.py

程序启动后点击“开始扫描”，在发现结果页确认目录。所有解析、统计和图片导出都在本地完成。

## 支持范围

首版包含 ChatGPT JSON、通用 JSON/JSONL、Markdown、TXT、SQLite 的安全解析器，并为 Claude、Gemini、Cursor、Windsurf、Cline、Roo Code、GitHub Copilot、OpenCode、Kimi、豆包、通义千问和 DeepSeek 保留独立适配器入口。格式无法确认的文件会进入待适配列表，不会阻断其他文件。

## 隐私边界

- 不上传对话内容，不调用外部大模型 API。
- 不读取浏览器 Cookie、密码、API Key、Token、SSH 密钥或账户凭证。
- 不修改原始文件。扫描索引保存在本地 agent_wrapped.db。
- 网络默认关闭。
- 分享卡片默认只包含聚合统计，不包含正文、路径、用户名、邮箱或私人标题。

## 目录

discovery 负责跨平台发现与文件过滤。adapters 负责插件式解析。storage 保存扫描索引和统一会话。analysis 负责统计、主题、人格和成就。reports 负责报告数据与 PNG 导出。ui 负责 Tkinter 界面。

## 打包

安装 PyInstaller 后可执行：

    pyinstaller --noconfirm --onefile --windowed --name AgentWrapped app.py

打包前请保留 sample_data 方便演示与验收。

## 分享卡片视觉

分享卡片采用 1080×1920 的 9:16 长图布局，包含 AI 生成的 Aurora、Cyber、Nebula 三套背景，并叠加本地绘制的粒子、轨道环、数据网格、发光曲线、Agent 环形图、月度趋势、主题频谱和成就徽章。图片合成完全离线完成。

应用内导出会使用当前选择的主题。卡片采用 Wrapped 年度报告常见的编辑型节奏，把一个英雄数据放在首屏，再用三项关键指标、月度信号、Agent 横向条和主题标签完成信息收束。需要一次生成三套主题时，可以调用：

    from reports.batch_share_cards import export_all_themes
    export_all_themes(report, "artifacts/share_cards")

背景素材位于 `assets/`。即使素材被移除，渲染器仍会回退到本地程序化粒子背景。
