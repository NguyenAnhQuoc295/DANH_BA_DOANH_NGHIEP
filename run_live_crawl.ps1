param(
  [int]$SourceId = 1,
  [int]$Workers = 0,
  [int]$MaxCategories = 1,
  [int]$MaxCompanies = 20,
  [string]$StartUrl = "",
  [switch]$Full
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$pythonArgs = @(
  "-m", "trangvang_exporter.live_cli",
  "--source-id", $SourceId,
  "--workers", $Workers
)

if ($StartUrl.Trim()) {
  $pythonArgs += @("--start-url", $StartUrl)
}

if ($Full) {
  $pythonArgs += "--full"
} else {
  $pythonArgs += @("--max-categories", $MaxCategories, "--max-companies", $MaxCompanies)
}

Write-Host "Running live crawler. Workers=0 means auto." -ForegroundColor Cyan
python @pythonArgs
