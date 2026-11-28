@echo off
chcp 65001 >nul
title ADB 传输台（源码运行）
cd /d "%~dp0"

echo ==========================================
echo   ADB 传输台 — 源码模式
echo   改完 index.html 刷新窗口即可看到效果
echo ==========================================
echo.

set "PY="
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if not defined PY (
  where py >nul 2>nul
  if not errorlevel 1 set "PY=py"
)
if not defined PY (
  echo [错误] 未找到 Python，请先安装 Python 3.9 以上版本
  pause
  exit /b 1
)

"%PY%" app.py

echo.
echo 已退出。
pause
