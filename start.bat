@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ========================================================
echo   Agent Wrapped - 本地多 Agent 使用分析与中文卡片生成
echo   纯本地只读 · 零云端上传 · 开箱即用
echo ========================================================
echo.
echo   [1] 一键扫描并生成年度报告与 16 张中文卡片（推荐，默认）
echo   [2] 打开桌面图形界面（GUI）
echo   [3] 仅预览本机已发现的 Agent 目录
echo   [4] 指定自定义日志目录扫描出卡（非默认安装路径）
echo.
set "MODE=1"
set /p "MODE=请选择模式 [1/2/3/4，直接按回车默认 1]: "

set "CUSTOM_DIR="
if "%MODE%"=="4" (
    set /p "CUSTOM_DIR=请拖入或粘贴日志目录路径后按回车: "
)

where uv >nul 2>&1
if %ERRORLEVEL%==0 (
    echo.
    echo [自动环境] 检测到 uv，正在同步依赖...
    uv sync --quiet
    if errorlevel 1 goto :err
    if "%MODE%"=="2" (
        uv run python app.py
    ) else if "%MODE%"=="3" (
        uv run python cli.py discover
    ) else if "%MODE%"=="4" (
        uv run python cli.py wrap --path "%CUSTOM_DIR%"
    ) else (
        uv run python cli.py wrap
    )
    goto :done
)

set "PYCMD="
for %%P in ("py -3.13" "py -3.12" "py -3.11" "py -3" "python") do (
    if "%PYCMD%"=="" (
        %%~P -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
        if not errorlevel 1 set "PYCMD=%%~P"
    )
)
if "%PYCMD%"=="" (
    echo.
    echo [提示] 未检测到可用的 Python 3.11+ 或 uv（已自动跳过 Windows 应用商店空壳 python.exe）。
    echo 请先安装其一：
    echo   - 推荐安装 uv:    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    echo   - 或安装 Python:  https://www.python.org/downloads/
    goto :err
)

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo [首次运行] 正在自动创建独立虚拟环境 .venv 并安装依赖...
    %PYCMD% -m venv .venv
    if errorlevel 1 goto :err
    .venv\Scripts\python.exe -m pip install --upgrade pip --quiet
    .venv\Scripts\python.exe -m pip install -e . --quiet
    if errorlevel 1 goto :err
)

if "%MODE%"=="2" (
    .venv\Scripts\python.exe app.py
) else if "%MODE%"=="3" (
    .venv\Scripts\python.exe cli.py discover
) else if "%MODE%"=="4" (
    .venv\Scripts\python.exe cli.py wrap --path "%CUSTOM_DIR%"
) else (
    .venv\Scripts\python.exe cli.py wrap
)

:done
if errorlevel 1 goto :err
echo.
echo 运行完成。按任意键关闭窗口...
pause >nul
exit /b 0

:err
echo.
echo [运行中断] 请查看上方提示信息，按任意键关闭窗口...
pause >nul
exit /b 1
