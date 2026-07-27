$ErrorActionPreference = 'Stop'

Write-Host "=== Comprobando requisitos ===" -ForegroundColor Cyan

function Check-Command($cmd, $name) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        Write-Error "$name no está instalado. Abortando."
        exit 1
    }
}

Check-Command "python" "Python"
$pyVersion = python --version
if ($pyVersion -match "Python 3\.(1[1-9]|[2-9][0-9])") {
    Write-Host "Python: $pyVersion"
} else {
    Write-Error "Se requiere Python >= 3.11. Encontrado: $pyVersion"
    exit 1
}

Check-Command "node" "Node"
$nodeVersion = node --version
if ($nodeVersion -match "^v([2-9][0-9]|[3-9][0-9])\.") {
    Write-Host "Node: $nodeVersion"
} else {
    Write-Error "Se requiere Node >= 20. Encontrado: $nodeVersion"
    exit 1
}

Check-Command "npm" "NPM"
$npmVersion = npm --version
Write-Host "NPM: $npmVersion"

Check-Command "docker" "Docker"
$dockerVersion = docker --version
Write-Host "Docker: $dockerVersion"

if (-not (docker compose version)) {
    Write-Error "Docker Compose no está instalado. Abortando."
    exit 1
}
$composeVersion = docker compose version
Write-Host "Docker Compose: $composeVersion"

Check-Command "ffmpeg" "FFmpeg"
$ffmpegVersion = (ffmpeg -version)[0]
Write-Host "FFmpeg: $ffmpegVersion"

Check-Command "ffprobe" "FFprobe"
$ffprobeVersion = (ffprobe -version)[0]
Write-Host "FFprobe: $ffprobeVersion"

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Write-Host "=== Creando archivo .env ===" -ForegroundColor Cyan
    Copy-Item ".env.example" ".env"
}

if (-not (Test-Path ".venv")) {
    Write-Host "=== Creando entorno virtual de Python ===" -ForegroundColor Cyan
    python -m venv .venv
}

Write-Host "=== Instalando dependencias de Python ===" -ForegroundColor Cyan
& .\.venv\Scripts\pip install --upgrade pip
if ((Test-Path "setup.py") -or (Test-Path "pyproject.toml")) {
    & .\.venv\Scripts\pip install -e '.[dev]'
} else {
    Write-Host "Aviso: No se encontró pyproject.toml para instalar con -e .[dev]" -ForegroundColor Yellow
}

if (Test-Path "package.json") {
    Write-Host "=== Instalando dependencias de Node ===" -ForegroundColor Cyan
    npm install
}

Write-Host "=== Entorno configurado con éxito ===" -ForegroundColor Green
Write-Host "Para activar el entorno de Python, ejecuta: .\.venv\Scripts\Activate.ps1"
