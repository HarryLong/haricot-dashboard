<#
.SYNOPSIS
  Deploy the current working tree to the Raspberry Pi (production).

.DESCRIPTION
  1. Builds the app image for arm64 on this PC (the Pi never builds).
  2. Streams it to the Pi over SSH (docker save | docker load), no registry.
  3. Copies docker-compose.yaml to ~/haricot on the Pi (.env there is never touched).
  4. Backs up the database on the Pi (pg_dump) before switching versions.
  5. Starts the new version (migrations run on app start), waits for health, prunes old images.

  Requires the SSH key login set up in docs/pi-setup-plan.md (Host haricot-pi).

.EXAMPLE
  .\deploy\deploy-pi.ps1
#>
param(
    [string]$PiHost = 'haricot@haricot-pi',
    [string]$RemoteDir = 'haricot'
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

function Invoke-Pi([string]$Command) {
    ssh -o BatchMode=yes $PiHost $Command
    if ($LASTEXITCODE -ne 0) { throw "Command on the Pi failed ($LASTEXITCODE): $Command" }
}

$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
$commit = (git rev-parse --short HEAD).Trim()
$dirty = if (git status --porcelain) { '+uncommitted' } else { '' }
$version = "$commit$dirty"
Write-Host "== Deploying $version to $PiHost"

Write-Host '== 1/5 Build arm64 image'
docker buildx build --platform linux/arm64 --label "haricot.version=$version" -t haricot:arm64 --load .
if ($LASTEXITCODE -ne 0) { throw 'Image build failed' }

Write-Host '== 2/5 Copy image to the Pi (docker save | ssh docker load)'
cmd /c "docker save haricot:arm64 | ssh -o BatchMode=yes $PiHost docker load"
if ($LASTEXITCODE -ne 0) { throw 'Image transfer failed' }

Write-Host '== 3/5 Copy compose file'
Invoke-Pi "mkdir -p ~/$RemoteDir/backups"
scp -q -o BatchMode=yes docker-compose.yaml "${PiHost}:$RemoteDir/docker-compose.yaml"
if ($LASTEXITCODE -ne 0) { throw 'Copying docker-compose.yaml failed' }

$hasEnv = ssh -o BatchMode=yes $PiHost "test -f ~/$RemoteDir/.env && echo yes"
if ($hasEnv -ne 'yes') {
    Invoke-Pi 'docker tag haricot:arm64 haricot:latest'
    Write-Host "== No ~/$RemoteDir/.env on the Pi yet: image loaded, nothing started (first-time setup: pi-setup-plan step 5)."
    exit 0
}

Write-Host '== 4/5 Back up the database before switching'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
Invoke-Pi ("cd ~/$RemoteDir && if [ -n `"`$(docker compose ps -q db 2>/dev/null)`" ]; then " +
    "docker compose exec -T db sh -c 'pg_dump -U `"`$POSTGRES_USER`" -d `"`$POSTGRES_DB`" -Fc' > backups/pre-deploy-$stamp.dump && " +
    "ls -1t backups/pre-deploy-*.dump | tail -n +6 | xargs -r rm -- && echo 'backup: backups/pre-deploy-$stamp.dump'; " +
    "else echo 'no running database yet, nothing to back up'; fi")

Write-Host '== 5/5 Start the new version'
Invoke-Pi "docker tag haricot:arm64 haricot:latest && cd ~/$RemoteDir && docker compose up -d --remove-orphans"
Invoke-Pi ("for i in `$(seq 1 60); do s=`$(docker inspect -f '{{.State.Health.Status}}' `$(cd ~/$RemoteDir && docker compose ps -q app) 2>/dev/null); " +
    "[ `"`$s`" = healthy ] && break; sleep 3; done; echo app: `$s; " +
    "cd ~/$RemoteDir && docker compose ps --format '{{.Service}}: {{.Status}}'; curl -s http://127.0.0.1:8000/api/health; echo")
Invoke-Pi 'docker image prune -f >/dev/null'
Write-Host "== Done: $version is running on the Pi"
