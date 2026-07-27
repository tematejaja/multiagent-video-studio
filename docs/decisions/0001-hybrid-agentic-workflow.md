# ADR 0001: Hybrid Agentic-Deterministic Workflow Architecture

- **Estatus:** Accepted
- **Fecha:** 2026-07-26
- **Dominio:** Arquitectura General de Sistema / Workflow Engine

---

## Contexto (Context)

El procesamiento y edición de video a nivel profesional requiere dos tipos fundamentales de operaciones con características operativas radicalmente opuestas:

1. **Decisiones Cognitivas y Creativas:** Determinación de cortes narrativos, adaptación lingüística de subtítulos, selección de estilos visuales, balance tímbrico y ritmo audiovisual. Estas decisiones son inherentemente no deterministas, requieren juicio contextual y se benefician enormemente del uso de modelos de lenguaje y visión (LLMs/VLM Agents).
2. **Operaciones Audiovisuales Técnicas:** Transcodificación de media, normalización de audio (LUFS), medición de loudness, renderizado de composiciones y generación de streams de salida. Estas operaciones deben ser estrictamente deterministas, bit-exactas cuando aplique, idempotentes y de alto rendimiento computacional.

Integrar ambos mundos presenta desafíos críticos:
- Un pipeline **100% autónomo basado únicamente en agentes** genera problemas severos de no determinismo, costos incontrolables por invocación continua de tokens, incapacidad de reproducción exacta y riesgos de corrupción de assets originales o timelines.
- Un pipeline **100% manual o escripteado tradicional** pierde la capacidad de automatización inteligente y adaptación de contenido impulsada por AI.
- La ejecución directa de comandos de shell o mutación de archivos por parte de agentes viola los principios de seguridad, auditoría e inmutabilidad de media.

---

## Decisión (Decision)

Adoptamos una **Arquitectura de Workflow Híbrido Agéntico-Determinista**, desacoplando explícitamente el plano cognitivo de razonamiento del plano determinista de ejecución técnica.

La arquitectura se rige por los siguientes pilares de diseño:

1. **Separación de Planos:**
   - **Plano Cognitivo (Agents):** Formado por agentes especializados efímeros que evalúan el contexto y emiten propuestas estructuradas (*Timeline Proposals*, *Subtitle Proposals*, *Layout Proposals*). Los agentes **nunca** modifican directamente la línea de tiempo oficial, subtítulos publicados ni archivos originales.
   - **Plano de Ejecución (Workers & Services):** Formado por *Workers* deterministas e idempotentes que ejecutan operaciones audiovisuales expuestas como funciones tipadas.
   - **Plano de Validación (Validators):** Verifica automáticamente las salidas de los agentes y workers contra contratos tipados (JSON Schema, Pydantic, OTIO Schemas) antes de ser aplicados.

2. **Orquestación Duradera Determinista:**
   - Se utiliza **Temporal** como *Durable Workflow Engine* para orquestar la secuencia completa de tareas. Temporal garantiza durabilidad, reintentos deterministas, manejo de timeouts y puntos de restauración (*checkpoints*) sin depender del estado interno de los agentes.

3. **Efimeridad de Agentes y Externalización de Estado:**
   - Los agentes no mantienen estado persistente dentro de sus conversaciones o memorias context. Todo el estado oficial del proyecto reside externamente en **PostgreSQL** (metadatos y estado estructurado), **Object Store (S3/MinIO)** (media assets y renders) y archivos **OpenTimelineIO (OTIO)** (representación editorial oficial).

4. **Control de Concurrencia y Presupuesto:**
   - Máximo **dos (2) agentes de razonamiento masivo concurrentes** ejecutándose simultáneamente para controlar costos de API, evitar race conditions y garantizar orden temporal de propuestas.

5. **Inmutabilidad y Trazabilidad:**
   - Los archivos originales son inmutables y se identifican mediante hash criptográfico (SHA-256).
   - Toda modificación a la línea de tiempo oficial se realiza únicamente a través del **Timeline Commit Service**.
   - Toda publicación de subtítulos pasa exclusivamente por el **Subtitle Authority Service**.
   - Cada acción agéntica y técnica deja un rastro auditable (*Event Ledger / Audit Log*).

---

## Consecuencias (Consequences)

### Positivas:
- **Integridad de Datos Garantizada:** Los agentes no pueden causar corrupción de datos ni sobrescribir media original o líneas de tiempo aprobadas.
- **Auditabilidad y Reproducibilidad:** Al ser orquestado por Temporal y respaldado por un ledger de eventos, cualquier estado del proyecto se puede auditar y reproducir exactamente.
- **Control Estricto de Costos:** Al limitar la concurrencia a máximo 2 agentes razonadores y gobernar sus invocaciones mediante políticas de presupuesto, se evitan bucles infinitos y costos desbordados de LLM.
- **Resiliencia y Recuperación:** El uso de checkpoints en Temporal permite reanudar workflows tras fallas de infraestructura sin perder progreso determinista ni reprocesar media innecesariamente.
- **Mantenibilidad e Independencia:** Los agentes, habilidades (*skills*), adaptadores (*adapters*) y workers se pueden actualizar, evaluar y reemplazar de forma independiente.

### Negativas / Compromisos (Trade-offs):
- **Mayor Complejidad de Arquitectura:** Requiere mantener una infraestructura distribuida con Temporal, PostgreSQL, Object Storage y servicios de validación en lugar de scripts monolíticos simples.
- **Latencia de Propuesta-Aprobación:** Al requerir validaciones sintácticas, semánticas y contratos estrictos entre la propuesta de un agente y su aplicación en la línea de tiempo oficial, existe una latencia inherente de validación.

---

## Alternativas Consideradas (Alternatives Rejected)

1. **Fully Autonomous Agent Pipeline (Pipeline de Agentes 100% Autónomo):**
   - *Motivo de rechazo:* Inaceptable no determinismo, costos impredecibles por bucles de feedback de LLMs, y alto riesgo de corrupción de archivos o alucinaciones destructivas en edición.

2. **Traditional Scripted Pipeline (Pipeline Escripteado Tradicional):**
   - *Motivo de rechazo:* Incapaz de realizar juicios creativos, adaptación semántica de subtítulos o decisiones de edición basadas en contenido visual y narrativa contextual.

3. **Single Monolithic Agent (Agente Monolítico Único):**
   - *Motivo de rechazo:* Acoplamiento excesivo de responsabilidades, contexto de ventana (context window) extremadamente alto y costoso, y dificultad para probar o validar componentes individuales de manera aislada.

4. **Agent Swarm without Coordination (Enjambre de Agentes sin Coordinación Central):**
   - *Motivo de rechazo:* Genera condiciones de carrera (*race conditions*), trabajo duplicado, gasto descontrolado de tokens y falta de una fuente única de verdad para el estado del proyecto.

---
*Fin del ADR 0001*
