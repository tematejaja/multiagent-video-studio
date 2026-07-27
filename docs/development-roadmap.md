# Development Roadmap: Multi-Agent Video Studio

> **Sistema**: Multi-Agent Video Studio (`multiagent-video-studio`)  
> **Ubicación**: `docs/development-roadmap.md`  
> **Versión**: 1.0.0  
> **Estado**: Definición Operativa  
> **Idioma**: Español (es-CO) con términos técnicos en Inglés

---

## 1. Visión General del Roadmap

El presente documento establece la hoja de ruta (*Development Roadmap*) para el desarrollo modular, verificado y determinista del **Multi-Agent Video Studio**. El desarrollo está estructurado en **10 Fases secuenciales (Fases 0 a 9)**, mapeadas directamente a los **Prompts 0 al 22** del plan maestro de implementación.

El sistema se concibe bajo el principio de **workflow audiovisual determinista asistido por agentes**: los agentes deliberan y proponen cambios a través de intenciones tipadas, pero **únicamente los servicios centrales y Workers idempotentes modifican el estado oficial y la línea de tiempo OpenTimelineIO (OTIO)**.

---

## 2. Diagrama de Dependencias entre Fases (Mermaid Flowchart)

```mermaid
graph TD
    subgraph "Fase 0: Fundamentos"
        F0["Fase 0: Contrato y Fundamentos<br/>(Prompts 0-1)"]
    end

    subgraph "Fase 1: Infraestructura"
        F1["Fase 1: Infraestructura y Entorno<br/>(Prompts 2-3)"]
    end

    subgraph "Fase 2: Núcleo y Contratos"
        F2["Fase 2: Contratos y Núcleo Determinista<br/>(Prompts 4-6)"]
    end

    subgraph "Fase 3: Orquestación"
        F3["Fase 3: Workflow y Adapters Base<br/>(Prompts 7-8)"]
    end

    subgraph "Fase 4: Agentes y Subtítulos"
        F4["Fase 4: Agentes Narrativos y Subtítulos<br/>(Prompts 9-10)"]
    end

    subgraph "Fase 5: Renderizado Visual"
        F5["Fase 5: Renderizado Visual (HyperFrames & Remotion)<br/>(Prompts 11-12)"]
    end

    subgraph "Fase 6: Audio y Orquestación"
        F6["Fase 6: Audio y Agente Director<br/>(Prompts 13-14)"]
    end

    subgraph "Fase 7: Calidad y Seguridad"
        F7["Fase 7: QA Multinivel y Seguridad<br/>(Prompts 15-16)"]
    end

    subgraph "Fase 8: Entrega e Interfaz"
        F8["Fase 8: API REST, UI Mínima y CI<br/>(Prompts 17-18)"]
    end

    subgraph "Fase 9: Publicación"
        F9["Fase 9: Publicación GHCR y Evaluación MVP<br/>(Prompts 19-22)"]
    end

    %% Flow Dependencies
    F0 -->|Gate 0: 10 Preguntas Arquitectónicas| F1
    F1 -->|Gate 1: Bootstrap & Health Pass| F2
    F2 -->|Gate 2: mypy Clean & Schema Export| F3
    F3 -->|Gate 3: Workflow Resume & Adapter Decoupled| F4
    F4 -->|Gate 4: Dual-Text Lineage & Proposal Safety| F5
    F5 -->|Gate 5: Text Invariance & Routing Rules| F6
    F6 -->|Gate 6: Loudness Report & Policy Routing| F7
    F7 -->|Gate 7: Negation QA & Full Audit Trace| F8
    F8 -->|Gate 8: Local E2E & CI Green| F9
    F9 -->|Gate 9: Readiness Assessment| Evaluation["Dictamen de Madurez<br/>(NOT READY / PRIVATE ALPHA / CONTROLLED BETA / PRODUCTION)"]

    classDef phaseStyle fill:#1e1e2e,stroke:#89b4fa,stroke-width:2px,color:#cdd6f4;
    classDef gateStyle fill:#313244,stroke:#a6e3a1,stroke-width:2px,color:#a6e3a1;
    class F0,F1,F2,F3,F4,F5,F6,F7,F8,F9 phaseStyle;
    class Evaluation gateStyle;
```

---

## 3. Desglose de Fases de Desarrollo

### Fase 0 — Contrato y Fundamentos (Prompts 0-1)

- **Descripción**: Establecimiento de las reglas arquitectónicas inmutables, el contrato maestro de ejecución, la documentación base y los Registros de Decisiones de Arquitectura (ADR - Architecture Decision Records).
- **Mapeo de Prompts**:
  - `Prompt 0`: Definición del Contrato Maestro de Ejecución, principios de diseño determinista y trazabilidad total.
  - `Prompt 1`: Documentación de Arquitectura de Sistemas, ADRs (OTIO, Temporal, Pydantic v2, Subtítulos Duales, Ephemeral Agents).
- **Componentes Llave**:
  - Contrato Maestro de Ejecución (`docs/architecture/master-contract.md`).
  - Suite de ADRs (`docs/architecture/adrs/ADR-001` a `ADR-006`).
- **Gate de Salida (Quality Gate 0)**:
  - 10 preguntas arquitectónicas clave respondidas con precisión sin ambigüedades ni contradicciones.

---

### Fase 1 — Infraestructura (Prompts 2-3)

- **Descripción**: Configuración de la estructura de monorepo, contenedores de desarrollo local, herramientas de calidad de código y auditoría/registro de Skills oficiales.
- **Mapeo de Prompts**:
  - `Prompt 2`: Skeleton del monorepo (`apps/`, `packages/`, `services/`, `tools/`), archivos de configuración de entorno (Docker Compose, Devcontainer, Python Virtual Environment, Node dependencies) e infraestructura base (PostgreSQL, MinIO, Temporal Server, FFmpeg).
  - `Prompt 3`: Auditoría y Registro de Skills Oficiales (Video Use, HyperFrames, Remotion) y especificación de Adapters propios.
- **Componentes Llave**:
  - Monorepo layout y scripts de bootstrap (`scripts/bootstrap.sh` / `scripts/bootstrap.ps1`).
  - `docker-compose.yml` local con PostgreSQL, MinIO, Temporal.
  - Catálogo de Skills en `packages/skills-registry`.
- **Gate de Salida (Quality Gate 1)**:
  - `Clonado limpio → execute bootstrap → health checks OK → tests base pasan`.

---

### Fase 2 — Contratos y Núcleo Determinista (Prompts 4-6)

- **Descripción**: Modelos de dominio tipados, ingestión e inspección determinista de medios y servicio de commit de línea de tiempo basándose en OpenTimelineIO (OTIO).
- **Mapeo de Prompts**:
  - `Prompt 4`: Modelos de Dominio Pydantic v2 para Intenciones (`ProposalIntent`), Subtítulos (`SubtitleTrack`, `SubtitleWord`), Assets (`MediaAsset`) y Timeline OTIO.
  - `Prompt 5`: Núcleo de Medios Determinista (Ingesta, hashing SHA-256, inspección ffprobe, normalización audiovisual, generación de proxys editables).
  - `Prompt 6`: Integración de OpenTimelineIO y **Timeline Commit Service** como único autorizador de escrituras en la línea de tiempo oficial.
- **Reglas Críticas Aplicadas**:
  - *Regla 3*: Ningún agente modifica directamente la línea de tiempo oficial.
  - *Regla 4*: Ningún archivo original es sobrescrito.
  - *Regla 8*: Timeline Commit Service es el único escritor de la línea de tiempo.
  - *Regla 18*: Los originales son inmutables e identificados por hash.
- **Gate de Salida (Quality Gate 2)**:
  - `mypy --strict` pasa sin errores; esquemas JSON exportados y validados; operaciones de ingesta e inspección idénticas e idempotentes; archivos originales absolutamente inalterados.

---

### Fase 3 — Workflow y Adapters Primarios (Prompts 7-8)

- **Descripción**: Orquestación duradera con Temporal workflows/activities y desacoplamiento mediante el Adapter para Video Use.
- **Mapeo de Prompts**:
  - `Prompt 7`: Implementación de Workflows y Actividades de Temporal (`VideoEditingWorkflow`, `MediaIngestActivity`, `AgentDeliberationActivity`, `TimelineCommitActivity`, `RenderActivity`).
  - `Prompt 8`: Adapter de Video Use (`packages/adapters/video-use-adapter`), permitiendo análisis visual determinista consumiendo el skill oficial.
- **Reglas Críticas Aplicadas**:
  - *Regla 13*: Video Use debe consumirse mediante skill oficial y adapter propio — jamás recreado internamente.
  - *Regla 17*: Los Workers deben ser estrictamente idempotentes.
- **Gate de Salida (Quality Gate 3)**:
  - El Workflow de Temporal se reanuda correctamente tras una interrupción simulada (crash de worker/proceso); la dependencia de Video Use se puede deshabilitar/reemplazar sin romper ni corromper el núcleo de edición.

---

### Fase 4 — Agentes y Subtítulos (Prompts 9-10)

- **Descripción**: Primer agente deliberativo (Narrative Editor) y pipeline completo de subtitulado basado en el modelo de texto dual con preservación incondicional de linaje.
- **Mapeo de Prompts**:
  - `Prompt 9`: Agente **Narrative Editor** (propone cortes, selecciones de tomas, reordenamiento de escenas en formato `ProposalIntent`).
  - `Prompt 10`: Subtitle Pipeline & Subtitle Authority Service (Transcripción literal `verbatim_text`, edición estética `display_text`, mapa de alineación temporal palabra por palabra, Subtitle Authority Service como única autoridad de publicación).
- **Reglas Críticas Aplicadas**:
  - *Regla 9*: Subtitle Authority Service es la ÚNICA autoridad para la publicación de subtítulos.
  - *Regla 10*: La transcripción literal (`verbatim_text`) NUNCA se sobrescribe.
  - *Regla 11*: El texto visual (`display_text`) mantiene vínculos bidireccionales con las palabras fuente.
  - *Regla 12*: El Agente Visual NO puede cambiar el texto aprobado por el Editor Lingüístico.
- **Gate de Salida (Quality Gate 4)**:
  - El agente produce propuestas válidas en JSON sin tocar directamente OTIO; el linaje del subtítulo (`verbatim_text` → `display_text` → timestamps) es 100% trazable e inmutable en su fuente.

---

### Fase 5 — Renderizado Visual (Prompts 11-12)

- **Descripción**: Integración de motores de renderizado e infografía mediante HyperFrames y Remotion con routing programático estricto.
- **Mapeo de Prompts**:
  - `Prompt 11`: Adapter de **HyperFrames** (`hyperframes-adapter`) para overlays dinámicos, lower-thirds, subtítulos visuales y gráficos estandarizados.
  - `Prompt 12`: Adapter de **Remotion** (`remotion-adapter`) para composiciones parametrizadas React, intros/outros y plantillas complejas.
- **Reglas Críticas Aplicadas**:
  - *Regla 6*: Operaciones audiovisuales expuestas como funciones fuertemente tipadas.
  - *Regla 13*: HyperFrames y Remotion consumidos como skills oficiales vía adapters propios.
- **Gate de Salida (Quality Gate 5)**:
  - El texto visible en pantalla (`display_text`) resulta **exactamente idéntico** antes y después del renderizado; el enrutamiento entre Remotion (composiciones estructurales) e HyperFrames (overlays/captions) es totalmente determinista y configurable por reglas de negocio.

---

### Fase 6 — Audio y Orquestación Superior (Prompts 13-14)

- **Descripción**: Pipeline de procesamiento de audio determinista (Loudness EBU R128, ecualización, ducking) y Agente **Production Director** para la orquestación inteligente de agentes.
- **Mapeo de Prompts**:
  - `Prompt 13`: Audio Pipeline & Audio Designer Agent (Normalización LUFS, nivelación de diálogos, música de fondo con ducking, efectos sonoros).
  - `Prompt 14`: Agente **Production Director**, Routers de deliberación y Políticas de activación de agentes según complejidad del proyecto.
- **Reglas Críticas Aplicadas**:
  - *Regla 15*: Las instancias de agentes son efímeras y no mantienen estado interno.
  - *Regla 16*: Máximo dos agentes de razonamiento concurrentes en cualquier ciclo de deliberación.
- **Gate de Salida (Quality Gate 6)**:
  - Reporte antes/después de sonoridad (Loudness Report EBU R128) generado y verificado; un video simple (corte directo sin gráficos complejos) se procesa dinámicamente sin activar la suite completa de agentes (ahorro de cómputo).

---

### Fase 7 — Calidad, Seguridad y Observabilidad (Prompts 15-16)

- **Descripción**: Módulo QA multinivel (técnico, semántico, lingüístico, perceptual) y capa de seguridad, privacidad y auditoría distribuida.
- **Mapeo de Prompts**:
  - `Prompt 15`: QA Agent y Pipeline de Validación Multinivel (Verificación de glitches, colisiones de subtítulos, sincronización A/V, alteraciones de sentido semántico).
  - `Prompt 16`: Seguridad, Privacidad, Tracing de OpenTelemetry y Audit Trail (Registro de cada deliberación, hash de estado, zero secrets in Git).
- **Reglas Críticas Aplicadas**:
  - *Regla 19*: Cero secretos, videos reales, transcripciones sensibles o credenciales en el repositorio Git.
  - *Regla 20*: Cada acción deja una traza inmutable de auditoría.
- **Gate de Salida (Quality Gate 7)**:
  - Una prueba unitaria que inyecta una eliminación de negación en un subtítulo ("no asistirá" → "asistirá") es detectada y rechazada automáticamente por el QA Semántico/Lingüístico; la ejecución completa del sistema produce una traza auditable completa sin exponer contenido confidencial en logs.

---

### Fase 8 — API, Interfaz y CI Workflows (Prompts 17-18)

- **Descripción**: Exposición del sistema mediante API REST (FastAPI), interfaz de usuario mínima de control/preview y flujos de Integración Continua (GitHub Actions).
- **Mapeo de Prompts**:
  - `Prompt 17`: API REST y Minimal Web UI (Control de trabajos, preview de timeline OTIO, visor de propuestas de agentes y estado de renderizado).
  - `Prompt 18`: GitHub CI Workflows (`lint`, `typecheck`, `test`, `security-scan`, `docker-build`).
- **Gate de Salida (Quality Gate 8)**:
  - El flujo completo de ingesta, propuesta, validación y renderizado se ejecuta exitosamente a nivel local desde una instalación limpia; la canalización de CI captura y bloquea automáticamente cualquier error de formato, tipos o pruebas fallidas.

---

### Fase 9 — Publicación y Evaluación MVP (Prompts 19-22)

- **Descripción**: Empaquetado en contenedores de producción, auditoría final del MVP, publicación en GitHub Container Registry (GHCR) y revisión de Pull Request.
- **Mapeo de Prompts**:
  - `Prompt 19`: Publicación de imágenes Docker en GHCR.
  - `Prompt 20`: Auditoría integral del MVP contra las 20 Reglas Arquitectónicas Centrales.
- **Mapeo de Entregables Directos**:
  - `Prompt 21`: Publicación de repositorio, estructura final de ramas (`main`, `develop`) y PR master.
  - `Prompt 22`: Dictamen final de preparación y nivel de madurez del sistema.
- **Gate de Salida (Quality Gate 9 - Readiness Assessment)**:
  - Calificación oficial de madurez dentro de una de las 4 categorías:
    1. `NOT READY`
    2. `PRIVATE ALPHA`
    3. `CONTROLLED BETA`
    4. `PRODUCTION`

---

## 4. Matriz de Prompts y Entregables por Fase

| Fase | Prompts | Componente Principal | Archivo / Entregable Clave | Quality Gate de Fase |
| :--- | :--- | :--- | :--- | :--- |
| **Fase 0** | 0 - 1 | Arquitectura y Contratos | `docs/architecture/master-contract.md`, ADRs | 10 Preguntas Arquitectónicas Respondidas |
| **Fase 1** | 2 - 3 | Infraestructura y Skills | `docker-compose.yml`, `packages/skills-registry` | Bootstrap + Health Checks Pass |
| **Fase 2** | 4 - 6 | Core Determinista y OTIO | `services/timeline-commit`, Pydantic Schemas | mypy Clean, Schema Export, Originales Inmutables |
| **Fase 3** | 7 - 8 | Temporal & Video Use | `services/workflow-orchestrator`, `video-use-adapter` | Workflow Resume OK, Adapter Desacoplado |
| **Fase 4** | 9 - 10 | Agente Editor y Subtítulos | `services/subtitle-authority`, Narrative Agent | Linaje de Subtítulo Trazable, Propuestas Seguras |
| **Fase 5** | 11 - 12 | HyperFrames & Remotion | `hyperframes-adapter`, `remotion-adapter` | Texto `display_text` Invariante, Routing Correcto |
| **Fase 6** | 13 - 14 | Audio & Production Director | `services/audio-engine`, Director Agent | Reporte LUFS EBU R128, Routing Eficiente |
| **Fase 7** | 15 - 16 | QA Multinivel y Seguridad | `services/qa-engine`, Audit Trace System | Detección de Falsos Semánticos, Audit Trail Completo |
| **Fase 8** | 17 - 18 | API REST, UI & CI | `apps/api`, `apps/web`, `.github/workflows` | E2E Local Exitoso, CI Verde en GitHub |
| **Fase 9** | 19 - 22 | Empaquetado y Dictamen MVP | GHCR Container Registry, Audit Final Report | Dictamen de Madurez (NOT READY a PRODUCTION) |

---

## 5. Exclusiones del MVP (*Out of Scope*)

Para mantener la estricta orientación hacia un núcleo determinista, robusto y verificable, los siguientes componentes quedan **expresamente excluidos del alcance del MVP**:

1. **Efectos Visuales (VFX) / Motion Graphics Complex**: Transiciones 3D avanzadas, simulación de partículas o efectos no soportados directamente por HyperFrames o plantillas Remotion estándar.
2. **Generación Automática de B-Roll**: Inserción automatizada de material suplementario de stock o generación sintética mediante IA generativa de video.
3. **Clonación de Voz (Voice Cloning)**: Síntesis de voz personalizada o sustitución sintética de voces de locutores originales.
4. **Edición Multicámara Compleja**: Sincronización y conmutación automática de ángulos multicámara en tiempo real con más de 2 fuentes de video concurrentes.
5. **Autenticación Empresarial Compleja**: SSO, OAuth2/OIDC multi-tenant avanzado o integración con directorios corporativos (Active Directory / LDAP).
6. **Renderizado Cloud a Gran Escala**: Clusters de renderizado distribuido en Kubernetes con autoscale dinámico de GPU (se limita a renderizado en contenedor local/worker).

---

## 6. Reglas de Parada (*Stop Conditions*)

Se establecen **Reglas de Parada Incondicionales** entre fases y durante el desarrollo. El incumplimiento de cualquiera de estas condiciones **detiene inmediatamente la progresión a la fase siguiente** hasta su resolución total:

### 1. Fallas de Compilación o Tipado
- Presencia de cualquier error reportado por `mypy --strict` en el código fuente de Python.
- Presencia de cualquier error de TypeScript (`tsc --noEmit`) en adapters o componentes frontend.

### 2. Violación de Cobertura y Pruebas (*Red Tests*)
- Cualquier falla en la suite de pruebas unitarias, de integración o E2E (`pytest`, `vitest`).
- Caída de la cobertura de código por debajo del 85% en servicios centrales (`services/timeline-commit`, `services/subtitle-authority`).

### 3. Modificación Directa de la Línea de Tiempo
- Identificación de cualquier código o agente que intente modificar la estructura OTIO omitiendo el `Timeline Commit Service`.

### 4. Sobrescritura de Archivos Originales
- Cualquier operación I/O que escriba o modifique archivos en el directorio de medios originales (`storage/originals/`).

### 5. Ruptura de Linaje en Subtítulos
- Ausencia de vinculación o desalineación temporal entre `verbatim_text` y `display_text` durante la publicación de subtítulos.

### 6. Vulnerabilidad o Fuga de Secretos
- Detección de claves API, tokens, contraseñas o datos personales (PII) en commits de Git (bloqueo mediante git hooks / Gitleaks).

### 7. Inestabilidad en la Orquestación
- Fallas de idoneidad o falta de idempotencia en las Actividades de Temporal durante pruebas de interrupción brusca (*chaos testing*).

---

> **Aprobación de Arquitectura**: Documento integrado y sujeto al Contrato Maestro de Ejecución (`master-contract.md`).
