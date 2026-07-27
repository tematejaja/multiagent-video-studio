#!/usr/bin/env bash
set -euo pipefail

echo "=== Comprobando requisitos ==="

command -v python3 >/dev/null 2>&1 || { echo >&2 "Python 3 no está instalado. Abortando."; exit 1; }
python3 --version | grep -E "3\.(1[1-9]|[2-9][0-9])" >/dev/null || { echo >&2 "Se requiere Python >= 3.11. Encontrado: $(python3 --version)"; exit 1; }
echo "Python: $(python3 --version)"

command -v node >/dev/null 2>&1 || { echo >&2 "Node no está instalado. Abortando."; exit 1; }
node --version | grep -E "^v([2-9][0-9]|[3-9][0-9])\." >/dev/null || { echo >&2 "Se requiere Node >= 20. Encontrado: $(node --version)"; exit 1; }
echo "Node: $(node --version)"

command -v npm >/dev/null 2>&1 || { echo >&2 "NPM no está instalado. Abortando."; exit 1; }
echo "NPM: $(npm --version)"

command -v docker >/dev/null 2>&1 || { echo >&2 "Docker no está instalado. Abortando."; exit 1; }
echo "Docker: $(docker --version)"

docker compose version >/dev/null 2>&1 || { echo >&2 "Docker Compose no está instalado. Abortando."; exit 1; }
echo "Docker Compose: $(docker compose version)"

command -v ffmpeg >/dev/null 2>&1 || { echo >&2 "FFmpeg no está instalado. Abortando."; exit 1; }
echo "FFmpeg: $(ffmpeg -version | head -n1)"

command -v ffprobe >/dev/null 2>&1 || { echo >&2 "FFprobe no está instalado. Abortando."; exit 1; }
echo "FFprobe: $(ffprobe -version | head -n1)"

if [ ! -f .env ] && [ -f .env.example ]; then
    echo "=== Creando archivo .env ==="
    cp .env.example .env
fi

if [ ! -d .venv ]; then
    echo "=== Creando entorno virtual de Python ==="
    python3 -m venv .venv
fi

echo "=== Instalando dependencias de Python ==="
# source .venv/bin/activate
.venv/bin/pip install --upgrade pip
if [ -f setup.py ] || [ -f pyproject.toml ]; then
    .venv/bin/pip install -e '.[dev]'
else
    echo "Aviso: No se encontró pyproject.toml para instalar con -e .[dev]"
fi

if [ -f package.json ]; then
    echo "=== Instalando dependencias de Node ==="
    npm install
fi

echo "=== Entorno configurado con éxito ==="
echo "Para activar el entorno de Python, ejecuta: source .venv/bin/activate"
