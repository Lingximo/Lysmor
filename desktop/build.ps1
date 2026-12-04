param(
    [string]$Python = "",
    [switch]$Clean,
    [switch]$SkipInstall
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not $Python) {
    if (Get-Command python -ErrorAction SilentlyContinue) { $Python = "python" }
    elseif (Get-Command py -ErrorAction SilentlyContinue) { $Python = "py" }
    else { throw "Python 3.12 not found. Pass -Python <path-to-python.exe>." }
}

# Optional local dependency directory (used when pip is installed with --target).
$Deps = Join-Path $Root ".deps"
$Paths = @()
if (Test-Path $Deps) {
    $env:PYTHONPATH = $Deps + $(if ($env:PYTHONPATH) { ";" + $env:PYTHONPATH } else { "" })
    $Paths += @("--paths", $Deps)
}

if (-not $SkipInstall -and -not (Test-Path $Deps)) {
    & $Python -m pip install -r "$Root\requirements-desktop.txt"
}

if ($Clean) {
    Remove-Item "$Root\build" -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item "$Root\dist" -Recurse -Force -ErrorAction SilentlyContinue
}

& $Python -m PyInstaller `
    --noconfirm --clean --windowed `
    --name Lysmor `
    --icon "$Root\assets\icon.ico" `
    --add-data "$Root\ui;ui" `
    --add-data "$Root\..\code\hub;hub" `
    --add-data "$Root\..\services\hands;reference\hands" `
    --add-data "$Root\..\docs\REFERENCE-INTEGRATION.md;reference" `
    --add-data "$Root\backend;backend" `
    --collect-all webview `
    --collect-all pystray `
    --collect-all PIL `
    @Paths `
    "$Root\app.py"

Write-Host ""
Copy-Item (Join-Path $Root "assets\icon.ico") (Join-Path $Root "dist\Lysmor\icon.ico") -Force
Write-Host "Build output: $Root\dist\Lysmor\Lysmor.exe" -ForegroundColor Green
if ($Root -match '[^\x00-\x7F]') {
    Write-Warning "构建目录含非 ASCII 字符（例如中文）。不要直接从该目录运行 exe；请运行 install.ps1，把应用安装到纯 ASCII 路径后再启动。"
    Write-Warning "Directly running the exe from a non-ASCII path can cause WinError 5 when creating %LOCALAPPDATA%\\Lysmor."
}

