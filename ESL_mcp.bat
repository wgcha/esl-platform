@echo off
rem esl-platform: connect Claude Code CLI / Gemini CLI to ESL (query, create Case, run jobs). Double-click this file.
rem Runs scripts\windows\update.ps1, then the deployed current\ESL_mcp.bat. Details: docs\manual\user.md
setlocal DisableDelayedExpansion
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\update.ps1"
set "ESL_UPDATE_EXIT=%errorlevel%"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\esl_mcp_setup.ps1" -Start -UpdateExit %ESL_UPDATE_EXIT%
if errorlevel 1 (
  echo.
  echo [FAILED] Read the messages above. Log: %%LOCALAPPDATA%%\esl\logs
  pause
  exit /b 1
)
exit /b 0
