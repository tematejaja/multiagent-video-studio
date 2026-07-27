# ADR 0006: Motor de Workflow Durable para Coordinación de Procesos

## Estatus
Aceptado

## Fecha
2026-07-26

## Contexto
Los pipelines de procesamiento de video involucran operaciones de larga duración (transcripción, renderización de media, análisis semántico, verificación de QA) que son propensas a fallos en cualquier punto del ciclo de vida. 

Para mantener la resiliencia y confiabilidad del sistema **Multiagent Video Studio**, la orquestación del flujo de trabajo debe cumplir con los siguientes requisitos:

- **Reanudación tras fallos (Durable Execution):** Recuperarse de caídas o reinicios de servidores/workers sin volver a ejecutar los pasos que ya fueron completados exitosamente.
- **Manejo diferenciado de errores:** Distinguir claramente entre errores transitorios (caídas de red, límites de tasa de APIs / *rate limits*) y errores permanentes (corrupción de archivos de media, esquemas o parámetros inválidos).
- **Puntos de aprobación humana (*Human-in-the-loop Gates*):** Permitir pausar el flujo de trabajo de manera indefinida y reactivarlo cuando un usuario o agente autorice el siguiente paso.
- **Puntos de control (*Checkpoints*):** Registrar el progreso y estado intermedio para permitir la recuperación inmediata sin pérdida de contexto.
- **Soporte de cancelación:** Permitir abortar ejecuciones de flujos de trabajo de forma limpia en cualquier etapa sin dejar recursos bloqueados.
- **Sin estado en memoria del servidor web:** El estado oficial del proceso no debe residir en la memoria volátil del servidor web ni en conversaciones de agentes efímeros.

## Decisión

1. **Adopción de Temporal como motor de workflow durable:** Se selecciona Temporal como la plataforma oficial de orquestación de flujos de trabajo durables (*durable workflow engine*).
2. **Lógica de Workflow Determinista:** El código dentro de los flujos de trabajo (*workflows*) debe ser estrictamente determinista (sin operaciones de I/O directas, sin generación de números aleatorios, sin llamadas al reloj del sistema no deterministas ni acceso directo a red o disco).
3. **Encapsulamiento de I/O en Activities:** Todas las operaciones no deterministas y de I/O (ejecución de FFmpeg, llamadas a APIs externas, inferencia de modelos LLM/VLM, persistencia en base de datos) se ejecutan exclusivamente dentro de *Temporal Activities*.
4. **Timeouts, Retry Policies y Heartbeats en Activities:** Cada *Activity* debe configurar de forma explícita sus límites de tiempo (*timeouts*), políticas de reintento (*Retry Policies*) y reportar latidos (*heartbeats*) periódicos para operaciones extensas (como renders de video pesados o transcripciones largas).
5. **Estrategia de Manejo de Errores:**
   - **Errores transitorios:** Se reintentan automáticamente aplicando retroceso exponencial con fluctuación (*exponential backoff with jitter*).
   - **Errores permanentes:** Fallan inmediatamente lanzando excepciones no reintentables (*non-retryable application errors*), llevando el workflow a un estado terminal de fallo.
6. **Aprobación Humana mediante Signals:** Las decisiones de aprobación e interacción humana se implementan de forma nativa utilizando *Temporal Signals*, permitiendo al workflow suspender su ejecución (*await*) sin consumir recursos computacionales hasta recibir la señal correspondiente.
7. **Persistencia de Checkpoints en Temporal Server:** Los puntos de control (*checkpoints*) y el estado del workflow se almacenan como estado del flujo de trabajo en el servidor de Temporal. Únicamente se persisten referencias, hashes e IDs de artefactos, nunca archivos binarios de media directos.
8. **Máquina de Estados de Workflow:** El pipeline de edición sigue un flujo explícito de estados deterministas:

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> INGESTING
    INGESTING --> MEDIA_VALIDATED
    MEDIA_VALIDATED --> NORMALIZING
    NORMALIZING --> MEDIA_READY
    MEDIA_READY --> CONTENT_ANALYSIS
    CONTENT_ANALYSIS --> CONTENT_UNDERSTOOD
    CONTENT_UNDERSTOOD --> EDITORIAL_PLANNING
    EDITORIAL_PLANNING --> ROUGH_CUT_RENDERING
    ROUGH_CUT_RENDERING --> ROUGH_CUT_REVIEW
    ROUGH_CUT_REVIEW --> SUBTITLE_EDITING
    SUBTITLE_EDITING --> VISUAL_AND_AUDIO_PLANNING
    VISUAL_AND_AUDIO_PLANNING --> FINISHING
    FINISHING --> MASTER_RENDERING
    MASTER_RENDERING --> TECHNICAL_QA
    TECHNICAL_QA --> PERCEPTUAL_QA
    PERCEPTUAL_QA --> WAITING_HUMAN
    WAITING_HUMAN --> DELIVERY_RENDERING
    DELIVERY_RENDERING --> DELIVERED
    DELIVERED --> [*]

    INGESTING --> FAILED_RETRYABLE
    NORMALIZING --> FAILED_RETRYABLE
    ROUGH_CUT_RENDERING --> FAILED_RETRYABLE
    MASTER_RENDERING --> FAILED_RETRYABLE
    DELIVERY_RENDERING --> FAILED_RETRYABLE
    FAILED_RETRYABLE --> INGESTING : Auto-retry backoff

    TECHNICAL_QA --> FAILED_PERMANENT : Threshold violated
    PERCEPTUAL_QA --> FAILED_PERMANENT : Critical artifact
    MEDIA_VALIDATED --> FAILED_PERMANENT : Invalid Codec/Container

    WAITING_HUMAN --> BLOCKED : Escalated conflict
    BLOCKED --> EDITORIAL_PLANNING : Resolved by Human/Director

    CREATED --> CANCELLED : User cancel signal
    WAITING_HUMAN --> CANCELLED : User cancel signal
```

### Flujo Principal de Estados:
`CREATED` → `INGESTING` → `MEDIA_VALIDATED` → `NORMALIZING` → `MEDIA_READY` → `CONTENT_ANALYSIS` → `CONTENT_UNDERSTOOD` → `EDITORIAL_PLANNING` → `ROUGH_CUT_RENDERING` → `ROUGH_CUT_REVIEW` → `SUBTITLE_EDITING` → `VISUAL_AND_AUDIO_PLANNING` → `FINISHING` → `MASTER_RENDERING` → `TECHNICAL_QA` → `PERCEPTUAL_QA` → `WAITING_HUMAN` → `DELIVERY_RENDERING` → `DELIVERED`

### Estados Adicionales y de Excepción:
- **FAILED_RETRYABLE:** Fallo por error de red o timeout en *Activity*, en proceso de reintento con backoff.
- **FAILED_PERMANENT:** Fallo no recuperable por violación de reglas o datos corruptos.
- **BLOCKED:** Bloqueo por conflicto semántico o falta de consenso entre agentes, requiriendo intervención.
- **CANCELLED:** Ejecución cancelada explícitamente por el usuario.

## Consecuencias

### Positivas
- **Resiliencia ante caídas:** Los proyectos sobreviven al colapso de workers, reinicios de contenedores o despliegues sin perder el progreso ni repetir actividades completadas (como renders o transcripciones).
- **Máquina de estados explícita:** Transiciones transparentes y auditables de cada fase del proyecto con estados claramente definidos.
- **Soporte nativo de Human-in-the-Loop:** Capacidad de suspender ejecuciones por tiempo indefinido esperando decisiones humanas mediante *Signals*, sin consumo de CPU ni hilos bloqueados.

### Negativas / Desafíos
- **Complejidad de infraestructura:** Requiere desplegar y mantener la infraestructura de Temporal Server y sus dependencias.
- **Curva de aprendizaje:** El equipo de desarrollo debe comprender y aplicar los conceptos de determinismo en workflows de Temporal.
- **Dependencia en desarrollo local:** El desarrollo local requiere ejecutar un servidor local de Temporal.

## Alternativas Rechazadas

1. **Celery + Redis:**
   - *Razón de rechazo:* Sin estado durable nativo; pérdida de tareas e información de progreso ante caídas de workers o reinicios del sistema.
2. **Máquina de Estados personalizada en PostgreSQL:**
   - *Razón de rechazo:* Reinventaría el motor de flujos de trabajo; carece de soporte nativo para latidos (*heartbeats*), temporizadores distribuidos y señales inter-proceso.
3. **AWS Step Functions:**
   - *Razón de rechazo:* Bloqueo de proveedor (*vendor lock-in*) y falta de idoneidad para entornos de desarrollo local e integraciones offline.
4. **Cola de Tareas Simple:**
   - *Razón de rechazo:* Sin capacidad de reanudación fina (*resume capability*) ni soporte para señales humanas asíncronas.
5. **Airflow:**
   - *Razón de rechazo:* Diseñado principalmente para pipelines de datos batch y DAGs estáticos, no para flujos interactivos continuos con puertas de aprobación humana (*human gates*).

## Decisiones Pendientes

- **Versión exacta del SDK de Temporal (Python vs Go workers):** Pendiente de evaluación técnica según los requerimientos de integración de los workers.
- **Despliegue Temporal Cloud vs Self-hosted:** Pendiente de análisis de costos operacionales frente a presupuesto de infraestructura.
- **Valores por defecto de Timeouts en Activities:** Se definirán detalladamente durante la implementación del Prompt 7.
