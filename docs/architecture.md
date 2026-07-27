# Arquitectura Principal: Multiagent Video Studio

## 1. System Overview

El **Multiagent Video Studio** es un sistema determinista de flujo de trabajo audiovisual asistido por agentes de Inteligencia Artificial. Su objetivo es orquestar un proceso de edición de video predecible, escalable y auditable, donde la creatividad y el análisis están impulsados por agentes cognitivos, pero la ejecución y el estado oficial están estrictamente controlados por componentes deterministas (workers y servicios).

**Principios Core:**
- **Determinismo audiovisual:** El resultado audiovisual debe ser predecible y reproducible.
- **Roles estrictos:** Los agentes deciden; los *skills* encapsulan procedimientos; los *workers* ejecutan; los validadores verifican.
- **Inmutabilidad del material original:** Ningún agente puede sobrescribir archivos originales, los cuales son de solo lectura y se identifican por su hash.
- **Representación editorial oficial:** OpenTimelineIO (OTIO) es la fuente única de verdad editorial.
- **Seguridad y Trazabilidad:** Cada acción deja un *trace*. No se permite ejecución arbitraria de shell.

---

## 2. Architectural Layers

### Control Plane (Plano de Control)
Este plano gestiona la estrategia global, el enrutamiento y las políticas del sistema.
- **Director Agent (Director de Producción):** Toma decisiones estratégicas sobre el tono, la duración y determina las capacidades (*capabilities*) necesarias para el proyecto.
- **Agent Router:** Orquesta y despacha tareas hacia los agentes cognitivos apropiados según la especialidad requerida.
- **Skill Router:** Enruta la ejecución de habilidades. Prioriza reglas deterministas; la clasificación mediante modelos de lenguaje solo se utiliza cuando las reglas directas fallan.
- **Policy Engine:** Controla los presupuestos globales del sistema (tokens, llamadas a APIs, número de agentes concurrentes, número de *renders*) y establece los límites.
- **Budget Manager:** Realiza el seguimiento de costos en tiempo real y hace cumplir las restricciones presupuestarias.
- **Human Review Gateway:** Punto de escalamiento para decisiones con alto riesgo semántico que requieren aprobación humana.
- **Conflict Resolver:** Maneja estructuras de conflicto fuertemente tipadas (*typed conflict structures*), intentando una ronda de resolución automática antes de escalar.

### Cognitive Plane (Plano Cognitivo)
Los agentes que conforman la fuerza de trabajo intelectual. Todos los agentes son **efímeros**, sin estado persistente entre ejecuciones, y existe un límite estricto de **máximo 2 agentes de razonamiento concurrentes**.
- **Narrative Editor Agent (Editor Narrativo):** Genera propuestas editoriales basándose en la evidencia y el análisis del material.
- **Subtitle Linguistic Editor Agent (Editor Lingüístico de Subtítulos):** Se encarga exclusivamente de la edición del `display_text`, garantizando claridad y estilo lingüístico.
- **Visual Designer Agent (Diseñador Visual):** Crea y gestiona componentes visuales como *captions*, *lower thirds* y *overlays*. **Importante:** No puede modificar la redacción del texto ya aprobado.
- **Audio Designer Agent (Diseñador de Audio):** Elabora planes de audio, mezcla y diseño sonoro.
- **QA Agent (Agente de QA):** Realiza evaluaciones de calidad ciegas (*blind quality assessment*) sobre las propuestas y resultados.
- **Finishing Specialist Agent (Especialista Condicional de Acabado):** Interviene bajo condiciones específicas para dar el pulido final al proyecto.

### State Plane (Plano de Estado)
El estado oficial del sistema vive **FUERA** de las conversaciones de los agentes.
- **PostgreSQL:** Almacena el estado relacional del proyecto, manifiestos, configuraciones y metadata.
- **Object Store (MinIO/S3):** Almacenamiento inmutable para todos los *media artifacts* (originales, proxies, renders finales).
- **OpenTimelineIO (OTIO) Files:** La representación editorial oficial y fuente de verdad.
- **Temporal (Workflow Engine):** Orquesta el estado de los flujos de trabajo (*workflow state*) y gestiona los *checkpoints*.

### Skills Layer (Capa de Skills)
Los agentes interactúan con el sistema únicamente a través de estas habilidades, expuestas como funciones tipadas.
- **Official Upstream Skills:** `Video Use`, `HyperFrames`, `Remotion`.
- **Own Adapters:** `video-use-adapter`, `hyperframes-adapter`, `remotion-adapter`. Estos adaptadores son delgados y se encargan de la traducción de contratos, validación de permisos, normalización de errores y *tracing*.
- **Own Skills:** Habilidades internas específicas de dominio como `subtitle-language-editing`, `subtitle-semantic-validation`, `caption-layout`, `timeline-proposal`, `render-qa`.

### Deterministic Workers (Ejecutores Deterministas)
Los *workers* se encargan de la ejecución técnica de bajo nivel. **Todos los workers deben ser idempotentes**.
- **Ingest & Pre-processing:** *Asset Ingest*, cálculo de hashes, inspección con `FFprobe`, normalización y generación de proxies.
- **Audio Processing:** Análisis de audio, procesamiento con `FFmpeg Audio` y validación de *Loudness*.
- **Render & Layout:** *Caption Layout* y *Render Workers*.
- **Restricción de Ejecución:** Todas las ejecuciones de herramientas externas (como FFmpeg) se realizan mediante listas de argumentos seguros (`argument lists`), **NUNCA** utilizando `shell=True`.

### Validators (Validadores)
Aseguran que los artefactos generados cumplan con las reglas del sistema.
- **Technical QA:** Verifica parámetros técnicos (códecs, resolución, *loudness*, *true peak*).
- **Semantic QA:** Garantiza la preservación del significado entre el `source_text` literal y el `display_text` editado.
- **Linguistic QA:** Valida ortografía, puntuación, tratamiento de nombres propios y formato de números.
- **Perceptual QA:** Evalúa el confort visual, la legibilidad y el ritmo de los elementos en pantalla.

---

## 3. Key Services

El sistema delega el control de la verdad a servicios críticos aislados:

- **Timeline Commit Service:** Es el **ÚNICO** componente con permisos de escritura sobre la línea de tiempo oficial (OTIO). Utiliza concurrencia optimista (*optimistic concurrency*), commits atómicos y almacena *diffs* versionados. Ningún agente puede modificar directamente el timeline.
- **Subtitle Authority Service:** Única autoridad para la publicación de subtítulos. Maneja un modelo de texto dual (`source_text` inmutable vs `display_text` editado) y mantiene el *lineage tracking* para asegurar que el texto visual mantenga siempre los enlaces a las palabras de origen.
- **Context Router:** Gestiona el contexto entregado a los agentes. Envía referencias (no archivos crudos) manteniendo contexto local, limita el número máximo de *keyframes/segments* y asegura que cada tarea comience con una nueva sesión.

---

## 4. Observability

La observabilidad es un requerimiento fundamental de la arquitectura:
- **Trace Chain:** Existe una trazabilidad completa a lo largo del sistema: `project` → `workflow` → `stage` → `agent run` → `skill invocation` → `worker` → `artifact` → `validation` → `approval`.
- **Structured Logging:** Todos los logs son estructurados y deben incluir invariablemente `trace_id`, `project_id` y `timeline_version`.
- **Privacidad y Seguridad:** Bajo ninguna circunstancia se permite la inclusión de secretos, credenciales, transcripciones sensibles o datos reales de video en los logs, traces o en sistemas de control de versiones (Git).

---

## 5. Failure Recovery

El sistema está diseñado para ser resiliente:
- **Durable Execution:** Uso de Temporal como motor de *workflow* para mantener *checkpoints* duraderos.
- **Retry Policies:** Políticas de reintento diferenciadas según el tipo de error (*transient* vs *permanent*).
- **Heartbeats:** Obligatorios para trabajos largos (*long jobs*) para detectar bloqueos.
- **Cancellation Support:** Soporte nativo para cancelar tareas y flujos de trabajo en progreso.
- **Human Signals:** Puntos de entrada para la intervención y aprobación humana en las compuertas de seguridad (*approval gates*).

---

## 6. Autonomy Limits

Las reglas inquebrantables que limitan la autonomía de los agentes:
- Los agentes **NO PUEDEN** escribir en el *timeline* directamente (solo a través de propuestas al Timeline Commit Service).
- Los agentes **NO PUEDEN** sobrescribir archivos originales bajo ninguna circunstancia.
- Los agentes **NO PUEDEN** ejecutar comandos de shell arbitrarios.
- El Visual Designer Agent **NO PUEDE** cambiar la redacción de un texto que ya fue aprobado.
- La transcripción literal original **NUNCA** se sobrescribe.
- Las tareas clasificadas con alto riesgo semántico exigen revisión humana ineludible.
- Se limita la capacidad a un **máximo de 2 agentes de razonamiento concurrentes**.
- Las herramientas de upstream (Video Use, HyperFrames, Remotion) deben consumirse exclusivamente vía sus habilidades y adaptadores oficiales, nunca recreadas.

---

## 7. Security Boundaries

- **Materiales inmutables:** Los archivos originales son siempre de solo lectura y se rastrean mediante validación por hash.
- **Workspace Isolation:** Cada proyecto cuenta con un entorno de trabajo aislado para evitar filtraciones de datos entre producciones.
- **Tool Allowlists:** Cada agente opera bajo una lista de permisos estricta (*allowlist*) de herramientas.
- **Path Traversal Protection:** Todas las rutas de archivos están sanitizadas y validadas contra intentos de *path traversal*.
- **No Secrets in Git/Logs:** Prevención automatizada de fugas de secretos.

---

## 8. Diagramas de Arquitectura

### 1. General Architecture Diagram

```mermaid
flowchart TD
    %% Define Layers
    subgraph Control Plane
        DA[Director Agent]
        AR[Agent Router]
        SR[Skill Router]
        PE[Policy Engine]
        BM[Budget Manager]
        HRG[Human Review Gateway]
        CR[Conflict Resolver]
    end

    subgraph Cognitive Plane
        NEA[Narrative Editor]
        SLEA[Subtitle Linguistic Editor]
        VDA[Visual Designer]
        ADA[Audio Designer]
        QAA[QA Agent]
        FSA[Finishing Specialist]
    end

    subgraph Skills Layer
        VUA[video-use-adapter]
        HFA[hyperframes-adapter]
        RMA[remotion-adapter]
        OS[Own Skills]
    end

    subgraph Validators
        TQA[Technical QA]
        SQA[Semantic QA]
        LQA[Linguistic QA]
        PQA[Perceptual QA]
    end

    subgraph State Plane
        PG[(PostgreSQL)]
        S3[(Object Store)]
        OTIO[OpenTimelineIO]
        WF[Temporal Workflow Engine]
    end

    subgraph Key Services
        TCS[Timeline Commit Service]
        SAS[Subtitle Authority Service]
        CX[Context Router]
    end

    subgraph Workers
        IDW[Ingest & Pre-process]
        APW[Audio Processing]
        RW[Render & Layout]
    end

    %% Relationships
    DA --> AR
    DA --> PE
    PE --> BM
    AR --> NEA & SLEA & VDA & ADA & QAA & FSA
    
    NEA & SLEA & VDA & ADA & QAA & FSA --> SR
    SR --> VUA & HFA & RMA & OS
    
    OS --> TCS & SAS & CX
    VUA & HFA & RMA --> RW & APW & IDW
    
    TCS --> OTIO
    TCS --> PG
    SAS --> PG
    
    RW & APW & IDW --> S3
    RW & APW & IDW --> TQA & PQA
    SLEA & VDA --> SQA & LQA
    
    WF -.-> Control Plane
    WF -.-> State Plane
    
    CR --> HRG
```

### 2. End-to-End Flow Diagram

```mermaid
sequenceDiagram
    participant User
    participant System as Temporal Workflow
    participant Ingest as Workers (Ingest)
    participant Data as State (S3 / DB)
    participant Control as Control Plane
    participant Agent as Cognitive Plane
    participant Skills as Skills Layer
    participant TCS as Timeline Commit Service

    User->>System: Submit Raw Media
    System->>Ingest: Trigger Ingest Pipeline
    Ingest->>Data: Save Original, Hash, Generate Proxies
    Data-->>System: Ingest Complete
    
    System->>Control: Initialize Project (Director Agent)
    Control->>Control: Check Budget & Policies
    Control->>Agent: Route to Narrative Editor
    
    Agent->>Skills: Request Analysis (Own Skills / Context Router)
    Skills-->>Agent: Evidence & Context
    
    Agent->>Skills: Propose Narrative Cut
    Skills->>TCS: Submit OTIO Commit Proposal
    
    TCS->>TCS: Optimistic Concurrency Check
    TCS->>Data: Persist OTIO Version
    Data-->>TCS: Commit Accepted
    
    System->>Agent: Route to Subtitle Linguistic Editor
    Agent->>Skills: Edit display_text
    Skills->>Data: Call Subtitle Authority Service (Update Dual-Text)
    
    System->>Agent: Route to Visual/Audio Designers
    Agent->>Skills: Request Layout & Render (remotion-adapter)
    Skills->>Workers (Render): Execute Deterministic Render
    Workers (Render)->>Validators: Technical & Perceptual QA
    Validators-->>System: Pass / Fail
    
    alt If Validations Fail
        System->>Control: Escalate via Conflict Resolver
    else Validations Pass
        System->>Agent: Finishing Specialist Polish
        Agent->>TCS: Final Commit
        System->>User: Deliver Final Video
    end
```
