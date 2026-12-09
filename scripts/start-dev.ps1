$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    throw "Create the KIP virtual environment before starting the application."
}

foreach ($port in @(8000, 5173)) {
    $Listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
    $Listener.Server.ExclusiveAddressUse = $true
    try { $Listener.Start() } catch [System.Net.Sockets.SocketException] {
        throw "Port $port is already in use or cannot be bound. Free the port before starting KIP."
    } finally { $Listener.Stop() }
}

$env:PYTHONPATH = Join-Path $Root "backend"
Push-Location -LiteralPath $Root
try {
    $SelectedProfile = & $Python -c "from app.core.config import get_capacity_profile; print(get_capacity_profile().name)" 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "KIP could not read its configuration. Check the root .env and DEPLOYMENT_PROFILE."
    }
} finally {
    Pop-Location
}
if ($SelectedProfile -eq "cloud") { $SelectedProfile = "local" }
$env:DEPLOYMENT_PROFILE = $SelectedProfile
$env:ALLOW_LOCAL_PROVISIONING = "true"
$env:WORKSPACE_AUTH_ENFORCE = "true"
$env:DEV_STARTUP_ID = [guid]::NewGuid().ToString("N")
$Backend = $null

Push-Location -LiteralPath $Root
try {
    Write-Host "Starting the KIP backend on 127.0.0.1:8000."
    $Backend = Start-Process -FilePath $Python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--no-proxy-headers" -PassThru -WindowStyle Hidden
    $Ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        if ($Backend.HasExited) { break }
        try {
            $Response = Invoke-RestMethod -Uri "http://127.0.0.1:8000/ready" -TimeoutSec 2
            $Config = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/capabilities" -TimeoutSec 2
            if ($Response.status -eq "ready" -and $Response.startup_id -eq $env:DEV_STARTUP_ID -and
                $Config.deployment_profile -eq $SelectedProfile -and $Config.local_provisioning_enabled -and
                $Config.workspace_auth_enforced -and $Config.embedding_dimensions -gt 0) {
                $Ready = $true
                break
            }
        } catch {
            # The worker may still be importing dependencies.
        }
        Start-Sleep -Milliseconds 500
    }
    if (-not $Ready) {
        throw "The new KIP backend did not become ready with the expected local configuration."
    }

    Write-Host "Backend ready. Open http://127.0.0.1:5173 after Vite starts."
    Set-Location -LiteralPath (Join-Path $Root "frontend-web")
    npm.cmd run dev -- --host 127.0.0.1 --strictPort
    if ($LASTEXITCODE -ne 0) { throw "Vite exited with code $LASTEXITCODE." }
} finally {
    if ($Backend -and -not $Backend.HasExited) {
        $null = & taskkill.exe /PID $Backend.Id /T /F
    }
    Pop-Location
}
