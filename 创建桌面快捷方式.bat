@echo off
chcp 65001 >nul
title 创建桌面快捷方式
cd /d "%~dp0"

set "EXE=%~dp0ADB传输台.exe"
if not exist "%EXE%" (
  if exist "%~dp0dist\ADB-Transfer-Deck.exe" set "EXE=%~dp0dist\ADB-Transfer-Deck.exe"
)
if not exist "%EXE%" (
  echo [错误] 没找到主程序 exe，请把本文件和 exe 放在同一个文件夹里。
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\ADB传输台.lnk');" ^
  "$s.TargetPath='%EXE%';" ^
  "$s.WorkingDirectory=Split-Path '%EXE%';" ^
  "$s.IconLocation='%EXE%,0';" ^
  "$s.Description='ADB 传输台 - USB 直连传文件';" ^
  "$s.Save()"

echo.
echo 已在桌面创建「ADB传输台」快捷方式。
pause
