# Explicit optional local integration QA. Does not touch any existing containers.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$Root=Split-Path -Parent $PSScriptRoot
$Python=Join-Path $Root '.venv\Scripts\python.exe'
$Image='clickhouse/clickhouse-server:25.8'
$Config=Join-Path $PSScriptRoot 'clickhouse-lab-config.xml'
if (-not (Test-Path -LiteralPath $Python)) { throw 'Run Test-Privyrex.ps1 first.' }
& $Python -c 'import clickhouse_connect, psutil, sys; sys.exit(0 if psutil.virtual_memory().available >= 3*1024**3 else 2)'
if ($LASTEXITCODE -ne 0) { throw 'Need installed dependencies and at least 3 GiB available Windows RAM. No container started.' }
& docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Docker Engine unavailable.' }
$ImageId=& docker image inspect $Image --format '{{.Id}}'
if ($LASTEXITCODE -ne 0 -or "$ImageId" -notmatch '^sha256:[0-9a-f]{64}$') { throw "Local image $Image unavailable. No image downloaded." }
Write-Host "Lab image: $ImageId"
$Suffix=[guid]::NewGuid().ToString('N').Substring(0,12)
$Name="privyrex-ch-lab-$Suffix"
$Db="privyrex_ch_lab_$Suffix"
$Vars=@('CLICKHOUSE_PASSWORD','PRX_CH_LAB_ADMIN','PRX_CH_LAB_MARKER','PRX_CH_LAB_CONFIRM')
$Saved=@{}
foreach ($N in $Vars) { $Saved[$N]=[Environment]::GetEnvironmentVariable($N,'Process') }
$ContainerId=$null
$Random=New-Object byte[] 32
$Rng=[Security.Cryptography.RandomNumberGenerator]::Create()
try { $Rng.GetBytes($Random) } finally { $Rng.Dispose() }
$Password=([BitConverter]::ToString($Random)).Replace('-','').ToLowerInvariant()
Push-Location -LiteralPath $Root
try {
    $env:CLICKHOUSE_PASSWORD=$Password
    Write-Host "Starting disposable ClickHouse lab: $Name"
    $Id=& docker run --pull=never --detach --rm --name $Name --label "privyrex.qa=$Suffix" --memory 1280m --memory-swap 1280m --cpus 1 --pids-limit 512 --ulimit nofile=262144:262144 --tmpfs '/var/lib/clickhouse:rw,size=512m' --tmpfs '/var/log/clickhouse-server:rw,size=64m' --mount "type=bind,source=$Config,target=/etc/clickhouse-server/config.d/privyrex-qa.xml,readonly" --publish '127.0.0.1::8123' --env CLICKHOUSE_PASSWORD --env 'CLICKHOUSE_USER=prx_lab_admin' --env 'CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1' --env "CLICKHOUSE_DB=$Db" $ImageId
    if ($LASTEXITCODE -ne 0 -or "$Id" -notmatch '^[0-9a-f]{64}$') { throw "Lab creation failed; inspect only $Name." }
    $ContainerId="$Id"
    $PortResult=& docker port $ContainerId 8123/tcp
    if ($LASTEXITCODE -ne 0) { throw 'Lab port lookup failed.' }
    $PortMatch=[regex]::Match("$PortResult",'^127\.0\.0\.1:(\d+)$')
    if (-not $PortMatch.Success) { throw 'Unexpected lab port mapping.' }
    $Port=[int]$PortMatch.Groups[1].Value
    $env:PRX_CH_LAB_ADMIN=(@{host='127.0.0.1';port=$Port;username='prx_lab_admin';password=$Password;secure=$false} | ConvertTo-Json -Compress)
    $env:PRX_CH_LAB_MARKER=$Db
    $env:PRX_CH_LAB_CONFIRM='ephemeral-local-only'
    $Ready=$false
    for ($I=0; $I -lt 60; $I++) {
        try {
            $Response=Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/ping" -TimeoutSec 2 -ErrorAction Stop
            if ($Response.StatusCode -eq 200 -and $Response.Content.Trim() -eq 'Ok.') {
                $Ready=$true
                break
            }
        } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $Ready) { throw "Lab ClickHouse failed to become ready: $Name" }
    # Only the Python lab connects to the random marker DB; no production DSNs.
    & $Python -E examples/clickhouse_demo.py
    if ($LASTEXITCODE -ne 0) { throw 'ClickHouse integration failed.' }
}
finally {
    try {
        if ($ContainerId) {
            & docker stop --time 20 $ContainerId | Out-Null
            if ($LASTEXITCODE -ne 0) { Write-Warning "Inspect only disposable container $Name; cleanup not confirmed." }
        }
    }
    finally {
        foreach ($N in $Vars) { [Environment]::SetEnvironmentVariable($N,$Saved[$N],'Process') }
        Pop-Location
    }
}
