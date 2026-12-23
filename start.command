#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "========================================================"
echo "  Agent Wrapped - 本地多 Agent 使用分析与中文卡片生成"
echo "  纯本地只读 · 零云端上传 · 开箱即用"
echo "========================================================"
echo ""
echo "  [1] 一键扫描并生成年度报告与 12 张中文卡片（推荐，默认）"
echo "  [2] 打开桌面图形界面（GUI）"
echo "  [3] 仅预览本机已发现的 Agent 目录"
echo ""
read -r -p "请选择模式 [1/2/3，直接回车默认 1]: " MODE || MODE="1"
MODE="${MODE:-1}"

run_with() {
  if [ "$MODE" = "2" ]; then
    "$@" app.py
  elif [ "$MODE" = "3" ]; then
    "$@" cli.py discover
  else
    "$@" cli.py wrap
  fi
}

if command -v uv >/dev/null 2>&1; then
  echo ""
  echo "[自动环境] 检测到 uv，正在同步依赖..."
  uv sync --quiet
  run_with uv run python
  exit 0
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo ""
  echo "[提示] 未检测到 python3 或 uv，请先安装其一："
  echo "  - 推荐安装 uv:    curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "  - 或安装 Python:  https://www.python.org/downloads/"
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo ""
  echo "[首次运行] 正在自动创建独立虚拟环境 .venv 并安装依赖..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip --quiet
  .venv/bin/python -m pip install -e . --quiet
fi

run_with .venv/bin/python
