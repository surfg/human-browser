@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\bootstrap.ps1" %*
if errorlevel 1 (
  echo.
  echo Human Browser setup failed. See the message above and try again.
  pause
  exit /b 1
)
endlocal
