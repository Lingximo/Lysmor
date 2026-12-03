param(
    [string]$Version = "0.1.0",
    [switch]$NoLaunch
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Built = Join-Path $Root "dist\Lysmor"
if (-not (Test-Path (Join-Path $Built "Lysmor.exe"))) {
    throw "找不到构建产物 $Built\Lysmor.exe，请先运行 build.ps1。"
}

# 开发时也复用 release 安装器，避免维护两套“先删后拷”的逻辑。
& (Join-Path $Root "release\Install-Lysmor.ps1") `
    -Source $Built `
    -Destination (Join-Path $env:ProgramData "Lysmor") `
    -NoLaunch:$NoLaunch
exit $LASTEXITCODE
