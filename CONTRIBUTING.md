# Guía de Contribución para Multiagent Video Studio

¡Gracias por tu interés en contribuir a Multiagent Video Studio! Sigue estas pautas para asegurar un desarrollo ordenado y mantener la integridad de la arquitectura.

## Requisitos Previos

Antes de empezar, asegúrate de tener instalados los siguientes componentes:
- **Python:** >= 3.11
- **Node.js:** >= 20
- **NPM:** Instalado con Node.js
- **Docker y Docker Compose:** Para servicios de infraestructura
- **FFmpeg y FFprobe:** Disponibles en el PATH

## Instrucciones de Configuración

1. **Clonar el repositorio:**
   ```bash
   git clone <url-del-repositorio>
   cd multiagent-video-studio
   ```

2. **Inicializar el entorno (Bootstrap):**
   Ejecuta el script de configuración para verificar dependencias e instalar los entornos:
   - Linux/macOS: `./scripts/bootstrap.sh`
   - Windows: `.\scripts\bootstrap.ps1`

3. **Iniciar el entorno de desarrollo:**
   - Linux/macOS: `./scripts/dev.sh`
   - Windows: `.\scripts\dev.ps1`

## Flujo de Trabajo

1. Crea una rama desde `main` para tu nueva característica o corrección: `git checkout -b feature/mi-nueva-caracteristica`
2. **Importante:** Cada Pull Request debe representar idealmente la solución a un prompt o tarea específica.
3. Asegúrate de ejecutar localmente las pruebas de calidad (linters, typecheckers, tests) antes de hacer el commit.
   - Linux/macOS: `./scripts/check.sh`
   - Windows: `.\scripts\check.ps1`

## Convención de Commits

Utilizamos el formato de [Conventional Commits](https://www.conventionalcommits.org/), redactado en español. Ejemplos:
- `feat: agregar agente de qa`
- `fix: corregir validación del timeline`
- `docs: actualizar arquitectura`
- `refactor: limpiar dependencias de ffmpeg`
- `test: agregar tests para servicio de commit`

## Checklist para Pull Requests

Tu PR debe cumplir con los siguientes puntos críticos establecidos en nuestro contrato maestro:

- [ ] **Sin Secretos:** No se incluyen credenciales, videos reales o transcripciones sensibles en Git.
- [ ] **Originales Inmutables:** Los archivos originales no se sobrescriben, modifican ni manipulan de forma destructiva (identificados por hash).
- [ ] **Validación Exitosa:** Pasan todas las verificaciones: formatter, linter, typecheck y tests (`check.sh`/`check.ps1`).
- [ ] **Documentación:** Se actualizó la documentación pertinente de arquitectura o de decisiones (ADR).
- [ ] **Contratos Versionados:** Se versionaron correctamente los esquemas y contratos modificados.
- [ ] **Dependencias:** Las dependencias están fijadas (pinned) y no se agregaron librerías no aprobadas.
- [ ] **Licencias:** Las nuevas dependencias tienen licencias compatibles documentadas.
- [ ] **Manejo de Errores y Timeouts:** Se consideraron los caminos infelices, timeouts y reintentos (Workers idempotentes).
- [ ] **Idempotencia y Trazabilidad:** Todo worker es idempotente y deja rastros (logs, OpenTelemetry) de sus acciones.
- [ ] **Agentes y Skills Limitados:** No hay creación innecesaria de agentes, un máximo de dos agentes de razonamiento concurrente. No se duplicaron skills existentes.
- [ ] **Sin Ejecución de Shell:** Ningún agente ejecuta comandos shell arbitrarios.
- [ ] **Reglas Audiovisuales:** Ningún agente altera directamente la línea de tiempo oficial (solo el Timeline Commit Service). Los textos visuales (subtítulos) mantienen el enlace con las palabras de origen y el Agente Visual no altera las palabras aprobadas.

## Estilo de Código

- **Python:**
  - Formateo y linting utilizando `ruff`.
  - Type checking estricto con `mypy` en todo el proyecto.
  - Validación de contratos mediante `pydantic` (v2).
- **TypeScript:**
  - Configuración estricta de `eslint`.
  - Type checking estricto (`tsc --noEmit`).

## Testing

- **Python:** `pytest` para todo el código de agentes, workers y dominio backend.
- **TypeScript:** `vitest` para adaptadores e interfaces frontend.
- **Fixtures:** Utilizar el directorio `fixtures/` para alojar datos de prueba consistentes sin añadir binarios grandes.
