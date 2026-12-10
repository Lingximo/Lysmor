# Lysmor build-artifact cleanup.
# Default: preview only. Use -Apply to delete.
# This never includes code/webchat/data unless -IncludeRuntimeData is passed.
param(
    [switch]$Apply,
    [switch]$IncludeRuntimeData
)

$ErrorActionPreference = 'Stop'
$RepoRoot = [System.IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
$targets = @(
    'desktop\dist',
    'desktop\build',
    'desktop\.deps',
    'desktop\Lysmor.spec'
)
if ($IncludeRuntimeData) {
    $targets += 'code\webchat\data'
}

function Get-UnderRepoPath([string]$relative) {
    $full = [System.IO.Path]::GetFullPath((Join-Path $RepoRoot $relative))
    $prefix = $RepoRoot.TrimEnd('\') + '\'
    if (-not $full.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing path outside repo: $full"
    }
    return $full
}

$items = New-Object System.Collections.Generic.List[object]
foreach ($rel in $targets) {
    $path = Get-UnderRepoPath $rel
    if (Test-Path -LiteralPath $path) {
        $size = (Get-ChildItem -LiteralPath $path -Recurse -File -ErrorAction SilentlyContinue |
                 Measure-Object -Property Length -Sum).Sum
        $items.Add([pscustomobject]@{ Kind = $rel; Path = $path; MB = [math]::Round($size / 1MB, 1) })
    }
}

# Python bytecode caches anywhere in the repo.
Get-ChildItem -LiteralPath $RepoRoot -Recurse -Directory -Filter '__pycache__' -ErrorAction SilentlyContinue |
    ForEach-Object {
        $size = (Get-ChildItem -LiteralPath $_.FullName -Recurse -File -ErrorAction SilentlyContinue |
                 Measure-Object -Property Length -Sum).Sum
        $items.Add([pscustomobject]@{ Kind = '__pycache__'; Path = $_.FullName; MB = [math]::Round($size / 1MB, 1) })
    }

if ($items.Count -eq 0) {
    Write-Host 'No build artifacts found.'
    exit 0
}

$total = ($items | Measure-Object -Property MB -Sum).Sum
$items | Sort-Object MB -Descending | Format-Table -AutoSize Kind, MB, Path

if (-not $Apply) {
    Write-Host ("Preview only: {0} items, {1} MB. Re-run with -Apply to delete." -f $items.Count, $total)
    exit 0
}

foreach ($item in $items) {
    $path = $item.Path
    if (-not (Test-Path -LiteralPath $path)) { continue }
    $prefix = $RepoRoot.TrimEnd('\') + '\'
    $full = [System.IO.Path]::GetFullPath($path)
    if (-not $full.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to delete outside repo: $full"
    }
    Remove-Item -LiteralPath $full -Recurse -Force
    Write-Host ("removed " + $full)
}
Write-Host ("Cleanup complete: {0} items, {1} MB." -f $items.Count, $total)
