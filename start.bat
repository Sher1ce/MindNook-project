@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ==========================================
echo              AI-learner v1.0
echo ==========================================
echo.

REM ---------- 1. Python ----------
where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 没找到 python，请先安装 Python 3.11+ 并勾选 Add to PATH
    pause & exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] 创建虚拟环境 .venv ...
    python -m venv .venv
    if errorlevel 1 ( echo [错误] 创建虚拟环境失败 & pause & exit /b 1 )
) else (
    echo [1/4] 虚拟环境已存在
)

REM ---------- 2. 依赖 ----------
".venv\Scripts\python.exe" -c "import fastapi" >nul 2>nul
if errorlevel 1 (
    echo [2/4] 安装 Python 依赖（首次较慢，请耐心等待）...
    ".venv\Scripts\python.exe" -m pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
    ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [警告] 镜像安装失败，改用默认源重试...
        ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
        if errorlevel 1 ( echo [错误] 依赖安装失败 & pause & exit /b 1 )
    )
) else (
    echo [2/4] 依赖已就绪
)

REM ---------- 2.5 可选：语义检索 ----------
".venv\Scripts\python.exe" -c "import fastembed" >nul 2>nul
if errorlevel 1 (
    echo [可选] 安装语义检索依赖 fastembed（约 50MB，失败不影响关键词检索）...
    ".venv\Scripts\python.exe" -m pip install fastembed -i https://pypi.tuna.tsinghua.edu.cn/simple
)

REM ---------- 3. 前端 ----------
if not exist "frontend\dist\index.html" (
    echo [3/4] 构建前端（首次较慢）...
    set "NPM="
    for /f "delims=" %%i in ('where npm.cmd 2^>nul') do if not defined NPM set "NPM=%%i"
    if not defined NPM if exist "%ProgramFiles%\nodejs\npm.cmd" set "NPM=%ProgramFiles%\nodejs\npm.cmd"
    if not defined NPM if exist "%ProgramFiles(x86)%\nodejs\npm.cmd" set "NPM=%ProgramFiles(x86)%\nodejs\npm.cmd"
    if not defined NPM (
        echo [错误] 没找到 npm，请安装 Node.js LTS：https://nodejs.org
        echo        装完重新双击本文件即可
        pause & exit /b 1
    )
    pushd frontend
    if not exist "node_modules" (
        call "!NPM!" install --registry=https://registry.npmmirror.com
        if errorlevel 1 ( echo [警告] 镜像失败，改用默认源 & call "!NPM!" install )
    )
    call "!NPM!" run build
    if errorlevel 1 ( popd & echo [错误] 前端构建失败 & pause & exit /b 1 )
    popd
) else (
    echo [3/4] 前端已构建
)

REM ---------- 4. 配置 ----------
if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo.
    echo [提示] 已生成 .env，请用记事本打开，填入 DEEPSEEK_API_KEY 后保存
    echo.
    notepad ".env"
)

REM ---------- 5. 启动 ----------
echo [4/4] 启动服务： http://127.0.0.1:8000
echo        按 Ctrl+C 停止
echo.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

pause
