param(
    [string]$Version = "0.1.0"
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
Copy-Item "$Root\release\Install-Lysmor.ps1" $Package -Force
Copy-Item "$Root\release\Install-Lysmor.cmd" $Package -Force
Copy-Item "$Root\release\Uninstall-Lysmor.ps1" $Package -Force
Copy-Item "$Root\release\Uninstall-Lysmor.cmd" $Package -Force
Copy-Item "$Root\release\README-INSTALL.txt" $Package -Force
Copy-Item "$Root\THIRD_PARTY_NOTICES.md" $Package -Force

Compress-Archive -Path "$Package\*" -DestinationPath $Zip -CompressionLevel Optimal
Write-Host "Package: $Zip" -ForegroundColor Green
Write-Host "解压后双击 Install-Lysmor.cmd；安装器会弹出目录选择框，默认 C:\ProgramData\Lysmor"
