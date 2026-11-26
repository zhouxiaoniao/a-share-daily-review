@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

echo ==================================================
echo   A股每日复盘 Skill - Windows 环境一键初始化
echo ==================================================
echo.

cd /d "%~dp0"

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [错误] 未检测到 Python，请先安装 Python 3.9 以上版本并勾选 Add Python to PATH。
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/3] 正在创建独立虚拟环境 .venv ...
    python -m venv .venv
    if !errorlevel! neq 0 (
        echo [错误] 创建虚拟环境失败，请检查 Python 安装是否完整。
        pause
        exit /b 1
    )
) else (
    echo [1/3] 检测到已有虚拟环境 .venv，跳过创建。
)

echo [2/3] 正在升级 pip 并安装依赖包（优先清华镜像，超时自动切换官方源）...
.venv\Scripts\python.exe -m pip install --upgrade pip --default-timeout=15 -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv\Scripts\python.exe -m pip install -r requirements.txt --default-timeout=15 -i https://pypi.tuna.tsinghua.edu.cn/simple

if %errorlevel% neq 0 (
    echo [警告] 镜像安装超时，自动切换默认官方源重试...
    .venv\Scripts\python.exe -m pip install -r requirements.txt --default-timeout=30
)

echo [3/3] 正在校验核心模块导入...
.venv\Scripts\python.exe -c "import akshare, pandas, requests; print('环境校验通过！')"

if %errorlevel% neq 0 (
    echo [错误] 依赖安装不完整，请检查网络或代理设置后重试。
    pause
    exit /b 1
)

echo.
echo ==================================================
echo   环境安装成功！
echo   建议现在执行一次历史缓存初始化（约1-3分钟）：
echo   .venv\Scripts\python.exe scripts\main.py --backfill
echo ==================================================
pause
