param([Parameter(Mandatory = $true)][string]$DataDirectory)
$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $PSScriptRoot
$git = (Get-Command git.exe).Source
$python = (Get-Command py.exe).Source
$previews = Join-Path $DataDirectory 'previews'
New-Item -ItemType Directory -Force -Path $previews | Out-Null
Start-Transcript -LiteralPath (Join-Path $DataDirectory 'last-run.log') | Out-Null
Push-Location -LiteralPath $source
try {
    & $git pull --ff-only origin main
    if ($LASTEXITCODE -ne 0) { throw 'Journal Reading queue sync failed.' }
    & $python -3 -X utf8 scripts/journal_review.py render $previews
    if ($LASTEXITCODE -ne 0) { throw 'Journal Reading private preview failed.' }
}
finally {
    Pop-Location
    Stop-Transcript | Out-Null
}
