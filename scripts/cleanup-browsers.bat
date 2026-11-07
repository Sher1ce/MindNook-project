@echo off
REM 截图/无头浏览器用完后统一清理，避免残留进程吃内存（每次截图脚本结束必须调用）
taskkill /F /IM msedge.exe >nul 2>&1
taskkill /F /IM chrome.exe >nul 2>&1
taskkill /F /IM headless_shell.exe >nul 2>&1
echo browsers cleaned
