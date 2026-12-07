# iWilignite CodeLab - Windows launcher (Docker Desktop, Linux containers)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Host "Docker Desktop is not installed. Install it, start it (Linux containers), then re-run." -ForegroundColor Red
  exit 1
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
  Write-Host "Docker Desktop is not running. Start Docker Desktop and re-run." -ForegroundColor Red
  exit 1
}

if (-not (Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
  $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  function New-Secret { $b = New-Object byte[] 32; $rng.GetBytes($b); [Convert]::ToBase64String($b) }
  $envText = Get-Content ".env" -Raw
  foreach ($key in @("JWT_SECRET","WORKER_TOKEN","POSTGRES_PASSWORD","MIGRATOR_PASSWORD","APP_DB_PASSWORD")) {
    $secret = New-Secret
    if ($envText -match "(?m)^$key=.*$") { $envText = $envText -replace "(?m)^$key=.*$", "$key=$secret" }
    else { $envText += "`n$key=$secret" }
  }
  $envText += "`nSEED_DEMO_ACCOUNTS=true`nEXPOSE_DEV_TOKENS=false`nCOMPOSE_PROJECT_NAME=iwilignite-codelab-v5"
  Set-Content ".env" $envText
  Write-Host "Created .env with generated local secrets (demo accounts seeded)."
}

$projectName = "iwilignite-codelab-v5"
$envLine = Select-String -Path ".env" -Pattern "^COMPOSE_PROJECT_NAME=(.+)$" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($envLine) {
  $parsed = $envLine.Matches[0].Groups[1].Value.Trim()
  if ($parsed) { $projectName = $parsed }
}

$prevEAP = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& docker compose version *> $null
$useComposePlugin = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevEAP
if (-not $useComposePlugin -and -not (Get-Command docker-compose.exe -ErrorAction SilentlyContinue) -and -not (Get-Command docker-compose -ErrorAction SilentlyContinue)) {
  Write-Host "Docker Compose is not available. Ensure Docker Desktop is up to date and re-run." -ForegroundColor Red
  exit 1
}
$composeBin = if (Get-Command docker-compose.exe -ErrorAction SilentlyContinue) { "docker-compose.exe" } else { "docker-compose" }
function Invoke-Compose {
  if ($useComposePlugin) { & docker compose -p $projectName --profile local @args }
  else { & $composeBin -p $projectName --profile local @args }
}

python scripts/validate_compose.py docker-compose.yml docker-compose.hardened.yml
if ($LASTEXITCODE -ne 0) { Write-Host "Compose validation failed"; exit 1 }
python scripts/validate_worker_profile.py
if ($LASTEXITCODE -ne 0) { Write-Host "Worker profile validation failed"; exit 1 }
Invoke-Compose config -q
if ($LASTEXITCODE -ne 0) { Write-Host "Compose config failed"; exit 1 }
Invoke-Compose up --build -d
if ($LASTEXITCODE -ne 0) { Write-Host "Compose up failed"; Invoke-Compose logs; exit 1 }

function Wait-Url($url, $name) {
  for ($i = 0; $i -lt 90; $i++) {
    try { Invoke-RestMethod $url -TimeoutSec 3 | Out-Null; return }
    catch { Start-Sleep 2 }
  }
  Write-Host "$name never became healthy. Diagnostics:" -ForegroundColor Red
  Write-Host "  docker compose logs migrate backend execution-worker frontend mailpit"
  exit 1
}
$health = $null
for ($i = 0; $i -lt 90; $i++) {
  try { $health = Invoke-RestMethod "http://localhost:8000/api/health" -TimeoutSec 3
        if ($health.worker -eq "ok") { break } } catch {}
  Start-Sleep 2
}
if (-not $health -or $health.worker -ne "ok") {
  Write-Host "Backend/worker not ready (worker must be ok). Diagnostics:" -ForegroundColor Red
  Write-Host "  docker compose logs migrate backend execution-worker"
  exit 1
}
Wait-Url "http://localhost:3000" "Frontend"
Wait-Url "http://localhost:8025/readyz" "Mailpit"
Write-Host ""
Write-Host "Application : http://localhost:3000"
Write-Host "Backend     : http://localhost:8000/api/health"
Write-Host "API docs    : http://localhost:8000/docs"
Write-Host "Mailpit     : http://localhost:8025"
Write-Host "Demo admin  : admin@demo.local / DemoAdmin123"
Write-Host "Demo cand.  : candidate@demo.local / DemoCandidate123"
Write-Host "Troubleshoot: docker compose logs migrate backend execution-worker"
