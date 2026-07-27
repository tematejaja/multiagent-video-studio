#!/usr/bin/env bash
set -euo pipefail
echo "Levantando servicios de infraestructura..."
docker compose up -d postgres minio temporal temporal-ui
echo "Esperando servicios..."
sleep 5
echo "Iniciando API..."
uvicorn apps.api.main:app --reload --host 0.0.0.0 --port 8000
