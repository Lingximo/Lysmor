param(
    [switch]$Apply,
    [switch]$IncludeDeps,
    [switch]$IncludeRawBuild,
    [switch]$IncludeOldBackups
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Reg = "HKCU:\Software\Lysmor"
$Installed = $null
try { $Installed = (Get-ItemProperty -Path $Reg -Name InstallPath -ErrorAction Stop).InstallPath } catch {}
if (-not $Installed) { $Installed = Join-Path $env:ProgramData "Lysmor" }

# 安全闸门：找不到已安装的 Lysmor.exe 时，绝不清理构建/安装备份。
if (-not (Test-Path (Join-Path $Installed "Lysmor.exe"))) {
    Write-Host "停止：没有找到已安装的 Lysmor.exe（$Installed）。" -ForegroundColor Red
    Write-Host "为避免清理后无法启动，本次不删除任何东西。"
    exit 1
}
$Packages = @(Get-ChildItem (Join-Path $Root "dist") -Filter "Lysmor-Desktop-*.zip" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
if (-not $Packages) {
    Write-Host "停止：dist 里没有安装包（Lysmor-Desktop-*.zip）。" -ForegroundColor Red
    Write-Host "保留原始构建和依赖，避免无法重新打包。"
    exit 1
}

function Get-SizeMB([string]$Path) {
    if (-not (Test-Path $Path)) { return 0 }
    $sum = (Get-ChildItem $Path -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
    if (-not $sum) { return 0 }
    return [math]::Round($sum / 1MB, 1)
}

$Targets = @()
$Targets += [pscustomobject]@{
    Name = "PyInstaller 中间目录"; Path = Join-Path $Root "build"; SizeMB = Get-SizeMB (Join-Path $Root "build");
    Delete = $true; Why = "只用于构建，运行/安装不依赖"
}
$Targets += [pscustomobject]@{
    Name = "PyInstaller spec"; Path = Join-Path $Root "Lysmor.spec"; SizeMB = Get-SizeMB (Join-Path $Root "Lysmor.spec");
    Delete = $true; Why = "构建中间文件"
}
if ($IncludeRawBuild) {
    $Targets += [pscustomobject]@{
        Name = "原始构建目录 dist\\Lysmor"; Path = Join-Path $Root "dist\Lysmor"; SizeMB = Get-SizeMB (Join-Path $Root "dist\Lysmor");
        Delete = $true; Why = "安装包已存在，保留 zip 即可"
    }
}
if ($IncludeDeps) {
    $Targets += [pscustomobject]@{
        Name = "本地构建依赖 .deps"; Path = Join-Path $Root ".deps"; SizeMB = Get-SizeMB (Join-Path $Root ".deps");
        Delete = $true; Why = "仅重建时需要，安装后的应用不依赖"
    }
}
$Targets += [pscustomobject]@{
    Name = "Python 缓存"; Path = Join-Path $Root "__pycache__"; SizeMB = Get-SizeMB (Join-Path $Root "__pycache__");
    Delete = $true; Why = "可再生成的缓存"
}
if ($IncludeOldBackups) {
    $backups = @(Get-ChildItem $env:ProgramData -Directory -Filter "Lysmor.bak-*" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -Skip 1)
    foreach ($b in $backups) {
        $Targets += [pscustomobject]@{
            Name = "旧程序备份 $($b.Name)"; Path = $b.FullName; SizeMB = Get-SizeMB $b.FullName;
            Delete = $true; Why = "保留最新一份备份，其余旧版本可删"
        }
    }
}

Write-Host ""
Write-Host "清理检查（默认 dry-run，不会删除）" -ForegroundColor Cyan
Write-Host "已安装：$Installed"
Write-Host "安装包：$($Packages[0].FullName)"
Write-Host ""
$total = 0
foreach ($t in $Targets) {
    $mark = if (Test-Path $t.Path) { "[可清理]" } else { "[不存在]" }
    if (Test-Path $t.Path) { $total += $t.SizeMB }
    Write-Host ("{0} {1}  {2} MB  {3}" -f $mark, $t.Name, $t.SizeMB, $t.Path)
    Write-Host ("        原因：{0}" -f $t.Why) -ForegroundColor DarkGray
}
Write-Host ""
Write-Host ("预计可释放：{0} MB" -f [math]::Round($total, 1)) -ForegroundColor Yellow
Write-Host "不会删除：已安装程序、安装包 zip、源码、账号/密码/Key/鱼鱼数据。" -ForegroundColor Green

if (-not $Apply) {
    Write-Host ""
    Write-Host "这是 dry-run。确认无误后运行：.\tools\clean.ps1 -Apply [-IncludeDeps] [-IncludeRawBuild] [-IncludeOldBackups]"
    exit 0
}

# 真正删除前再次验证安装和安装包。
if (-not (Test-Path (Join-Path $Installed "Lysmor.exe"))) { throw "安装程序消失，取消清理" }
if (-not (Test-Path $Packages[0].FullName)) { throw "安装包消失，取消清理" }

foreach ($t in $Targets) {
    if (-not (Test-Path $t.Path)) { continue }
    Write-Host "删除：$($t.Path)" -ForegroundColor Yellow
    Remove-Item -LiteralPath $t.Path -Recurse -Force
}
Write-Host "清理完成。" -ForegroundColor Green
