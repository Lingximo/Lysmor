param(
    [string]$Python = "",
    [switch]$Clean
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not $Python) {
    if (Get-Command python -ErrorAction SilentlyContinue) { $Python = "python" }
    elseif (Get-Command py -ErrorAction SilentlyContinue) { $Python = "py" }
    else { throw "Python not found. Pass -Python <python.exe>." }
}

$Deps = Join-Path $Root ".deps"
$Paths = @()
if (Test-Path $Deps) {
    $env:PYTHONPATH = $Deps + $(if ($env:PYTHONPATH) { ";" + $env:PYTHONPATH } else { "" })
    $Paths += @("--paths", $Deps)
}

if ($Clean) {
    Remove-Item (Join-Path $Root "build-test") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $Root "dist\LysmorTest.exe") -Force -ErrorAction SilentlyContinue
}

& $Python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name LysmorTest `
    --icon "$Root\assets\icon.ico" `
    --add-data "$Root\ui;ui" `
    --add-data "$Root\backend;backend" `
    --collect-all webview `
    --distpath "$Root\dist" `
    --workpath "$Root\build-test" `
    --specpath "$Root\build-test" `
    @Paths `
    "$Root\test_entry.py"

Write-Host ""
Write-Host "Test exe: $Root\dist\LysmorTest.exe" -ForegroundColor Green
Write-Host "Data dir: %LOCALAPPDATA%\LysmorTest"
