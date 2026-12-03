param(
    [string]$Source = "",
    [string]$Destination = "",
    [switch]$NoLaunch
)
$ErrorActionPreference = "Stop"

if (-not $Source) { $Source = Join-Path $PSScriptRoot "app" }
if (-not (Test-Path (Join-Path $Source "Lysmor.exe"))) {
    throw "安装包缺少 app\Lysmor.exe。请重新下载完整的 Lysmor 桌面包。"
}

# 必须安装到纯 ASCII 路径：中文启动目录会触发 PyInstaller/WinError 5。
if (-not $Destination) {
    $Destination = Join-Path $env:LOCALAPPDATA "Programs\Lysmor"
}
if ($Destination -match '[^\x00-\x7F]') {
    throw "安装目录不能含中文或非 ASCII 字符：$Destination"
}

$running = Get-Process -Name "Lysmor" -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "检测到 Lysmor 正在运行，请先关闭应用再安装。" -ForegroundColor Yellow
    Write-Host "（安装器不会强制结束正在运行的应用，也不会动你的账号/记忆数据。）"
    exit 2
}

$Parent = Split-Path -Parent $Destination
New-Item -ItemType Directory -Path $Parent -Force | Out-Null

$Backup = $null
if (Test-Path $Destination) {
    $Backup = "$Destination.bak-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    Move-Item $Destination $Backup
    Write-Host "旧程序已备份到：$Backup" -ForegroundColor DarkGray
}

try {
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    Copy-Item (Join-Path $Source "*") $Destination -Recurse -Force
} catch {
    if (Test-Path $Destination) { Remove-Item $Destination -Recurse -Force -ErrorAction SilentlyContinue }
    if ($Backup -and (Test-Path $Backup)) { Move-Item $Backup $Destination }
    throw
}

$Exe = Join-Path $Destination "Lysmor.exe"
if (-not (Test-Path $Exe)) { throw "安装失败：找不到 $Exe" }

$Desktop = [Environment]::GetFolderPath("Desktop")
$Lnk = Join-Path $Desktop "Lysmor.lnk"
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($Lnk)
$s.TargetPath = $Exe
$s.Arguments = ""
$s.WorkingDirectory = $Destination
$s.IconLocation = "$Exe,0"
$s.Description = "Lysmor Desktop"
$s.Save()

Write-Host ""
Write-Host "Lysmor 已安装：" -ForegroundColor Green
Write-Host "  $Exe"
Write-Host "桌面快捷方式：$Lnk"
Write-Host ""
Write-Host "账号、密码、DeepSeek Key 和记忆数据保存在本机；安装器不会上传或删除它们。"

if (-not $NoLaunch) { Start-Process -FilePath $Lnk }
