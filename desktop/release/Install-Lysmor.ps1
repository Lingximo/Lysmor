param(
    [string]$Source = "",
    [string]$Destination = "",
    [switch]$NoPrompt,
    [switch]$NoLaunch
)
$ErrorActionPreference = "Stop"

function Test-AsciiPath([string]$Path) {
    return ($Path -notmatch '[^\x00-\x7F]')
}

function Select-InstallPath([string]$Default) {
    Add-Type -AssemblyName System.Windows.Forms | Out-Null
    while ($true) {
        $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
        $dlg.Description = "选择 Lysmor 安装目录（路径必须为纯英文/ASCII）"
        $dlg.SelectedPath = $Default
        $dlg.ShowNewFolderButton = $true
        $result = $dlg.ShowDialog()
        if ($result -ne [System.Windows.Forms.DialogResult]::OK) {
            return $null
        }
        $picked = $dlg.SelectedPath
        if (-not (Test-AsciiPath $picked)) {
            [System.Windows.Forms.MessageBox]::Show(
                "这个路径包含中文或非 ASCII 字符。" + [Environment]::NewLine +
                "请换一个纯英文路径，例如 C:\ProgramData\Lysmor。",
                "Lysmor 安装", "OK", "Warning") | Out-Null
            continue
        }
        return $picked
    }
}

if (-not $Source) { $Source = Join-Path $PSScriptRoot "app" }
$Source = [IO.Path]::GetFullPath($Source)
if (-not (Test-Path (Join-Path $Source "Lysmor.exe"))) {
    Write-Host "安装失败：安装包缺少 app\Lysmor.exe。" -ForegroundColor Red
    exit 1
}

# WebView2 是桌面窗口的硬依赖；缺失时界面无法显示，先明确处理。
$Pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
$WebView2 = @(
    $(if ($Pf86) { Join-Path $Pf86 "Microsoft\EdgeWebView\Application" }),
    $(if ($env:ProgramFiles) { Join-Path $env:ProgramFiles "Microsoft\EdgeWebView\Application" }),
    $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "Microsoft\EdgeWebView\Application" })
) | Where-Object { $_ -and (Test-Path $_) }
if (-not $WebView2) {
    Write-Host "缺少 Microsoft Edge WebView2 Runtime。" -ForegroundColor Yellow
    Write-Host "没有它，Lysmor 的桌面窗口无法显示。"
    Write-Host "官方下载：https://developer.microsoft.com/microsoft-edge/webview2/"
    if ($NoPrompt) {
        Write-Host "安装继续；请安装 WebView2 后再启动 Lysmor。" -ForegroundColor Yellow
    } else {
        $go = Read-Host "是否现在打开官方下载页？(Y/N)"
        if ($go -match '^[Yy]') { Start-Process "https://developer.microsoft.com/microsoft-edge/webview2/" }
        $continue = Read-Host "仍然继续安装？(Y/N)"
        if ($continue -notmatch '^[Yy]') { exit 1 }
    }
}

$DefaultDestination = if (Test-Path "D:\") { "D:\Lysmor" } else { Join-Path $env:ProgramData "Lysmor" }
if (-not $Destination) {
    if ($NoPrompt) {
        $Destination = $DefaultDestination
    } else {
        Write-Host "Lysmor 安装目录选择" -ForegroundColor Cyan
        Write-Host "默认：$DefaultDestination"
        Write-Host "会弹出文件夹选择框；也可以关闭对话框取消安装。"
        $picked = Select-InstallPath $DefaultDestination
        if (-not $picked) {
            Write-Host "已取消安装。"
            exit 0
        }
        $Destination = $picked
    }
}
$Destination = [IO.Path]::GetFullPath($Destination)

# 关键：exe 启动路径必须是纯 ASCII，否则创建本机数据目录会 WinError 5。
if (-not (Test-AsciiPath $Destination)) {
    Write-Host "安装失败：安装目录不能含中文或非 ASCII 字符。" -ForegroundColor Red
    Write-Host "请重新运行安装器，选择一个纯英文路径。"
    exit 1
}
if ([IO.Path]::GetPathRoot($Destination) -eq $Destination) {
    Write-Host "安装失败：不能直接安装到驱动器根目录。" -ForegroundColor Red
    exit 1
}
if ($Destination -eq $Source -or $Destination.StartsWith($Source + [IO.Path]::DirectorySeparatorChar)) {
    Write-Host "安装失败：安装目录不能是安装包目录本身或其子目录。" -ForegroundColor Red
    exit 1
}

$running = Get-Process -Name "Lysmor" -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "检测到 Lysmor 正在运行，请先关闭应用再安装。" -ForegroundColor Yellow
    Write-Host "安装器不会强制结束应用，也不会动账号/记忆数据。"
    exit 2
}

if (Test-Path $Destination) {
    $existing = Get-Item $Destination -Force
    if (-not $existing.PSIsContainer) {
        Write-Host "安装失败：目标路径已存在且不是目录：$Destination" -ForegroundColor Red
        exit 1
    }
    if ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        Write-Host "安装失败：目标路径是符号链接/目录联接，拒绝覆盖。" -ForegroundColor Red
        exit 1
    }
    $existingItems = @(Get-ChildItem $Destination -Force -ErrorAction SilentlyContinue)
    $isLysmorInstall = Test-Path (Join-Path $Destination "Lysmor.exe")
    $knownNames = @("Lysmor.exe", "icon.ico", "portable.txt", "data", "_internal")
    $isRecoverable = $true
    foreach ($item in $existingItems) {
        if ($knownNames -notcontains $item.Name) { $isRecoverable = $false; break }
    }
    if (-not $isLysmorInstall -and $existingItems.Count -gt 0 -and -not $isRecoverable) {
        Write-Host "安装失败：目标目录已存在，且里面有其他文件。" -ForegroundColor Red
        Write-Host "为安全起见，安装器不会覆盖陌生目录：$Destination" -ForegroundColor Yellow
        Write-Host "请选择一个新的、空的文件夹（或已有 Lysmor 的文件夹）。"
        exit 1
    }
}

$Parent = Split-Path -Parent $Destination
if (-not (Test-Path $Parent)) { New-Item -ItemType Directory -Path $Parent -Force | Out-Null }
$Probe = Join-Path $Parent (".lysmor-write-test-" + [Guid]::NewGuid().ToString("N"))
try {
    New-Item -ItemType File -Path $Probe -Force | Out-Null
    Remove-Item $Probe -Force
} catch {
    Write-Host "安装失败：没有权限写入 $Parent。" -ForegroundColor Red
    Write-Host "请改用有写权限的目录，或以管理员身份重新安装。"
    exit 1
} finally {
    Remove-Item $Probe -Force -ErrorAction SilentlyContinue
}

$Backup = $null
$DataStaging = $null
if (Test-Path $Destination) {
    # 便携版数据在安装目录的 data 下；升级时先移出，再随新程序放回。
    if (Test-Path (Join-Path $Destination "data")) {
        $DataStaging = "$Destination.data-" + (Get-Date -Format "yyyyMMdd-HHmmss") + "-" + [Guid]::NewGuid().ToString("N").Substring(0,6)
        Move-Item (Join-Path $Destination "data") $DataStaging
        Write-Host "旧数据暂存到：$DataStaging" -ForegroundColor DarkGray
    }
    $Backup = "$Destination.bak-" + (Get-Date -Format "yyyyMMdd-HHmmss") + "-" + [Guid]::NewGuid().ToString("N").Substring(0,6)
    Move-Item $Destination $Backup
    Write-Host "旧程序已备份到：$Backup" -ForegroundColor DarkGray
}

function Test-FullStackHealth {
    param([string]$Dest)
    $fs = Join-Path $Dest "fullstack"
    $entry = Join-Path $fs "open_entry.py"
    $py = Join-Path $fs "python\python.exe"
    if (-not (Test-Path $entry) -or -not (Test-Path $py)) {
        return @{ ok = $false; detail = "缺少 fullstack 或便携 Python" }
    }
    $data = Join-Path $Dest "data"
    New-Item -ItemType Directory -Path $data -Force | Out-Null
    $env:PYTHONPATH = Join-Path $fs "pylibs"
    $env:FISH_ROOT = $data
    $env:LYSMOR_DATA_DIR = $data
    $env:LYSMOR_GALLERY = Join-Path $data "art\gallery"
    $env:LYSMOR_REQUIRE_FULLSTACK = "1"
    $healthPy = Join-Path $fs "health_gate.py"
    if (-not (Test-Path $healthPy)) {
        return @{ ok = $false; detail = "缺少 health_gate.py" }
    }
    try {
        Push-Location $fs
        try { & $py $entry --no-browser 2>&1 | Out-Null } finally { Pop-Location }
        for ($i = 0; $i -lt 60; $i++) {
            Start-Sleep -Seconds 1
            & $py $healthPy 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) { return @{ ok = $true; detail = "8 个全功能服务全部在线" } }
        }
        return @{ ok = $false; detail = "60 秒内 Hub/8 服务未全部就绪" }
    } catch {
        return @{ ok = $false; detail = "全功能栈启动失败：" + $_.Exception.Message }
    } finally {
        Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*$fs*" -and $_.Name -like "python*" } | ForEach-Object {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
    }
}

try {
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    Copy-Item (Join-Path $Source "*") $Destination -Recurse -Force
    $Exe = Join-Path $Destination "Lysmor.exe"
    if (-not (Test-Path $Exe)) { throw "安装后找不到 Lysmor.exe" }

    # 便携布局：程序、账号、日志、窗口状态、内置 Hub 都在同一个文件夹。
    Set-Content -Path (Join-Path $Destination "portable.txt") -Value "Lysmor portable layout" -Encoding ASCII
    $DataDir = Join-Path $Destination "data"
    New-Item -ItemType Directory -Path $DataDir -Force | Out-Null
    if ($DataStaging -and (Test-Path $DataStaging)) {
        Copy-Item (Join-Path $DataStaging "*") $DataDir -Recurse -Force
        Remove-Item $DataStaging -Recurse -Force
        Write-Host "账号/日志/数据已放回：$DataDir" -ForegroundColor DarkGray
    }

    $health = Test-FullStackHealth -Dest $Destination
    if (-not $health.ok) {
        throw ("安装自检失败：" + $health.detail)
    }
    Write-Host ("全功能自检通过：" + $health.detail) -ForegroundColor Green

    $Lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Lysmor.lnk"
    if (Test-Path $Lnk) {
        $old = (New-Object -ComObject WScript.Shell).CreateShortcut($Lnk)
        if ($old.TargetPath -ne $Exe) {
            $oldBackup = "$Lnk.bak-" + (Get-Date -Format "yyyyMMdd-HHmmss")
            Move-Item $Lnk $oldBackup -Force
            Write-Host "旧桌面快捷方式已备份到：$oldBackup" -ForegroundColor DarkGray
        }
    }
    $ws = New-Object -ComObject WScript.Shell
    $s = $ws.CreateShortcut($Lnk)
    $s.TargetPath = $Exe
    $s.Arguments = ""
    $s.WorkingDirectory = $Destination
    $s.IconLocation = (Join-Path $Destination "icon.ico") + ",0"
    $s.Description = "Lysmor Desktop"
    $s.Save()

    # 记录安装路径，卸载器据此找到自定义目录；只写 HKCU。
    $Reg = "HKCU:\Software\Lysmor"
    New-Item -Path $Reg -Force | Out-Null
    Set-ItemProperty -Path $Reg -Name "InstallPath" -Value $Destination
    Set-ItemProperty -Path $Reg -Name "Version" -Value "0.9.5"

    Write-Host ""
    Write-Host "Lysmor 已安装：" -ForegroundColor Green
    Write-Host "  $Exe"
    Write-Host "桌面快捷方式：$Lnk"
    Write-Host ""
    Write-Host "账号、密码、DeepSeek Key 和记忆数据仍保存在本机；安装器没有上传或删除它们。"
    if ($Backup) { Write-Host "旧版本备份：$Backup（可手动删除）" -ForegroundColor DarkGray }
} catch {
    Write-Host ""
    Write-Host "安装失败：$($_.Exception.Message)" -ForegroundColor Red
    $Failed = "$Destination.failed-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    if (Test-Path $Destination) { Move-Item $Destination $Failed -ErrorAction SilentlyContinue }
    if ($Backup -and (Test-Path $Backup)) {
        Move-Item $Backup $Destination -ErrorAction SilentlyContinue
        Write-Host "已自动恢复旧版本。" -ForegroundColor Yellow
    }
    exit 1
}

# 自动启动是安装后的附加动作：用户取消/系统拦截不应回滚已经完成的安装。
if (-not $NoLaunch) {
    try {
        Start-Process -FilePath $Lnk -ErrorAction Stop
    } catch {
        Write-Host "安装已完成，但自动启动失败：$($_.Exception.Message)" -ForegroundColor Yellow
        Write-Host "请手动双击桌面 Lysmor 快捷方式启动。" -ForegroundColor Yellow
    }
}
