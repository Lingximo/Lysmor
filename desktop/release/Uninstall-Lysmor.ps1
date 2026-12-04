param(
    [switch]$RemoveData,
    [switch]$Yes
)
$ErrorActionPreference = "Stop"

$Reg = "HKCU:\Software\Lysmor"
$Install = $null
try {
    $Install = (Get-ItemProperty -Path $Reg -Name "InstallPath" -ErrorAction Stop).InstallPath
} catch {
    $Install = $null
}
if (-not $Install) { $Install = if (Test-Path "D:\") { "D:\Lysmor" } else { Join-Path $env:ProgramData "Lysmor" } }
$Data = if (Test-Path (Join-Path $Install "portable.txt")) { Join-Path $Install "data" } else { Join-Path $env:LOCALAPPDATA "Lysmor" }
$Lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Lysmor.lnk"

$running = Get-Process -Name "Lysmor" -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "Lysmor 正在运行，请先退出应用再卸载。" -ForegroundColor Yellow
    exit 2
}

if (-not $Yes) {
    Write-Host "将卸载程序目录：$Install"
    Write-Host "将删除桌面快捷方式：$Lnk"
    if ($RemoveData) {
        Write-Host "警告：还会删除本机账号/DeepSeek Key/记忆数据目录：$Data" -ForegroundColor Red
    } else {
        Write-Host "本机账号/DeepSeek Key/记忆数据会保留：$Data" -ForegroundColor Yellow
    }
    $answer = Read-Host "确认继续？输入 YES"
    if ($answer -ne "YES") { Write-Host "已取消。"; exit 0 }
}

if (Test-Path $Lnk) { Remove-Item $Lnk -Force }
if (Test-Path $Install) {
    if (-not (Test-Path (Join-Path $Install "Lysmor.exe"))) {
        Write-Host "拒绝删除陌生目录（未找到 Lysmor.exe）：$Install" -ForegroundColor Red
        exit 1
    }
    if ($RemoveData -or -not (Test-Path (Join-Path $Install "portable.txt")) -or -not (Test-Path $Data)) {
    Remove-Item $Install -Recurse -Force
} else {
    # 便携版不删 data；只移除程序文件，账号/日志/内置 Hub 数据保留。
    Get-ChildItem $Install -Force | Where-Object { $_.Name -ne "data" } | Remove-Item -Recurse -Force
}
}
if ($RemoveData -and (Test-Path $Data)) {
    Remove-Item $Data -Recurse -Force
}
Remove-Item $Reg -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "Lysmor 已卸载。" -ForegroundColor Green
if (-not $RemoveData) {
    Write-Host "账号/Key/数据保留在：$Data"
    Write-Host "如确认不再使用，可手动删除该目录。"
}
