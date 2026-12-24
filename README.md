# Agent Wrapped

Agent Wrapped 是一个**纯本地运行、严格只读、隐私优先**的多 Agent 使用记录分析工具与中文年度分享卡片生成器。

它可以自动发现你电脑上 Claude Code、Codex CLI、Cursor、GitHub Copilot、OpenCode、Antigravity、Pi Agent、ChatGPT 官方导出以及自建 Agent 的本地记录，在**不修改原始文件、不上传任何数据、不调用外部大模型 API**的前提下，一键生成年度统计报告与 **4 套风格 × 4 页（共 16 张）手机全屏 `9:16` 中文分享卡片**。

### 定稿分享卡片预览（4 套模板 × 4 页）

- **Editorial · 复古画报**：瑞士平面设计、套色版画、纸张肌理与朱红印章
- **Receipt · 年度小票**：防伪花纹、撕边印刷细线、条形码与纪念副券
- **BentoLight · 瓷光 Bento**：蓝色玻璃雕塑、柔和光影、半透明面板与数据圆环
- **Terminal · 极客终端**：参数化波形、深蓝黑底色、薄荷绿高光与精细边框

每套依次为 `overview`（封面总览）→ `agents`（协作分析）→ `rhythm`（活跃节律）→ `workbench`（年度画像），单张 `1080 × 1920`（`9:16`）。以下预览基于本机 2,517 次真实会话数据离线渲染生成，仅作模板视觉展示。

![四套定稿模板封面对比](artifacts/share_cards/v11_studio/overview_compare.png)

<details>
<summary><strong>展开查看全部 16 张总览与逐页四宫格对比</strong></summary>

**全部 16 张卡片总览**

![4 套风格 × 4 页全览](artifacts/share_cards/v11_studio/studio_series_contact_sheet.png)

**02 协作分析（agents）**

![协作平台与工具分析](artifacts/share_cards/v11_studio/agents_compare.png)

**03 活跃节律（rhythm）**

![活跃节律与数据可视化](artifacts/share_cards/v11_studio/rhythm_compare.png)

**04 年度收官（workbench）**

![年度成就与人物画像](artifacts/share_cards/v11_studio/workbench_compare.png)

</details>

### 最省事：复制这段话发给你的 AI Agent，直接拿到卡片图片

无需克隆仓库、不用记任何命令。把下面整段文字复制发给 **Claude Code / Codex CLI / Cursor / Antigravity** 等任意能执行命令的 AI Agent，它会自动在你电脑上扫描本地记录并导出上方同款 16 张定稿卡片（只需本机装有 `uv` 或 Python 3.11+）：

```text
请帮我生成我的 Agent Wrapped 年度报告和中文分享卡片。请直接调用官方 agent-wrapped CLI 完成，全程严格只读、离线运行：不要修改任何原始 Agent 日志或数据库，不上传数据、不调用外部大模型 API，也不要自己写脚本去解析 ~/.claude、~/.codex 等目录。优先使用 uvx 零克隆运行（要求 Python 3.11+；若默认 Python 版本过低，请加 --python 3.11；若本机没有 uv，请先参考 https://docs.astral.sh/uv/ 安装 uv，或用 pip install git+https://github.com/OrdoAbChao7/agent-wrapped 后改用 agent-wrapped 命令）：先运行 uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped doctor 和 uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped discover 做环境自检与只读目录发现，再运行 uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped wrap --yes --out ./agent-wrapped-output --no-open 一键扫描出图（如果我另外提供了自定义日志目录、旧备份或 ChatGPT 导出文件，请追加 --path <路径>；如果我指定了统计时段，请加上 --start YYYY-MM-DD 和 --end YYYY-MM-DD）。卡片必须使用项目自带的四套定稿模板（Editorial 复古画报、Receipt 年度小票、BentoLight 瓷光 Bento、Terminal 极客终端），不要修改模板的代码、版式、字体或配色，并优先使用本机 Chromium / Edge / Playwright 走 HTML 高清渲染（仅当本机完全没有浏览器环境时才接受自动回退）。完成后请确认 ./agent-wrapped-output/cards/ 目录下已生成全部 16 张 1080×1920 PNG（agent_wrapped_{editorial,receipt,bentolight,terminal}_{overview,agents,rhythm,workbench}.png），帮我打开输出文件夹，把卡片目录、总览联系表（*_series_contact_sheet.png）和离线交互网页（agent_wrapped_interactive.html）的完整路径告诉我，并用简短中文总结我的核心数据亮点。
```

---

## 30 秒开箱即用（4 种最简方式）

支持 **Windows / macOS / Linux**（需要 Python 3.11+ 或 `uv`）。

### 方式 1：作为 Agent Skill 安装，一句话直接生成（最省心）

本仓库内置标准 Agent Skill（[skills/agent-wrapped/SKILL.md](skills/agent-wrapped/SKILL.md)），兼容 **Claude Code / Codex / Cursor / Antigravity / OpenCode** 等主流 Agent。安装后无需手动克隆仓库或记命令：

```bash
npx skills add OrdoAbChao7/agent-wrapped
```

> 也可以直接把 [skills/agent-wrapped/SKILL.md](skills/agent-wrapped/SKILL.md) 复制到 `~/.claude/skills/agent-wrapped/SKILL.md` 或 `~/.agents/skills/agent-wrapped/SKILL.md`。

安装后在任意对话里直接说：
- **「帮我生成我的 Agent Wrapped 年度报告和分享卡片」**
- **「统计我最近 30 天各 Agent 的 Token 和工具调用情况」**

Agent 会自动通过 `uvx` 零克隆执行本地只读扫描、导出 16 张中文卡片，并基于脱敏汇总指标为你写一段年度复盘点评。

### 方式 2：零克隆，一行命令直接生成报告与 16 张中文卡片

装过 [uv](https://docs.astral.sh/uv/) 的电脑，**不需要 `git clone`**，直接复制这一行就能跑：

```bash
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped
```

> 自动发现本机 Agent 日志 → 确认目录 → 只读增量扫描 → 输出统计 → 自动导出 JSON / CSV / Markdown + 4 套 × 4 页（16 张）中文卡片与离线交互网页到 `./agent-wrapped-output` 并打开文件夹。

想直接开桌面图形界面：

```bash
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped-gui
```

### 方式 3：下载代码，双击启动（不用敲命令）

下载并解压仓库（或 `git clone https://github.com/OrdoAbChao7/agent-wrapped.git`）后：
- **Windows**：直接双击 [start.bat](start.bat)
- **macOS**：直接双击 [start.command](start.command)（Linux 可运行 `bash start.command`）

首次运行会自动验证可用 Python 3.11+（自动跳过 Windows 应用商店空壳 `python.exe` 与 macOS 旧版 Python 3.9）、创建独立虚拟环境并装好依赖。菜单还内置了 **`[4] 指定自定义日志目录`**，适合把数据放在非默认路径的用户。

### 方式 4：开发者命令行模式（`uv` 或 `pip`）

```bash
uv sync
uv run python cli.py wrap                      # 一键全流程（默认）
uv run python cli.py doctor                    # 1 秒环境自检（Python/依赖/字体/权限）
uv run python cli.py discover                  # 仅预览本机发现的目录（不读正文）
uv run python cli.py probe <未知文件或目录>      # 脱敏结构嗅探（只输出键名/表名，不输出正文）
uv run python cli.py eval                      # 四维迁移与识别准确率评测
uv run python app.py                           # 启动桌面 GUI
```

无 `uv` 时使用标准 `venv + pip`：

```bash
python -m venv .venv
# Windows: .venv\Scripts\python -m pip install -e ".[dev]" && .venv\Scripts\python cli.py wrap
# macOS/Linux: .venv/bin/python -m pip install -e ".[dev]" && .venv/bin/python cli.py wrap
```

> 提示：Linux 下如需中文卡片清晰渲染建议安装 `sudo apt install fonts-noto-cjk`；如需桌面界面建议安装 `sudo apt install python3-tk`。也可将自定义中文字体放入 `assets/fonts/` 目录，程序会自动优先加载。

---

## 这个项目是怎么工作的？

Agent Wrapped 的核心理念是：**像编译器一样把各家异构的本地 Agent 日志，无损归约到同一套事件模型，再完全离线渲染成可分享的年度报告。**

### 1. 五步纯本地流水线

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

#### Step 1：受控目录发现与隐私闸门（Discovery & Privacy Guard）
- **绝不遍历整个用户主目录或磁盘根目录**：默认只检查各已支持 Agent 的标准本地目录（同时兼容 Windows / macOS / Linux XDG 与环境变量覆写），或由用户通过 `--path` 显式指定的目录。
- **读取内容前先做路径层拦截**：跳过 `.ssh`、`.aws`、浏览器 Cookie/缓存、密码管理器（1Password/Bitwarden 等）、符号链接逃逸，以及含敏感词（`password`、`credential`、`secret`、`api_key`、`private_key`、`.env`、`oauth_token`、`accessToken` 等）的密钥文件。
- **不误杀正常开发目录**：采用词边界/驼峰敏感词检测，并对 Claude Code（`projects/<编码路径>`）与 Pi Agent（`sessions/--<编码路径>--`）的编码项目目录名做安全放行，避免你项目名里带 `tokenizer`、`token-counter` 或 `cookiecutter` 时被误跳过。

#### Step 2：内容签名识别（Content-First Detection）
- **即使你改了文件夹名字或把备份挪到别的盘，依然能识别**：识别器不依赖文件夹名字，而是检查真实内容签名：
  - SQLite 文件：校验 `SQLite format 3` 文件头，并以只读模式检查表结构（如 Cursor 的 `cursorDiskKV`/`ItemTable`、OpenCode 的 `session/message/part`、Copilot CLI 的 `sessions/turns/assistant_usage_events`）。
  - JSONL / `.jsonl.zst` / JSON / ZIP 文件：检查结构字段与事件类型组合并计算置信度；**即使首行超过 32KB**（如超长系统提示词、大段代码 Diff 或 Copilot `kind: 0` 初始快照），也会自动安全流式续读（上限 2MB），不会因预览截断而漏识别。
- **零误报原则**：普通配置文件、加密非明文库（如无法读取的私有二进制）或未登记格式会被安全记为 `unparsed`，绝不硬猜或伪造数据，也不影响其他文件扫描。

#### Step 3：严格只读流式解析与 Token 真值口径（Read-Only Streaming Parse）
- **对正在运行中的客户端零干扰**：
  - 所有 SQLite 数据库统一以 `mode=ro` + `PRAGMA query_only=ON` 打开；若此时 Cursor / OpenCode / Copilot CLI 正在运行并持有 WAL 写锁，自动回退到 `mode=ro&immutable=1` 读取快照，绝不创建 `-wal`/`-shm` 或触发 `database is locked`。
  - 所有 JSONL 逐行流式解析，单行 JSON 损坏时自动跳过并标记为 `partial`，整份会话仍可完整挽救。
- **防子代理与分叉覆写**：
  - Claude Code 独立归档 `subagents/agent-*.jsonl` 并在分叉 UUID 文件中保护父会话不被覆盖；
  - Codex CLI 优先取首条 `session_meta.payload.id` 并保留续接分段 `_<uuid>`；
  - Antigravity 自动跳过 `transcript_full.jsonl` 避免双倍计入，搬迁到外部目录的 `transcript.jsonl` 也会按上级目录生成独立会话 ID。
- **Token 统计口径**：优先提取日志原生精确字段（分别记录 `input_tokens`、`cached_input_tokens`、`cache_creation_tokens`、`output_tokens`、`reasoning_tokens`，并按响应/消息去重）；仅当某来源确实不包含原生用量时，才降级为本地确定性估算并标注 `accuracy_level=estimated`。

#### Step 4：增量 SQLite 索引（Incremental Local Index）
- 扫描结果写入本机独立 SQLite（源码目录外运行时自动保存在系统用户数据目录，如 `%LOCALAPPDATA%\AgentWrapped\agent_wrapped.db` / `~/Library/Application Support/AgentWrapped/agent_wrapped.db` / `~/.local/share/agent-wrapped/agent_wrapped.db`，也可用 `--db` 或 `AGENT_WRAPPED_DB` 指定）。
- 通过 `scan_state` 记录每个源文件的 `file_size`、`mtime`、`sha256` 和 `parser_version`：未变化文件秒级跳过；文件追加新对话后原子更新；磁盘已删除的源文件标记为失效；同一 `session_id` 幂等去重，多线程并发或中断续扫均零重复。

#### Step 5：本地时区聚合与三档离线出卡（Local-Timezone Analytics & Rendering）
- 所有 UTC/ISO 时间戳统一转换为**你的本机时区**后再计算 24 小时专注峰值、黄金 3 小时、深夜守夜时刻、日历热力图与最长连续活跃天数。
- 卡片引擎使用 **100% 离线 HTML + CSS + SVG**（零外链、零云端字体请求）：
  1. 优先使用 Playwright（若本机已安装）；
  2. 否则自动复用系统已安装的 **Edge / Chrome 无头 CLI**，为每个任务分配隔离临时 `--user-data-dir`（不与你正在打开的浏览器冲突），**4 并发 2× 超采样**渲染至 `1080×1920`（`9:16` 手机全屏）；
  3. 在无浏览器的纯终端服务器环境下，自动无感回退到内置 **Pillow 渲染器**。

### 2. 为什么可能和 API 账单 / 代理网关统计不一致？

如果你的本机还跑了代理网关（如 LiteLLM / CC-Switch / Magpie）或对照官方 API 账单，两边数字有差异属于**统计口径不同**：

- **仅统计磁盘上仍留存的本地会话文件**：曾被手动删除、被客户端自动清理、或留在另一台电脑上的历史会话不会凭空出现。*如果硬盘上还有历史备份或旧电脑拷贝出来的日志，可用 `agent-wrapped wrap --path <备份目录>` 增量合并。*
- **会话级日志 vs 网关级请求流量**：代理网关记录的是逐条 HTTP 推理请求（含已删除会话、重试请求、脚本调用等）；`agent-wrapped` 解析的是客户端落盘的完整会话，因此能进一步还原**会话轮次、工具调用链、最深单次对话、项目分布与协作主题**。
- **待适配平台绝不虚报**：未开放解析的待适配平台安全跳过记为 `0`，确保每一个展示数字都可溯源。
- **缓存省算力费为参考估算**：按精确缓存命中 Token 与主流模型公开均价折算，实际花费以你的订阅套餐或服务商账单为准。

---

## 支持的数据源 & 自定义目录 / 环境变量速查

**如果你的 Agent 目录改过位置、用了便携版、或者把日志备份到了别的磁盘**，既可以直接传 `--path <目录>`（支持多次传入，且不要求保留原目录名），也可以通过下方环境变量自动发现：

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

### 常用自定义扫描命令示例

```bash
# 扫描你改过位置或从旧电脑拷过来的备份目录（支持多个 --path，支持排除特定子目录）
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped wrap \
  --path "/path/to/old-backup" \
  --path "/path/to/chatgpt_export.zip" \
  --exclude "/path/to/old-backup/ignore-me"

# 只统计 2026 年全年，导出到指定目录
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped wrap \
  --start 2026-01-01 --end 2026-12-31 --out ./wrapped-2026

# 只导出数据报告（JSON/CSV/Markdown），不渲染图片
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped wrap --no-cards
```

### 待适配数据源（安全跳过，不伪造解析）

- **Gemini CLI** (`adapters/gemini_cli.py`)、`Windsurf` / `Cline` / `Roo Code` / `Kimi` / `豆包` / `通义千问` / `DeepSeek` (`adapters/placeholders.py`)：发现目录时会友好提示并记为 `unparsed`，不阻断其他文件。
- 如果你有未识别的新 Agent 日志，可以运行**脱敏结构嗅探**查看结构签名（绝不打印聊天正文）：
  ```bash
  uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped probe --from-db
  # 或直接嗅探指定文件/目录
  uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped probe /path/to/unknown.jsonl
  ```

---

## 输出产物一览

运行 `wrap` 后，默认在 `./agent-wrapped-output` 下生成：

```text
agent-wrapped-output/
├── agent_wrapped_report.md               # 可直接阅读或发给 AI 做复盘的 Markdown 总结报告
├── agent_wrapped_report.json             # 完整结构化统计指标 + 会话列表（便于二次分析）
├── agent_wrapped_sessions.csv            # UTF-8 BOM 表格（Excel 打开中文不乱码）
└── cards/
    ├── agent_wrapped_interactive.html    # 离线交互式全览网页（浏览器打开即可翻看全部 16 页）
    ├── agent_wrapped_series_contact_sheet.png   # 4 套风格 × 4 页总览联系表
    ├── agent_wrapped_editorial_{overview,agents,rhythm,workbench}.png   # 瑞士印艺典藏
    ├── agent_wrapped_receipt_{overview,agents,rhythm,workbench}.png     # 复古热敏票据
    ├── agent_wrapped_bentolight_{overview,agents,rhythm,workbench}.png  # 极简瓷光工作台
    ├── agent_wrapped_terminal_{overview,agents,rhythm,workbench}.png    # 极客终端命令行
    └── agent_wrapped_{editorial,receipt,bentolight,terminal}_strip.png  # 每套四联横向长图
```

每套风格均按 **起（年度总览）→ 承（Agent 军团与模型分布）→ 转（24 小时节律与热力图）→ 合（工作台、工具链与年度人格）** 四幕叙事编排。

---

## 统一数据模型（SQLite `agent_wrapped.db`）

本地 SQLite 保存标准化事件级表结构，方便你用任意 SQL 工具做进一步分析：

- `scan_state`：`source_file`, `file_size`, `mtime`, `sha256`, `adapter_name`, `parser_version`, `last_scanned_at`, `status`, `error_message`, `is_active`
- `sessions`：`session_id`, `source_agent`, `title`, `project_name`, `project_path`, `source_file`, `created_at`, `updated_at`, `model`, `parser_version`, `parse_status`, `parse_error`
- `messages`：`session_id`, `sequence`, `role`, `content`, `timestamp`, `model`
- `usages`：`session_id`, `message_id`, `input_tokens`, `output_tokens`, `cached_input_tokens`, `cache_creation_tokens`, `reasoning_tokens`, `total_tokens`, `accuracy_level`
- `tool_calls`：`session_id`, `timestamp`, `tool_name`, `input_summary`, `output_summary`, `success`
- `conversations`：保留聚合报表兼容表

---

## 隐私与安全边界

- **严格只读**：所有原始 Agent 文件与 SQLite 数据库均以只读方式访问，不修改源文件、不产生 WAL/SHM 副作用。
- **100% 离线**：不发送任何网络请求，不上传聊天内容，不调用任何外部大模型 API，离线网页卡片也零外链。
- **路径层防误读**：绝不扫描整个 `$HOME` 或磁盘根目录；在打开文件前即拦截 `.ssh`、浏览器 Cookie/缓存、密码管理器、符号链接及凭证/密钥文件。
- **脱敏排障**：`probe` 命令只提取 JSON 顶层键名、用量键名与 SQLite 表/列名，绝不输出任何正文内容。

---

## 自建 Agent / Harness 接入协议（`agent-wrapped/v1`）

任何自建 Agent 或 Harness 框架只需将 JSONL 日志写入 `~/.agent-wrapped/logs/*.jsonl`（或通过 `AGENT_WRAPPED_LOGS_DIR` / `--path` 指定），即可零改代码以 0.99 置信度被识别、统计与出卡：

```jsonl
{"schema":"agent-wrapped/v1","type":"session","agent":"MyHarness","session_id":"s1","title":"Build","project_path":"/repo","model":"gpt-5","timestamp":"2026-08-01T10:00:00Z"}
{"schema":"agent-wrapped/v1","type":"turn","session_id":"s1","role":"user","content":"Fix bug","timestamp":"2026-08-01T10:00:01Z"}
{"schema":"agent-wrapped/v1","type":"turn","session_id":"s1","role":"assistant","content":"Done","usage":{"input_tokens":1200,"cached_input_tokens":800,"output_tokens":150,"reasoning_tokens":20,"total_tokens":2150},"tool_calls":[{"tool_name":"shell","success":true}],"timestamp":"2026-08-01T10:00:03Z"}
```

---

## 质量保障与自动化验证

本项目内置三层跨平台自动化验证，并在 GitHub Actions（`ubuntu-latest` / `macos-latest` / `windows-latest` × Python 3.11 & 3.13）上持续运行：

1. **全量单元与移植测试（51 项）**：覆盖 9 大适配器解析、子代理/分叉防覆写、>32KB 首行 JSONL、运行中 WAL 写锁 SQLite、中文/空格/特殊字符路径、全部环境变量覆写、改名备份目录与隐私边界验证（`uv run pytest -q`）。
2. **四维迁移与识别评测**：验证识别混淆矩阵（Precision=100% / Recall=100% / FPR=0%）、精确 Token 核对与并发幂等、跨平台只读隐私、6 组极端数据 24 页卡片压测（`uv run python cli.py eval`）。
3. **非 editable 真实 Wheel 打包端到端测试**：在仓库外的干净临时虚拟环境中安装真实 wheel，使用全新中文空格假 `$HOME`、空 `$HOME` 与重定位 `--path` 完整验证 `doctor` → `discover` → `wrap` → 16 张卡片产出（[evals/smoke_packaged_install.py](evals/smoke_packaged_install.py)）。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
