param(
    [string]$Source = "",
    [switch]$Launch
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Source) { $Source = Join-Path $Root "dist\Lysmor" }
if (-not (Test-Path (Join-Path $Source "Lysmor.exe"))) {
    throw "Lysmor.exe not found in $Source. Run build.ps1 first."
}

# 关键：安装目录必须是纯 ASCII 路径。
# 中文启动路径下 PyInstaller 产物创建 %LOCALAPPDATA%\Lysmor 会 WinError 5。
$Dest = Join-Path $env:LOCALAPPDATA "Programs\Lysmor"
$Lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Lysmor.lnk"

Remove-Item $Dest -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $Dest -Force | Out-Null
Copy-Item (Join-Path $Source "*") $Dest -Recurse -Force

$Exe = Join-Path $Dest "Lysmor.exe"
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($Lnk)
$s.TargetPath = $Exe
$s.Arguments = ""
$s.WorkingDirectory = $Dest
$s.IconLocation = "$Exe,0"
$s.Description = "Lysmor Desktop"
$s.Save()

Write-Host "Installed: $Exe" -ForegroundColor Green
Write-Host "Shortcut : $Lnk" -ForegroundColor Green
if ($Launch) { Start-Process -FilePath $Lnk }
