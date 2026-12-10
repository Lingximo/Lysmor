param(
    [string]$Version = "0.8.8",
    [string]$FullStack = ""
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Built = Join-Path $Root "dist\Lysmor"
if (-not (Test-Path (Join-Path $Built "Lysmor.exe"))) {
    throw "找不到构建产物 $Built\Lysmor.exe，请先运行 build.ps1。"
}

$Package = Join-Path $Root "dist\Lysmor-Desktop-$Version"
$Zip = "$Package.zip"
Remove-Item $Package -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $Zip -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path "$Package\app" -Force | Out-Null

Copy-Item (Join-Path $Built "*") "$Package\app" -Recurse -Force

# fish_runtime is shipped next to the desktop app and installed as app\runtime.
$RuntimeSource = Join-Path $Root "..\runtime"
if (-not (Test-Path (Join-Path $RuntimeSource "fish_runtime\supervisor.py"))) {
    throw "找不到 fish_runtime：$RuntimeSource\fish_runtime"
}
Copy-Item (Join-Path $RuntimeSource "fish_runtime") "$Package\app\runtime\fish_runtime" -Recurse -Force
if ($FullStack) {
    if (-not (Test-Path (Join-Path $FullStack "open_entry.py"))) {
        throw "FullStack missing open_entry.py: $FullStack"
    }
    Copy-Item $FullStack "$Package\app\fullstack" -Recurse -Force
    # 运行数据/缓存不进安装包：空 DB 和 __pycache__ 也不带。
    $FullStackCode = Join-Path $Package "app\fullstack\code"
    if (Test-Path (Join-Path $FullStackCode "webchat\data")) {
        Remove-Item (Join-Path $FullStackCode "webchat\data") -Recurse -Force
    }
    Get-ChildItem "$Package\app" -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem "$Package\app" -Recurse -File -Include "*.pyc", "*.db" -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue
}
foreach ($tool in @("fish_seed.py", "fish_migrate.py", "fishpack.py")) {
    $toolPath = Join-Path $RuntimeSource $tool
    if (Test-Path $toolPath) {
        Copy-Item $toolPath "$Package\app\runtime\$tool" -Force
    } else {
        throw "缺少 runtime 工具：$toolPath"
    }
}

Copy-Item "$Root\release\Install-Lysmor.ps1" $Package -Force
Copy-Item "$Root\release\Install-Lysmor.cmd" $Package -Force
Copy-Item "$Root\release\Uninstall-Lysmor.ps1" $Package -Force
Copy-Item "$Root\release\Uninstall-Lysmor.cmd" $Package -Force
Copy-Item "$Root\release\README-INSTALL.txt" $Package -Force
Copy-Item "$Root\THIRD_PARTY_NOTICES.md" $Package -Force

$ExeHash = (Get-FileHash (Join-Path $Built "Lysmor.exe") -Algorithm SHA256).Hash
$Commit = "unknown"
try { $Commit = (git -C $Root rev-parse --short HEAD 2>$null) } catch {}
$Manifest = @"
Lysmor Desktop $Version
Build commit: $Commit
Built at: $(Get-Date -Format "yyyy-MM-dd HH:mm:ss zzz")
Lysmor.exe SHA256: $ExeHash
Runtime: bundled Python 3.12 / pywebview / WebView2
Fish runtime: app\runtime\fish_runtime (generic, no private data)
Installer: Install-Lysmor.cmd (en-US ASCII install path required)
Data: local only, not included
"@
[IO.File]::WriteAllText((Join-Path $Package "RELEASE-MANIFEST.txt"), $Manifest, (New-Object System.Text.UTF8Encoding($false)))

Compress-Archive -Path "$Package\*" -DestinationPath $Zip -CompressionLevel Optimal
Write-Host "Package: $Zip" -ForegroundColor Green
Write-Host "解压后双击 Install-Lysmor.cmd；安装器会弹出目录选择框，默认 D:\Lysmor（没有 D 盘时回退 ProgramData）"













