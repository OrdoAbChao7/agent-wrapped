# Agent Wrapped

Agent Wrapped 是一个本地运行、隐私优先的多 Agent 使用记录分析工具与中文 4:5 年度分享卡片生成器。

![Agent Wrapped 三套四联预览](artifacts/share_cards/deck_gflow/gflow_deck_series_contact_sheet.png)

当前核心流程：

`本地自动发现 Agent 数据 -> 内容签名识别 -> 安全只读流式解析 -> 增量保存到本地 SQLite -> 本地时区统计与会话分析 -> 导出 JSON / CSV / Markdown / 4 套 × 4 页（16 张）中文分享卡片`

> 说明：默认一次导出 **4 套风格 × 4 页 = 16 张**手机全屏 `9:16`（`1080×1920`）中文年度卡片（`Editorial` 瑞士印艺典藏、`Receipt` 复古热敏票据、`BentoLight` 极简瓷光工作台、`Terminal` 极客终端命令行），附带每套四联长图、16 张总览图与独立离线交互网页。核心数据解析与增量索引保持 100% 纯本地离线运行。

## 30 秒开箱即用（4 种最简方式）

支持 **Windows / macOS / Linux**（需要 Python 3.11+ 或 `uv`）。

### 方式 1：作为 Agent Skill 安装，一句话直接生成（最省心）

本仓库内置标准 Agent Skill（[skills/agent-wrapped/SKILL.md](skills/agent-wrapped/SKILL.md)），支持 **Claude Code / Codex / Cursor / Antigravity / OpenCode** 等主流 Agent。安装后无需手动下载仓库或记命令：

```bash
# 使用 skills CLI 一键安装（支持 Claude Code / Cursor / Codex / Antigravity 等）
npx skills add OrdoAbChao7/agent-wrapped
```

> 也可以直接把 [skills/agent-wrapped/SKILL.md](skills/agent-wrapped/SKILL.md) 复制到 `~/.claude/skills/agent-wrapped/SKILL.md` 或 `~/.agents/skills/agent-wrapped/SKILL.md`。

安装完成后，在任意对话里直接对你的 Agent 说：
- **「帮我生成我的 Agent Wrapped 年度报告和分享卡片」**
- **「统计我最近 30 天各 Agent 的 Token 和工具调用情况」**

Agent 会自动通过 `uvx` 零克隆执行本地只读扫描、导出 4 套 × 4 页（16 张）中文 4:5 卡片，并基于脱敏统计为你生成一份年度总结。

### 方式 2：零克隆，一行命令直接生成报告与 16 张中文卡片

装过 [uv](https://docs.astral.sh/uv/) 的电脑，**不需要 `git clone`**，直接复制这一行就能跑：

```bash
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped
```

> 自动发现本机 Agent 日志 → 确认目录 → 只读增量扫描 → 输出统计 → 自动导出 JSON / CSV / Markdown + 4 套 × 4 页（16 张）中文分享卡片到 `./agent-wrapped-output` 并打开文件夹。

想直接开桌面图形界面：

```bash
uvx --from git+https://github.com/OrdoAbChao7/agent-wrapped agent-wrapped-gui
```

### 方式 3：下载代码，双击启动（不用敲命令）

下载并解压仓库（或 `git clone https://github.com/OrdoAbChao7/agent-wrapped.git`）后：
- **Windows**：直接双击 [start.bat](start.bat)
- **macOS**：直接双击 [start.command](start.command)（Linux 可运行 `bash start.command`）

首次运行会自动创建独立虚拟环境并装好依赖，按一下回车即可开始扫描出卡。

### 方式 4：开发者命令行模式（`uv` 或 `pip`）

```bash
uv sync
uv run python cli.py wrap                      # 一键全流程（默认）
uv run python cli.py doctor                    # 1 秒环境自检
uv run python cli.py discover                  # 仅预览发现的目录
uv run python cli.py probe <未知文件或目录>      # 脱敏结构嗅探（不输出正文）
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

运行测试：

```bash
pytest -q
```

## 工作原理与统计口径说明

### 1. 五步纯本地流水线

```text
[1. 安全目录发现] -> [2. 内容签名识别] -> [3. 只读流式解析] -> [4. SQLite 增量索引] -> [5. 本地聚合与三档离线出卡]
```

1. **安全目录发现（Discovery & Privacy Guard）**
   - 默认仅扫描各已支持 Agent 的已知本地数据目录（或用户通过 `--path` / 环境变量显式补充的目录），**绝不遍历整个用户主目录**。
   - 在读取任何文件内容前，先通过路径与文件类型规则跳过 `.ssh`、浏览器 Cookie/缓存、密码管理器、符号链接，以及包含 `token` / `secret` / `credential` / `password` / `private_key` 的敏感文件。
2. **内容签名识别（Content-First Detection）**
   - 不凭文件夹名字盲猜平台，而是结合文件头魔数、只读 SQLite 表结构（如 `cursorDiskKV`、`session/message/part`）、JSON/JSONL 顶层结构与事件类型计算匹配置信度。
   - 无法确认格式的文件会被安全标记为 `unparsed` 并记录原因，绝不伪造解析结果，也不阻塞其他文件。
3. **只读流式解析与 Token 真值口径（Read-Only Streaming Parse）**
   - 所有原始日志与数据库严格以**只读方式**打开（SQLite 使用 `mode=ro` + `PRAGMA query_only=ON`，JSONL 使用流式逐行解析并对损坏行容错）。
   - **Token 统计优先级**：优先提取日志中的**原生精确 Token**（拆分记录 `input_tokens`、`cached_input_tokens`、`cache_creation_tokens`、`output_tokens`、`reasoning_tokens`，并按响应/消息事件去重，避免重复累加或子代理/分叉覆写）；仅当某平台原生记录完全缺失 Token 字段时，才降级为本地确定性估算并标记 `accuracy_level=estimated`。
4. **增量 SQLite 索引（Incremental Local Index）**
   - 扫描状态表 `scan_state` 记录每个源文件的 `file_size`、`mtime`、`sha256` 与 `parser_version`：未变化文件直接跳过，内容变更后原子更新，已删除文件标记为失效，同一 `session_id` 幂等去重，重复执行或中断续扫都不会产生重复记录。
5. **本地时区聚合与三档离线出卡（Local-Timezone Analytics & Rendering）**
   - 将所有 UTC/ISO 时间戳统一转换为**本机时区**后再聚合日历热力图、24 小时专注峰值、黄金 3 小时窗口、最晚守夜时刻与连续打卡天数。
   - 卡片渲染采用**纯本地离线 HTML + CSS + SVG 引擎**（零外链、零云端请求）：优先复用本机已安装的 Edge/Chrome（Playwright → 浏览器无头 CLI，2× 超采样缩放至 `1080×1920` `9:16` 手机全屏比例），在无浏览器环境的纯终端服务器上自动无感回退到内置 Pillow 渲染器。

### 2. 为什么可能和 API 账单 / 代理网关统计不一致？

如果你的本机还部署了本地代理网关（如 Magpie / LiteLLM / CC-Switch）或直接对照官方 API 账单，两边数字出现差异属于**统计口径不同**，主要来自以下 4 点：

- **仅统计当前磁盘仍留存的完整会话文件**：如果旧对话曾被你手动清理、被客户端按保留策略自动清除、重装/迁移目录丢失，或分布在另一台电脑上，这些已不在当前扫描目录中的历史会话不会被计入。*若硬盘上仍有历史备份目录或旧设备日志，可通过 `agent-wrapped wrap --path <备份目录>` 增量合并。*
- **会话级日志 vs 网关级请求流量**：网关账本记录的是所有经过代理的逐条 HTTP 推理请求（包含已删除会话、重试流量、纯脚本/第三方工具调用以及未写入本地会话文件的流量）；而 `agent-wrapped` 解析的是各 Agent 客户端落盘的完整会话记录，因此能进一步还原**会话轮次、工具调用链、最深单次对话、项目分布与协作主题**。
- **待适配平台不会虚报**：标记为「待适配」的平台（如当前暂未开放解析的 `Gemini CLI`）会安全跳过记为 `0`，确保所有已展示数字都有真实日志可溯源。
- **算力节省金额为参考估算**：卡片中展示的「缓存省算力费」是根据本机精确缓存命中 Token 按主流模型公开均价折算的参考值，实际花费以你的订阅套餐或服务商账单为准。

## 当前支持范围（以真实测试验证为准）

### 已支持数据源

1. **Claude Code** (`adapters/claude_code.py`)：流式解析 `~/.claude/projects/**/*.jsonl`（含 `subagents/agent-*.jsonl` 独立子代理归档与分叉会话防覆写保护），支持 `custom-title`、原生 Token 用量（含缓存读写与推理 Token）、工具调用与结果匹配、损坏 JSONL 行容错。
2. **Codex CLI** (`adapters/codex_cli.py`)：流式解析 `~/.codex/sessions` 与 `~/.codex/archived_sessions` 下的 rollout `.jsonl` / `.jsonl.zst`，保留首条 `session_meta` 线程 ID 与续接分段 `_<uuid>` 避免子代理/分叉覆写，支持 `response_item`、`function_call` / `custom_tool_call`、`token_count` / `token_usage_record` 去重统计。
3. **Cursor** (`adapters/cursor.py`)：严格只读模式 (`mode=ro`) 读取 `globalStorage/state.vscdb` (`cursorDiskKV`: `composerData`/`bubbleId`) 与 `workspaceStorage/*/state.vscdb` (`ItemTable` + `workspace.json`)，解析消息、Token 用量与 `toolFormerData` 工具调用。
4. **GitHub Copilot** (`adapters/copilot.py`)：解析 VS Code `workspaceStorage/*/chatSessions/*.json` 与增量日志 `.jsonl`（关联 `workspace.json`），并支持严格只读解析 Copilot CLI 的 `~/.copilot/session-store.db`（`sessions` / `turns` / `assistant_usage_events`）。
5. **OpenCode** (`adapters/opencode.py`)：严格只读模式 (`mode=ro`, `PRAGMA query_only=ON`) 读取 `OPENCODE_DATA_DIR` / `XDG_DATA_HOME/opencode` / `~/.local/share/opencode` 下的 `opencode.db`（`session` / `message` / `part`），提取文本、工具调用与原生精确 Token。
6. **Antigravity** (`adapters/antigravity.py`)：流式只读解析 `~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl`（跳过 `transcript_full.jsonl` 避免重复），提取 `USER_INPUT`、`PLANNER_RESPONSE`、模型名、精确 Token（含缓存命中）与 `tool_calls`。
7. **Pi Agent** (`adapters/pi_agent.py`)：流式只读解析 `~/.pi/agent/sessions/**/*.jsonl`（及 `PI_CODING_AGENT_DIR`），提取会话、模型切换、工具调用/结果与原生精确 Token（含缓存读取与推理 Token）。
8. **自建 Agent / Harness 标准协议** (`adapters/standard_jsonl.py`, `agent-wrapped/v1`)：支持任何自建 Agent 或 Harness 按统一 JSONL 契约写入 `~/.agent-wrapped/logs/*.jsonl`（或 `AGENT_WRAPPED_LOGS_DIR` / `--path`），零改代码即可以 0.99 置信度被准确识别、统计与出卡。
9. **ChatGPT 官方导出** (`adapters/chatgpt.py`)：支持导入官方导出的 `conversations.json` 与 `.zip` 压缩包（内存只读解压，不落盘，支持 `mapping` 树顺序还原）。

### 待适配数据源（安全跳过，不伪造解析）

- **Gemini CLI** (`adapters/gemini_cli.py`)：待基于真实本地样本确认格式后开放解析，当前会安全记录为 `unparsed`。
- **Windsurf / Cline / Roo Code / Kimi / 豆包 / 通义千问 / DeepSeek** (`adapters/placeholders.py`)：保留独立适配器入口与目录发现提示，未适配文件记录为待适配，不阻断其他文件扫描。

## 统一数据模型与增量索引

本地 SQLite (`agent_wrapped.db`) 保存事件级表结构：

- `scan_state`：`source_file`, `file_size`, `mtime`, `sha256`, `adapter_name`, `parser_version`, `last_scanned_at`, `status`, `error_message`, `is_active`
- `sessions`：`session_id`, `source_agent`, `title`, `project_name`, `project_path`, `source_file`, `created_at`, `updated_at`, `model`, `parser_version`, `parse_status`, `parse_error`
- `messages`：`session_id`, `sequence`, `role`, `content`, `timestamp`, `model`
- `usages`：`session_id`, `message_id`, `input_tokens`, `output_tokens`, `cached_input_tokens`, `cache_creation_tokens`, `reasoning_tokens`, `total_tokens`, `accuracy_level`
- `tool_calls`：`session_id`, `timestamp`, `tool_name`, `input_summary`, `output_summary`, `success`
- `conversations`：保留聚合报表兼容表

增量扫描策略：未变化文件跳过解析；内容变化后原子更新；已删除文件标记为失效；中断后可继续执行且不产生重复记录。

## 隐私与安全边界

- 所有原始 Agent 文件与数据库均以**只读**方式访问。
- 网络默认关闭，运行时不上传任何会话内容，不调用外部大模型 API。
- 通过路径和文件类型过滤（不读取文件内容判断凭证），自动跳过 `.ssh`、浏览器 Cookie/缓存目录、密码管理器目录、符号链接，以及文件名/路径包含 `token`、`secret`、`credential`、`password`、`private_key` 等敏感标记的文件。
- 默认只扫描已确认的 Agent 数据目录，不扫描整个用户主目录，并在界面中展示本次扫描目录与排除目录。

## 自建 Agent / Harness 接入协议（`agent-wrapped/v1`）

任何自建 Agent 或 Harness 框架只需将 JSONL 日志写入 `~/.agent-wrapped/logs/*.jsonl`（或通过 `AGENT_WRAPPED_LOGS_DIR` / `--path` 指定），即可零改代码被准确识别：

```jsonl
{"schema":"agent-wrapped/v1","type":"session","agent":"MyHarness","session_id":"s1","title":"Build","project_path":"/repo","model":"gpt-5","timestamp":"2026-08-01T10:00:00Z"}
{"schema":"agent-wrapped/v1","type":"turn","session_id":"s1","role":"user","content":"Fix bug","timestamp":"2026-08-01T10:00:01Z"}
{"schema":"agent-wrapped/v1","type":"turn","session_id":"s1","role":"assistant","content":"Done","usage":{"input_tokens":1200,"cached_input_tokens":800,"output_tokens":150,"reasoning_tokens":20,"total_tokens":2150},"tool_calls":[{"tool_name":"shell","success":true}],"timestamp":"2026-08-01T10:00:03Z"}
```

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
