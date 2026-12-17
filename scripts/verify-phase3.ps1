<#
Bounded Phase 3 verification. Run from any directory:
    .\scripts\verify-phase3.ps1

Checks the seven in-process simulator tests, builds/starts the four simulator
services, waits a fixed time for their health routes, then sends one test order
through the complete request chain. Does not start or modify Postgres.
#>
[CmdletBinding()]
param(
    [ValidateRange(10, 180)]
    [int]$StartupTimeoutSeconds = 60
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot

try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Docker CLI was not found on PATH. Start Docker Desktop and make docker.exe available to this session.'
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -m pytest simulator/tests -q
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m pytest simulator/tests -q
    } else {
        throw 'Python was not found. Install Python and the simulator requirements before running this verification.'
    }
    if ($LASTEXITCODE -ne 0) { throw 'The simulator test suite failed.' }

    if (-not (Test-Path -LiteralPath '.env')) {
        Copy-Item -LiteralPath '.env.example' -Destination '.env'
        Write-Host 'Created .env from .env.example for local development.'
    }
    & docker compose config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose configuration is invalid.' }

    $targets = @{
        'user-service' = 'http://localhost:8010/health'
        'order-service' = 'http://localhost:8011/health'
        'payment-service' = 'http://localhost:8012/health'
        'inventory-service' = 'http://localhost:8013/health'
    }
    $ready = @{}
    foreach ($name in $targets.Keys) {
        try {
            $health = Invoke-RestMethod -Uri $targets[$name] -TimeoutSec 2
            if ($health.status -eq 'ok') { $ready[$name] = $true }
        } catch { }
    }

    if ($ready.Count -ne $targets.Count) {
        Write-Host 'Building and starting the four simulator services...'
        & docker compose up -d --build inventory-service payment-service order-service user-service
        if ($LASTEXITCODE -ne 0) { throw 'Docker Compose could not build or start the simulator services.' }
    }

    $deadline = [DateTime]::UtcNow.AddSeconds($StartupTimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        foreach ($name in $targets.Keys) {
            if ($ready[$name]) { continue }
            try {
                $health = Invoke-RestMethod -Uri $targets[$name] -TimeoutSec 2
                if ($health.status -eq 'ok') { $ready[$name] = $true }
            } catch { }
        }
        if ($ready.Count -eq $targets.Count) { break }
        Start-Sleep -Seconds 1
    }
    if ($ready.Count -ne $targets.Count) {
        & docker compose ps
        & docker compose logs --tail 60 user-service order-service payment-service inventory-service
        throw "Only $($ready.Count)/$($targets.Count) simulator services became healthy within $StartupTimeoutSeconds seconds."
    }

    $payload = @{ sku = 'sku-widget'; quantity = 1; amount_cents = 1999 } | ConvertTo-Json -Compress
    $order = Invoke-RestMethod -Uri 'http://localhost:8010/users/phase3-smoke/orders' `
        -Method Post -ContentType 'application/json' -Body $payload -TimeoutSec 10
    if ($order.status -ne 'created') { throw 'The end-to-end smoke order did not complete.' }

    Write-Host 'Phase 3 passed: simulator tests, four service health checks, and end-to-end order.' -ForegroundColor Green
    Write-Host "Order ID: $($order.order_id)"
}
finally {
    Pop-Location
}
