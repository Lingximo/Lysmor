@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Lysmor.ps1" %*
if errorlevel 1 pause
endlocal
