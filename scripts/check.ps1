$ErrorActionPreference = 'Stop'
Write-Host "=== Ruff (format check) ===" -ForegroundColor Cyan
ruff format --check .
Write-Host "=== Ruff (lint) ===" -ForegroundColor Cyan
ruff check .
Write-Host "=== mypy ===" -ForegroundColor Cyan
mypy apps/ domain/ workers/ agents/ skills/ timeline/ subtitles/ workflows/ schemas/ policies/ context/ observability/
Write-Host "=== pytest ===" -ForegroundColor Cyan
pytest --tb=short
Write-Host "=== TypeScript typecheck ===" -ForegroundColor Cyan
npx tsc --noEmit
Write-Host "=== All checks passed ===" -ForegroundColor Green
