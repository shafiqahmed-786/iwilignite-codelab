# Stop iWilignite CodeLab (keeps database volume)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$projectName = "iwilignite-codelab-v5"
if (Test-Path ".env") {
  $envLine = Select-String -Path ".env" -Pattern "^COMPOSE_PROJECT_NAME=(.+)$" -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($envLine) {
    $parsed = $envLine.Matches[0].Groups[1].Value.Trim()
    if ($parsed) { $projectName = $parsed }
  }
}

$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& docker compose version *> $null
$useComposePlugin = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevEAP
if ($useComposePlugin) {
  & docker compose -p $projectName --profile local down
} elseif (Get-Command docker-compose.exe -ErrorAction SilentlyContinue) {
  & docker-compose.exe -p $projectName --profile local down
} elseif (Get-Command docker-compose -ErrorAction SilentlyContinue) {
  & docker-compose -p $projectName --profile local down
} else {
  Write-Host "Docker Compose is not available." -ForegroundColor Red
  exit 1
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Stopped ($projectName). Data volume preserved. Use 'down -v' only to wipe local data."
