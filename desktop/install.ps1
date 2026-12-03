param(
    [string]$Destination = "",
    [switch]$NoPrompt,
    [switch]$NoLaunch
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Built = Join-Path $Root "dist\Lysmor"
if (-not (Test-Path (Join-Path $Built "Lysmor.exe"))) {
    throw "找不到构建产物 $Built\Lysmor.exe，请先运行 build.ps1。"
}

$installArgs = @{
    Source = $Built
}
if ($Destination) { $installArgs.Destination = $Destination }
if ($NoPrompt) { $installArgs.NoPrompt = $true }
if ($NoLaunch) { $installArgs.NoLaunch = $true }

& (Join-Path $Root "release\Install-Lysmor.ps1") @installArgs
exit $LASTEXITCODE
