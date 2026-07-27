$ErrorActionPreference = 'Stop'
Write-Host "Levantando servicios de infraestructura..." -ForegroundColor Cyan
docker compose up -d postgres minio temporal temporal-ui
Write-Host "Esperando servicios..." -ForegroundColor Cyan
Start-Sleep -Seconds 5
Write-Host "Iniciando API..." -ForegroundColor Cyan
uvicorn apps.api.main:app --reload --host 0.0.0.0 --port 8000
