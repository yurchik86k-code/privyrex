# Explicit optional integration QA. Does not use or change existing containers.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$Root=Split-Path -Parent $PSScriptRoot
$Python=Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) { throw 'Run Test-Privyrex.ps1 first.' }
& $Python -c 'import psycopg, psutil, sys; sys.exit(0 if psutil.virtual_memory().available >= 2*1024**3 else 2)'
if ($LASTEXITCODE -ne 0) { throw 'Need installed dependencies and at least 2 GiB available Windows RAM. No container started.' }
& docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Docker Engine unavailable.' }
& docker image inspect 'postgres:17-alpine' --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Local postgres:17-alpine image unavailable. No image downloaded.' }
$Suffix=[guid]::NewGuid().ToString('N').Substring(0,12)
$Name="privyrex-pg-lab-$Suffix"
$Db="privyrex_lab_$Suffix"
$Saved=@{}
$Vars=@('POSTGRES_PASSWORD','PRX_LAB_DSN','PRX_LAB_CONFIRM')
foreach ($N in $Vars) { $Saved[$N]=[Environment]::GetEnvironmentVariable($N,'Process') }
$ContainerId=$null
$Random=New-Object byte[] 32
$Rng=[Security.Cryptography.RandomNumberGenerator]::Create()
try { $Rng.GetBytes($Random) } finally { $Rng.Dispose() }
$Password=([BitConverter]::ToString($Random)).Replace('-','').ToLowerInvariant()
Push-Location -LiteralPath $Root
try {
    $env:POSTGRES_PASSWORD=$Password
    Write-Host "Starting disposable lab: $Name"
    $Id=& docker run --pull=never --detach --rm --name $Name --label "privyrex.qa=$Suffix" --memory 384m --memory-swap 384m --cpus 1 --pids-limit 128 --tmpfs '/var/lib/postgresql/data:rw,size=192m' --publish '127.0.0.1::5432' --env POSTGRES_PASSWORD --env "POSTGRES_DB=$Db" postgres:17-alpine
    if ($LASTEXITCODE -ne 0 -or "$Id" -notmatch '^[0-9a-f]{64}$') { throw "Lab creation failed; inspect only $Name." }
    $ContainerId="$Id"
    $Ready=$false
    for ($I=0; $I -lt 45; $I++) {
        & docker exec $ContainerId pg_isready -h 127.0.0.1 -U postgres -d $Db | Out-Null
        if ($LASTEXITCODE -eq 0) { $Ready=$true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $Ready) { throw 'Lab PostgreSQL failed to become ready.' }
    $PortResult=& docker port $ContainerId 5432/tcp
    if ($LASTEXITCODE -ne 0) { throw 'Lab port lookup failed.' }
    $PortMatch=[regex]::Match("$PortResult",'^127\.0\.0\.1:(\d+)$')
    if (-not $PortMatch.Success) { throw 'Unexpected lab port mapping.' }
    $Port=$PortMatch.Groups[1].Value
    $env:PRX_LAB_DSN="postgresql://postgres:${Password}@127.0.0.1:${Port}/${Db}?sslmode=disable"
    $env:PRX_LAB_CONFIRM='ephemeral-local-only'
    & $Python examples/postgres_demo.py
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL integration failed.' }
}
finally {
    try {
        if ($ContainerId) {
            & docker stop --time 15 $ContainerId | Out-Null
            if ($LASTEXITCODE -ne 0) { Write-Warning "Check disposable container $Name; automatic cleanup could not be confirmed." }
        }
    }
    finally {
        foreach ($N in $Vars) { [Environment]::SetEnvironmentVariable($N,$Saved[$N],'Process') }
        Pop-Location
    }
}
