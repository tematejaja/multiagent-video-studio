#!/usr/bin/env bash
set -euo pipefail
echo "=== Ruff (format check) ==="
ruff format --check .
echo "=== Ruff (lint) ==="
ruff check .
echo "=== mypy ==="
mypy apps/ domain/ workers/ agents/ skills/ timeline/ subtitles/ workflows/ schemas/ policies/ context/ observability/
echo "=== pytest ==="
pytest --tb=short
echo "=== TypeScript typecheck ==="
npx tsc --noEmit
echo "=== All checks passed ==="
