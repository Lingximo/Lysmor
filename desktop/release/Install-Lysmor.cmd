@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-Lysmor.ps1" %*
echo.
echo 安装流程结束。可以关闭此窗口。
pause
endlocal
