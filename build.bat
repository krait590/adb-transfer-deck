@echo off
chcp 65001 >nul
title 打包 ADB 传输台
cd /d "%~dp0"
setlocal enabledelayedexpansion

echo ==========================================
echo   打包 ADB 传输台（单文件 exe）
echo ==========================================
echo.

:: ---------- 找 Python ----------
set "PY="
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if not defined PY (
  echo [错误] 未找到 Python
  pause
  exit /b 1
)

"%PY%" -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
  echo 正在安装 PyInstaller...
  "%PY%" -m pip install pyinstaller
)

:: ---------- 找 platform-tools ----------
set "PT="
if defined ANDROID_HOME if exist "%ANDROID_HOME%\platform-tools\adb.exe" set "PT=%ANDROID_HOME%\platform-tools"
if not defined PT if defined ANDROID_SDK_ROOT if exist "%ANDROID_SDK_ROOT%\platform-tools\adb.exe" set "PT=%ANDROID_SDK_ROOT%\platform-tools"
if not defined PT if exist "%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe" set "PT=%LOCALAPPDATA%\Android\Sdk\platform-tools"

if defined PT goto :havept
for /f "delims=" %%i in ('where adb.exe 2^>nul') do (
  if not defined PT set "PT=%%~dpi"
)

:havept
if not defined PT (
  echo.
  echo [错误] 没找到 Android platform-tools（需要里面的 adb.exe）
  echo.
  echo 下载地址：
  echo   https://dl.google.com/android/repository/platform-tools-latest-windows.zip
  echo 解压后把路径设成环境变量 ANDROID_HOME，或把 platform-tools 放进本目录再重试。
  echo.
  pause
  exit /b 1
)
if "%PT:~-1%"=="\" set "PT=%PT:~0,-1%"
echo 使用 platform-tools: %PT%
echo.

:: ---------- 收集 adb ----------
if not exist "vendor\platform-tools" mkdir "vendor\platform-tools"
copy /y "%PT%\adb.exe" "vendor\platform-tools\" >nul || goto :copyfail
copy /y "%PT%\AdbWinApi.dll" "vendor\platform-tools\" >nul
copy /y "%PT%\AdbWinUsbApi.dll" "vendor\platform-tools\" >nul
goto :build

:copyfail
echo [错误] 复制 adb 失败，检查路径：%PT%
pause
exit /b 1

:build
echo 正在打包...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name ADB-Transfer-Deck ^
  --icon "assets\app.ico" ^
  --add-data "index.html;." ^
  --add-binary "vendor\platform-tools\adb.exe;platform-tools" ^
  --add-binary "vendor\platform-tools\AdbWinApi.dll;platform-tools" ^
  --add-binary "vendor\platform-tools\AdbWinUsbApi.dll;platform-tools" ^
  --exclude-module PySide6 --exclude-module PySide2 --exclude-module PyQt5 --exclude-module PyQt6 ^
  --exclude-module shiboken6 --exclude-module numpy --exclude-module pandas --exclude-module matplotlib ^
  --exclude-module PIL --exclude-module tkinter --exclude-module scipy ^
  app.py

if errorlevel 1 (
  echo.
  echo [失败] 打包出错，看上面的日志
  pause
  exit /b 1
)

echo.
echo 完成： dist\ADB-Transfer-Deck.exe
echo.
pause
