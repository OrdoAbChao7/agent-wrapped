# Agent Wrapped

[![Cross-Platform CI](https://github.com/OrdoAbChao7/agent-wrapped/actions/workflows/ci.yml/badge.svg)](https://github.com/OrdoAbChao7/agent-wrapped/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/downloads/)

纯本地运行、严格只读、不上传任何数据的多 Agent 使用记录分析工具，一键生成年度报告与 **4 套风格 × 4 页（共 16 张）`9:16` 中文分享卡片**。

它能自动发现本机 **Claude Code、Codex CLI、Cursor、GitHub Copilot、OpenCode、Antigravity、Pi Agent、ChatGPT 官方导出**以及**自建 Agent（`agent-wrapped/v1`）**的本地记录。全程不修改原始日志、不调用外部大模型 API。

**目录**：[分享卡片预览](#分享卡片预览) · [快速开始](#快速开始) · [常用命令](#常用命令) · [支持的数据源](#支持的数据源) · [输出产物](#输出产物) · [隐私与安全](#隐私与安全) · [工作原理](#工作原理) · [进阶参考](#进阶参考) · [开源协议](#开源协议)

## 分享卡片预览

四套定稿模板，每套按 `overview`（封面总览）→ `agents`（协作分析）→ `rhythm`（活跃节律）→ `workbench`（年度画像）四页编排，单张 `1080 × 1920`：

- **Editorial · 复古画报**：瑞士平面设计、套色版画、纸张肌理与朱红印章
- **Receipt · 年度小票**：防伪花纹、撕边印刷细线、条形码与纪念副券
- **BentoLight · 瓷光 Bento**：蓝色玻璃雕塑、柔和光影、半透明面板与数据圆环
- **Terminal · 极客终端**：参数化波形、深蓝黑底色、薄荷绿高光与精细边框

预览基于作者本机 2,539 次会话与去重台账数据离线渲染（Token 含网关 + 会话上报去重台账；CLI 纯本地日志扫描的口径会略有差异），仅作模板视觉展示。

![四套定稿模板封面对比](artifacts/share_cards/v12_blog_usage/overview_compare.png)

<details>
<summary><strong>展开查看 16 张全览与逐页四宫格对比</strong></summary>

**全部 16 张卡片总览**

![4 套风格 × 4 页全览](artifacts/share_cards/v12_blog_usage/studio_series_contact_sheet.png)

**02 协作分析（agents）**

![协作平台与工具分析](artifacts/share_cards/v12_blog_usage/agents_compare.png)

**03 活跃节律（rhythm）**

![活跃节律与数据可视化](artifacts/share_cards/v12_blog_usage/rhythm_compare.png)

**04 年度收官（workbench）**

![年度成就与人物画像](artifacts/share_cards/v12_blog_usage/workbench_compare.png)

</details>

---

## 快速开始

支持 **Windows / macOS / Linux**，需要 **Python 3.11+** 或 **[uv](https://docs.astral.sh/uv/)**。按你的习惯任选一种：

| 你的场景 | 推荐方式 | 需要什么前置条件 |
| :--- | :--- | :--- |
| 已经在用 Claude Code / Codex 等 AI Agent | [方式 1：复制提示词给 AI](#方式-1复制提示词给-ai-agent) | 什么都不用预装（AI 自动兜底环境） |
| 想长期使用、一句话触发 | [方式 2：安装 Agent Skill](#方式-2安装-agent-skill) | `npx` 或手动复制一个文件 |
| 自己敲一行命令直接跑 | [方式 3：一行命令 `uvx`（含无 `uv` 兜底）](#方式-3一行命令-uvx含无-uv-兜底) | `uv` 或 Python 3.11+ |
| 不想碰命令行 | [方式 4：下载代码双击启动](#方式-4下载代码双击启动) | 下载仓库 zip 即可 |
| 参与开发、改代码 | [开发者本地运行](#开发者本地运行) | `uv` 或 `venv + pip` |

### 方式 1：复制提示词给 AI Agent

把下面这段话**直接原样发给 Claude Code / Codex CLI / Cursor / Antigravity 等任意能执行命令的 AI Agent，Agent 就会自动准备环境并运行项目**，不需要你手动执行命令。无需克隆仓库，**也不要求预装 `uv` / `uvx` 或 `git`**——它会按优先级自动检测并在缺环境时逐级兜底：

```text
请帮我生成 Agent Wrapped 年度报告和分享卡片（全程只读，不要修改我的原始日志，不要修改卡片模板，也不要往系统全局 Python 里安装依赖）。

请按以下优先级自动检测并执行（不要因为缺 uvx 或 git 就直接报错停下）：
1. 有 uvx：直接运行
   uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped wrap --yes
2. 有 uvx 但没 git（或 git+https 拉取失败）：改用 GitHub zip 包（无需 git）
   uvx --python 3.11 --from https://github.com/OrdoAbChao7/agent-wrapped/archive/refs/heads/main.zip agent-wrapped wrap --yes
3. 没有 uv/uvx，但有 Python 3.11+（先用 python --version 或 python3 --version 确认 ≥3.11，避开 Windows 应用商店空壳 python）：
   在系统临时目录创建独立虚拟环境（不要装进全局 Python）；有 git 则 pip install git+https://github.com/OrdoAbChao7/agent-wrapped，无 git 则 pip install https://github.com/OrdoAbChao7/agent-wrapped/archive/refs/heads/main.zip；然后在虚拟环境中运行 agent-wrapped wrap --yes（Windows 可执行文件为 .venv\Scripts\agent-wrapped.exe，macOS/Linux 为 .venv/bin/agent-wrapped）。
4. 以上都不行（既没 uv 也没 Python 3.11+）：帮我安装 uv（Windows PowerShell 执行 irm https://astral.sh/uv/install.ps1 | iex；macOS/Linux 执行 curl -LsSf https://astral.sh/uv/install.sh | sh），把 uv 安装目录（%USERPROFILE%\.local\bin 或 ~/.local/bin）加入当前会话 PATH 后按第 1 步执行（加 --python 3.11 确保版本达标）。需要权限确认时直接发起请求。

完成后请打开 ./agent-wrapped-output/cards/ 文件夹，并明确告诉我：
- 16 张正式卡片的位置（editorial / receipt / bentolight / terminal 各 4 页：overview、agents、rhythm、workbench；*_strip.png 是四联长图，不计入 16 张）
- 16 张总览图的位置（agent_wrapped_share_series_contact_sheet.png）
- 数据报告的位置（./agent-wrapped-output/ 下的 agent_wrapped_report.md、agent_wrapped_report.json、agent_wrapped_sessions.csv）
```

### 方式 2：安装 Agent Skill

仓库内置标准 Agent Skill（[skills/agent-wrapped/SKILL.md](skills/agent-wrapped/SKILL.md)），兼容 Claude Code、Codex、Cursor、Antigravity、OpenCode：

```bash
npx skills add OrdoAbChao7/agent-wrapped
```

也可以手动把 [SKILL.md](skills/agent-wrapped/SKILL.md) 复制到 `~/.claude/skills/agent-wrapped/SKILL.md` 或 `~/.agents/skills/agent-wrapped/SKILL.md`。

装好后在对话里直接说：

- 「帮我生成我的 Agent Wrapped 年度报告和分享卡片」
- 「统计我最近 30 天各 Agent 的 Token 和工具调用情况」

Skill 会优先走 `uvx`，没有 `uvx` 时自动回退到临时虚拟环境 `pip` 或 GitHub zip 包，并基于脱敏汇总指标写一段年度复盘点评。

### 方式 3：一行命令 `uvx`（含无 `uv` 兜底）

已装 [uv](https://docs.astral.sh/uv/) 的电脑，**不需要 `git clone`**：

```bash
# 一键生成报告 + 16 张卡片 + 离线交互网页，输出到 ./agent-wrapped-output
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped wrap --yes

# 没有 git 时改用 GitHub zip 包拉取
uvx --python 3.11 --from https://github.com/OrdoAbChao7/agent-wrapped/archive/refs/heads/main.zip agent-wrapped wrap --yes

# 直接打开桌面图形界面（GUI）
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped-gui
```

> 默认完成后自动打开输出文件夹（加 `--no-open` 则不打开）。不带 `--yes` 在交互式终端运行时会先询问确认；不加子命令直接运行 `agent-wrapped` 等同于 `wrap`。

<details>
<summary><strong>电脑没装 uv / uvx？复制对应系统的整段脚本粘贴运行（自动逐级兜底）</strong></summary>

自动按 `uvx` → 本机 Python 3.11+ 临时虚拟环境 `pip` → 自动安装 `uv` 的顺序兜底；没有 `git` 时自动改用 GitHub zip 包，不污染全局 Python。

**🪟 Windows（PowerShell：复制整段 → 粘贴 → 回车）**

```powershell
$repoGit = "git+https://github.com/OrdoAbChao7/agent-wrapped"
$repoZip = "https://github.com/OrdoAbChao7/agent-wrapped/archive/refs/heads/main.zip"

function Invoke-WithUv {
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    if (-not (Get-Command uvx -ErrorAction SilentlyContinue)) {
        Write-Host "正在自动安装 uv（无需管理员权限）..." -ForegroundColor Yellow
        irm https://astral.sh/uv/install.ps1 | iex
    }
    uvx --python 3.11 --from $repoZip agent-wrapped wrap --yes
}

if (Get-Command uvx -ErrorAction SilentlyContinue) {
    $src = if (Get-Command git -ErrorAction SilentlyContinue) { $repoGit } else { $repoZip }
    uvx --python 3.11 --from $src agent-wrapped wrap --yes
} else {
    $py = $null
    foreach ($c in @("python", "python3", "py")) {
        if (Get-Command $c -ErrorAction SilentlyContinue) {
            & $c -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" *>$null
            if ($LASTEXITCODE -eq 0) { $py = $c; break }
        }
    }
    $done = $false
    if ($py) {
        try {
            $venv = Join-Path $env:TEMP "agent-wrapped-venv"
            & $py -m venv $venv
            if ($LASTEXITCODE -eq 0) {
                $venvPy = Join-Path $venv "Scripts\python.exe"
                $src = if (Get-Command git -ErrorAction SilentlyContinue) { $repoGit } else { $repoZip }
                & $venvPy -m pip install -U $src
                if ($LASTEXITCODE -eq 0) {
                    & (Join-Path $venv "Scripts\agent-wrapped.exe") wrap --yes
                    $done = $true
                }
            }
        } catch {}
    }
    if (-not $done) { Invoke-WithUv }
}
```

**🍎 / 🐧 macOS / Linux（终端：复制整段 → 粘贴 → 回车）**

```bash
repo_git="git+https://github.com/OrdoAbChao7/agent-wrapped"
repo_zip="https://github.com/OrdoAbChao7/agent-wrapped/archive/refs/heads/main.zip"

run_with_uv() {
    export PATH="$HOME/.local/bin:$PATH"
    if ! command -v uvx >/dev/null 2>&1; then
        echo "正在自动安装 uv..."
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.local/bin:$PATH"
    fi
    uvx --python 3.11 --from "$repo_zip" agent-wrapped wrap --yes
}

if command -v uvx >/dev/null 2>&1; then
    if command -v git >/dev/null 2>&1; then src="$repo_git"; else src="$repo_zip"; fi
    uvx --python 3.11 --from "$src" agent-wrapped wrap --yes
else
    py=""
    for c in python3 python; do
        if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
            py="$c"; break
        fi
    done
    done_flag=0
    if [ -n "$py" ]; then
        venv="${TMPDIR:-/tmp}/agent-wrapped-venv"
        if "$py" -m venv "$venv" 2>/dev/null; then
            if command -v git >/dev/null 2>&1; then src="$repo_git"; else src="$repo_zip"; fi
            if "$venv/bin/python" -m pip install -U "$src"; then
                "$venv/bin/agent-wrapped" wrap --yes && done_flag=1
            fi
        fi
    fi
    [ "$done_flag" -eq 1 ] || run_with_uv
fi
```

</details>

### 方式 4：下载代码双击启动

下载并解压仓库 zip（或 `git clone https://github.com/OrdoAbChao7/agent-wrapped.git`）后：

- **Windows**：双击 [start.bat](start.bat)
- **macOS**：双击 [start.command](start.command)（Linux 运行 `bash start.command`）

首次运行会自动找到可用的 Python 3.11+（跳过 Windows 应用商店空壳 `python.exe` 和 macOS 旧版 3.9）、创建 `.venv` 并安装依赖。菜单里可直接选 **`[2]` 图形界面** 或 **`[4]` 指定自定义日志目录**。

### 开发者本地运行

```bash
git clone https://github.com/OrdoAbChao7/agent-wrapped.git
cd agent-wrapped

# 有 uv
uv sync
uv run python cli.py wrap --yes

# 无 uv（标准 venv + pip）
python -m venv .venv
# Windows: .venv\Scripts\python -m pip install -e ".[dev]" && .venv\Scripts\python cli.py wrap --yes
# macOS/Linux: .venv/bin/python -m pip install -e ".[dev]" && .venv/bin/python cli.py wrap --yes
```

Linux 补充依赖：卡片清晰渲染建议 `sudo apt install fonts-noto-cjk`；桌面 GUI 需要 `sudo apt install python3-tk`。也可把自定义中文字体放进 `assets/fonts/` 自动优先加载。

---

## 常用命令

子命令行工具入口为 `agent-wrapped`（源码目录内对应 `python cli.py`）：

| 子命令 | 作用 |
| :--- | :--- |
| `wrap` | 一键全流程：自动发现 → 增量扫描 → 汇总统计 → 导出报告与 16 张卡片 |
| `doctor` | 1 秒环境自检（Python、依赖、字体、写入权限） |
| `discover` | 仅预览发现的本地目录（不读取会话正文） |
| `scan` | 只做增量扫描并写入本地 SQLite 索引 |
| `stats` | 查看本地索引的汇总统计 |
| `export` | 单独导出 JSON / CSV / Markdown 或重新渲染卡片 |
| `probe` | 脱敏结构嗅探未知文件（只输出键名/表名，绝不输出正文） |
| `eval` | 运行四维迁移与识别准确率评测套件 |

`wrap` 常用参数示例：

```bash
AW="uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped"

# 扫描改过位置或从旧电脑备份的目录（--path 可多次传入，--exclude 排除子目录）
$AW wrap --yes --path "/path/to/old-backup" --path "/path/to/chatgpt_export.zip" --exclude "/path/to/ignore"

# 只统计指定日期范围，输出到指定目录
$AW wrap --yes --start 2026-01-01 --end 2026-12-31 --out ./wrapped-2026

# 只导出数据报告（JSON/CSV/Markdown），不渲染图片；或跑完不弹窗打开文件夹
$AW wrap --yes --no-cards
$AW wrap --yes --no-open

# 忽略增量缓存强制重扫 / 嗅探当前索引里所有未识别文件的结构
$AW wrap --yes --force
$AW probe --from-db
```

---

## 支持的数据源

改过默认安装位置、使用便携版或备份到其他磁盘时，可用 `--path <目录或文件>`（可多次传入，不要求原目录名），或下表的环境变量：

| Agent 平台 | 默认自动发现路径 | 支持的自定义环境变量 | Token 精度 |
| :--- | :--- | :--- | :--- |
| **Claude Code** | `~/.claude/projects`、`~/.config/claude/projects` | `CLAUDE_CONFIG_DIR`（上级或直指 `projects`）、`XDG_CONFIG_HOME` | 原生精确（含缓存/推理） |
| **Codex CLI** | `~/.codex/{sessions,archived_sessions}`（含 `.jsonl.zst`） | `CODEX_HOME`（上级或直指 `sessions`）、`XDG_CONFIG_HOME` | 原生精确（含缓存/推理） |
| **Cursor** | Win `%APPDATA%/Cursor/User` · macOS `~/Library/Application Support/Cursor/User` · Linux `~/.config/Cursor/User`（含 `Cursor - Insiders`） | `CURSOR_USER_DATA_DIR`、`CURSOR_DATA_DIR`、`XDG_CONFIG_HOME` | 原生精确 / 估算回退 |
| **GitHub Copilot** | VS Code / Insiders / VSCodium / Code - OSS `workspaceStorage` & `emptyWindowChatSessions`；Copilot CLI `~/.copilot/session-store.db` | `COPILOT_HOME`、`VSCODE_USER_DATA_DIR`、`VSCODE_APPDATA`、`XDG_CONFIG_HOME` | 原生精确（CLI）/ 精确+估算（IDE） |
| **OpenCode** | `~/.local/share/opencode` · Win `%LOCALAPPDATA%/opencode` · macOS `~/Library/Application Support/opencode`（支持 `opencode*.db`） | `OPENCODE_DATA_DIR`、`XDG_DATA_HOME` | 原生精确（含缓存/推理） |
| **Antigravity** | `~/.gemini/antigravity/brain`（自动跳过 `transcript_full.jsonl`） | `ANTIGRAVITY_HOME`、`ANTIGRAVITY_DATA_DIR`、`GEMINI_HOME` | 原生精确（含缓存命中） |
| **Pi Agent** | `~/.pi/agent/sessions` | `PI_CODING_AGENT_DIR`（上级或直指 `sessions`） | 原生精确（含缓存/推理） |
| **自建 Agent / Harness** | `~/.agent-wrapped/logs/*.jsonl`（`agent-wrapped/v1` 协议） | `AGENT_WRAPPED_LOGS_DIR` | 原生精确 / 估算 |
| **ChatGPT 官方导出** | 通过 `--path` 或 GUI 导入 `conversations.json` / 官方 `.zip`（内存只读解压，不落盘） | `--path <文件或目录>` | 原生（若有）/ 本地估算 |

**待适配数据源（安全跳过，不伪造解析）**：Gemini CLI、Windsurf / Cline / Roo Code / Kimi / 豆包 / 通义千问 / DeepSeek 等尚未完成格式验证的平台，发现时会提示并记为 `unparsed`，不影响其他来源。可用 `agent-wrapped probe <文件或目录>` 或 `agent-wrapped probe --from-db` 查看脱敏结构签名。

### 为什么和 API 账单 / 代理网关统计不一致？

- **只统计磁盘上仍留存的会话文件**：被手动删除、客户端自动清理或留在另一台电脑上的会话不会凭空出现。旧备份可以用 `--path` 增量合并进来。
- **会话落盘日志 ≠ 网关 HTTP 流量**：网关记录的是逐条推理请求（含重试、脚本调用、已删会话），本地会话记录则能还原对话轮次、工具调用链、项目分布与协作主题。
- **待适配平台不虚报**：未适配平台安全记为 `0`，页面上每个数字都可溯源。
- **缓存省钱金额仅为参考估算**：按公开均价折算，实际费用以订阅套餐或服务商账单为准。

---

## 输出产物

默认输出到 `./agent-wrapped-output`（可用 `--out` 修改）：

```text
agent-wrapped-output/
├── agent_wrapped_report.md               # 可直接阅读或发给 AI 复盘的 Markdown 报告
├── agent_wrapped_report.json             # 完整结构化统计指标 + 会话列表
├── agent_wrapped_sessions.csv            # UTF-8 BOM 表格（Excel 直接打开不乱码）
└── cards/
    ├── agent_wrapped_share_interactive.html                  # 离线交互式网页（浏览器翻看全部 16 页）
    ├── agent_wrapped_share_series_contact_sheet.png          # 4 套 × 4 页总览联系表
    ├── agent_wrapped_share_editorial_{overview,agents,rhythm,workbench}.png   # Editorial · 复古画报
    ├── agent_wrapped_share_receipt_{overview,agents,rhythm,workbench}.png     # Receipt · 年度小票
    ├── agent_wrapped_share_bentolight_{overview,agents,rhythm,workbench}.png  # BentoLight · 瓷光 Bento
    ├── agent_wrapped_share_terminal_{overview,agents,rhythm,workbench}.png    # Terminal · 极客终端
    └── agent_wrapped_share_{editorial,receipt,bentolight,terminal}_strip.png  # 每套四联横向长图
```

出卡引擎 100% 离线使用 HTML + CSS + SVG（零外链、零云端字体）：优先用已装的 Playwright，其次复用系统 Edge / Chrome 无头模式（独立临时 `--user-data-dir`、4 并发 2× 超采样输出 `1080×1920`），无浏览器环境自动回退内置 Pillow 渲染器。

---

## 隐私与安全

- **严格只读**：原始日志与 SQLite 数据库均以只读方式打开，不改源文件、不产生 `-wal` / `-shm` 副作用。
- **100% 离线**：不上传聊天内容、不调用任何外部大模型 API，交互网页和卡片零外链。
- **路径层防误读**：绝不遍历整个 `$HOME` 或磁盘根目录；打开文件前先拦截 `.ssh`、`.aws`、浏览器 Cookie/缓存、密码管理器目录、符号链接逃逸，以及文件名含 `password` / `secret` / `api_key` / `.env` / `oauth_token` 等敏感词的凭证文件。敏感词按词边界与驼峰匹配，项目名里的 `tokenizer`、`cookiecutter` 不会被误杀。
- **排障脱敏**：`probe` 只输出 JSON 键名、用量字段名与 SQLite 表/列名，绝不打印正文。

---

## 工作原理

核心理念：像编译器一样，把各家异构的本地 Agent 日志归约到统一的事件模型，再完全离线聚合与出卡。

```text
  各 Agent 本地数据目录（JSONL / .jsonl.zst / SQLite / JSON / ZIP）
                                │
                                ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 1. 受控目录发现 & 隐私闸门  (discovery/scanner.py, file_filter.py) │
  │    仅扫已知目录或 --path；路径层直接拦截敏感目录、密钥文件与符号链接   │
  └─────────────────────────────┬────────────────────────────┘
                                ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 2. 内容签名识别  (adapters/registry.py)                           │
  │    按文件头魔数 / SQLite 表结构 / JSONL 字段置信度匹配，不靠盲猜目录名 │
  └─────────────────────────────┬────────────────────────────┘
                                ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 3. 严格只读流式解析  (adapters/*.py)                              │
  │    SQLite mode=ro + WAL 锁只读回退；子代理/分叉防覆写；原生 Token 去重 │
  └─────────────────────────────┬────────────────────────────┘
                                ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 4. 增量 SQLite 索引  (storage/database.py, schema.py)             │
  │    size/mtime/sha256 增量跳过；原子更新；删除文件失效标记；并发幂等    │
  └─────────────────────────────┬────────────────────────────┘
                                ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 5. 本地时区聚合 & 离线出卡  (analysis/*.py, reports/*.py)          │
  │    UTC→本机时区统计；本地 HTML+CSS+SVG 2×超采样出图（自动回退 Pillow） │
  └──────────────────────────────────────────────────────────┘
```

- **内容签名识别**：文件夹改过名、备份挪到别的盘也能识别。SQLite 校验文件头与表结构（如 Cursor `cursorDiskKV`、OpenCode `session/message/part`）；JSONL / `.jsonl.zst` / ZIP 按字段组合计算置信度，首行超过 32KB 也会流式续读（上限 2MB），不会因超长系统提示词漏识别。普通配置或未知格式记为 `unparsed`，绝不硬猜。
- **运行中的客户端零干扰**：SQLite 统一 `mode=ro` + `PRAGMA query_only=ON`，遇到 WAL 写锁回退 `immutable=1` 读快照；JSONL 逐行流式解析，单行损坏跳过并标记 `partial`。
- **防子代理与分叉覆写**：Claude Code 单独归档 `subagents/agent-*.jsonl` 并保护分叉父会话；Codex 取 `session_meta.payload.id` 并保留续接分段；Antigravity 跳过 `transcript_full.jsonl` 防双倍计入。
- **Token 真值口径**：优先取日志原生字段（`input_tokens`、`cached_input_tokens`、`cache_creation_tokens`、`output_tokens`、`reasoning_tokens`），按响应/消息去重；确实没有原生用量时才用本地确定性估算并标记 `accuracy_level=estimated`。
- **增量索引与本地时区**：按 `file_size`、`mtime`、`sha256`、`parser_version` 跳过未变文件，删除的文件标记失效，`session_id` 幂等去重；UTC 时间统一转本机时区后计算 24 小时节律、热力图与连续活跃天数。

索引数据库默认路径优先级：`--db` 指定 → 环境变量 `AGENT_WRAPPED_DB` → 源码目录已有可写的 `agent_wrapped.db` → 系统用户数据目录（Windows `%LOCALAPPDATA%\AgentWrapped\agent_wrapped.db`、macOS `~/Library/Application Support/AgentWrapped/agent_wrapped.db`、Linux `~/.local/share/agent-wrapped/agent_wrapped.db`）。

---

## 进阶参考

<details>
<summary><strong>本地 SQLite 表结构（可用任意 SQL 工具直接查询）</strong></summary>

| 表名 | 主要字段 |
| :--- | :--- |
| `scan_state` | `source_file`, `file_size`, `mtime`, `sha256`, `adapter_name`, `parser_version`, `last_scanned_at`, `status`, `error_message`, `is_active` |
| `sessions` | `session_id`, `source_agent`, `title`, `project_name`, `project_path`, `source_file`, `created_at`, `updated_at`, `model`, `parser_version`, `parse_status`, `parse_error` |
| `messages` | `session_id`, `sequence`, `role`, `content`, `timestamp`, `model` |
| `usages` | `session_id`, `message_id`, `input_tokens`, `output_tokens`, `cached_input_tokens`, `cache_creation_tokens`, `reasoning_tokens`, `total_tokens`, `accuracy_level` |
| `tool_calls` | `session_id`, `timestamp`, `tool_name`, `input_summary`, `output_summary`, `success` |
| `conversations` | 聚合报表兼容表 |

</details>

### 自建 Agent / Harness 接入协议（`agent-wrapped/v1`）

自建 Agent 只需把 JSONL 日志写入 `~/.agent-wrapped/logs/*.jsonl`（或通过 `AGENT_WRAPPED_LOGS_DIR` / `--path` 指定），即可零改代码以 `0.99` 置信度被识别、统计与出卡：

```jsonl
{"schema":"agent-wrapped/v1","type":"session","agent":"MyHarness","session_id":"s1","title":"Build","project_path":"/repo","model":"gpt-5","timestamp":"2026-08-01T10:00:00Z"}
{"schema":"agent-wrapped/v1","type":"turn","session_id":"s1","role":"user","content":"Fix bug","timestamp":"2026-08-01T10:00:01Z"}
{"schema":"agent-wrapped/v1","type":"turn","session_id":"s1","role":"assistant","content":"Done","usage":{"input_tokens":1200,"cached_input_tokens":800,"output_tokens":150,"reasoning_tokens":20,"total_tokens":2150},"tool_calls":[{"tool_name":"shell","success":true}],"timestamp":"2026-08-01T10:00:03Z"}
```

### 质量保障

项目在 GitHub Actions 上持续跑 `ubuntu-latest` / `macos-latest` / `windows-latest` × Python 3.11 & 3.13 矩阵测试，包含三层验证：

1. **单元与移植测试（55 项）**：覆盖 9 大适配器解析、子代理/分叉防覆写、>32KB 首行 JSONL、运行中 WAL 写锁 SQLite、中文/空格/特殊字符路径、全部环境变量覆写与隐私边界（`pytest -q`）。
2. **四维迁移与识别评测**：识别混淆矩阵（Precision=100% / Recall=100% / FPR=0%）、精确 Token 核对与并发幂等、跨平台只读隐私、6 组极端数据卡片压测（`python cli.py eval`）。
3. **真实 Wheel 打包冒烟测试**：在仓库外的干净临时虚拟环境安装 wheel，用全新中文空格 `$HOME`、空 `$HOME` 与重定位 `--path` 验证 `doctor` → `discover` → `wrap` → 16 张卡片产出（[evals/smoke_packaged_install.py](evals/smoke_packaged_install.py)）。

---

## 开源协议

基于 [MIT License](LICENSE) 开源。
