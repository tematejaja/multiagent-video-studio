# Data Flow (Flujo de Datos)

Este documento traza cómo la información y los medios se mueven a través del sistema *multiagent-video-studio*, garantizando inmutabilidad, trazabilidad y control de versiones estricto.

## 1. Flujo de Ingesta de Medios

El proceso de ingesta asegura que los medios originales nunca sean modificados y que los agentes trabajen con proxies optimizados.

1. **Video upload**: El usuario sube un archivo.
2. **Asset Ingest Service**: Recibe el archivo y lo procesa.
3. **Hash Service**: Genera un hash criptográfico del archivo original.
4. **FFprobe Inspector**: Extrae los metadatos técnicos.
5. **Media Validation**: Valida formato, codecs y parámetros mínimos.
6. **Normalization Worker**: Estandariza el archivo si es necesario (opcional, creando un derivado).
7. **Proxy Worker**: Genera versiones proxy (menor resolución/bitrate) para consumo de los agentes.
8. **Artifact Registry**: Almacena el proxy y los metadatos.

*   El archivo original (Original) se almacena inmutable y se identifica por su hash.
*   El Proxy se genera para consumo de los agentes.
*   Todos los metadatos se almacenan de forma tipada como `MediaTechnicalMetadata`.

## 2. Flujo de Transcripción

1. **Proxy**: El proxy de audio/video es la fuente de entrada.
2. **Video Use Adapter**: Adaptador oficial que maneja la comunicación con el proveedor.
3. **ASR Provider**: Servicio de reconocimiento de voz (Automatic Speech Recognition).
4. **Transcript**: Se genera una transcripción a nivel de palabra (`word-level`).
5. **Transcript Store**: La transcripción se guarda de forma inmutable.

*   Se preservan los timestamps a nivel de palabra (Word-level timestamps).
*   El texto literal de la transcripción original **nunca** se sobreescribe.
*   El Transcript queda vinculado al hash del asset original y a la versión del timeline.

## 3. Pipeline de Subtítulos (Detallado)

El pipeline de subtítulos es una fuente de la verdad estricta para el contenido textual que se muestra en pantalla.

### Flujo

1. Transcript
2. Subtitle Linguistic Editor (Agente)
3. Semantic Validator
4. Subtitle Authority Service
5. Caption Layout Worker
6. Render

### Estructura de `SubtitleUnit`
Cada `SubtitleUnit` transporta:
*   `source_word_ids` → `source_text` (inmutable)
*   `normalized_text` (limpieza de muletillas)
*   `display_text` (texto editorial, editable **únicamente** por el Subtitle Linguistic Editor)
*   `canonical_meaning` (huella semántica o semantic fingerprint)
*   `changes[]` (audit trail de modificaciones)
*   `semantic_risk` (nivel de riesgo semántico: low/medium/high)
*   `timing` (start, end, vinculado a la versión del timeline)
*   `line_breaks`, `layout`
*   `approvals[]`

### Diagrama: Pipeline de Subtítulos

```mermaid
sequenceDiagram
    participant A as Audio
    participant ASR as ASR Provider
    participant T as Transcript Store
    participant SLE as Subtitle Linguistic Editor
    participant SV as Semantic Validator
    participant SAS as Subtitle Authority Service
    participant CLW as Caption Layout Worker
    participant R as Render

    A->>ASR: Extract Audio
    ASR->>T: Generate word-level Transcript
    T-->>SLE: Read Transcript (source words)
    SLE->>SLE: Edit display_text (Linguistic editing)
    SLE->>SV: Validate canonical_meaning (Meaning validation)
    SV-->>SLE: Validation Result
    SLE->>SAS: Propose SubtitleUnit
    SAS->>SAS: Check approvals & Timing
    SAS->>CLW: Assign Layout
    CLW->>R: Send for Caption Render
    R-->>SAS: Rendered Artifact
    SAS->>SAS: Final Approval
```

## 4. Ciclo de una Propuesta Editorial

Los agentes razonadores no modifican el timeline directamente. Proponen cambios que son validados y aplicados mediante concurrencia optimista.

El **Narrative Editor** lee un segmento del transcript + keyframes + contexto y crea una `EditorialProposal` con:
*   `base_timeline_version`: Versión sobre la cual se calculan los cambios.
*   `scope`: Rango de tiempo afectado.
*   `operations[]`: Lista de operaciones tipadas (`insert`, `remove`, `trim`, `move`, `replace`).
*   `reason_code`: Código de la razón editorial.
*   `evidence_refs`: Referencias a reglas o hallazgos.
*   `confidence`: Nivel de confianza del agente.
*   `semantic_risk`: Riesgo asociado al cambio.
*   `invalidated_dependencies`: Grafo local de invalidación.
*   `idempotency_key`: Llave para garantizar idempotencia.

### Diagrama: Ciclo de Propuesta Editorial

```mermaid
sequenceDiagram
    participant NE as Narrative Editor
    participant PE as Policy Engine
    participant TCS as Timeline Commit Service
    participant V as Version History
    participant I as Invalidation Cascade

    NE->>NE: Create EditorialProposal
    NE->>PE: Submit Proposal
    PE->>PE: Validate against Rules
    PE->>TCS: Approve Proposal
    TCS->>TCS: Check base_timeline_version (Optimistic Concurrency)
    alt Conflict
        TCS-->>NE: Reject (Version mismatch)
    else Success
        TCS->>V: Create new timeline version (OTIO)
        TCS->>I: Trigger Invalidation Cascade
    end
```

## 5. Grafo de Invalidación

Cuando ocurre un cambio en el timeline, se dispara una cascada que invalida los artefactos derivados dependientes.

*   **Editorial change** → Invalida captions, audio timing, local render.
*   **Text change** → Invalida layout, caption render, linguistic QA.
*   **Timing change** → Invalida caption render, sync QA.
*   **Visual change** → Invalida local render, visual QA.
*   **Audio change** → Invalida mix, loudness QA, master.

### Diagrama: Grafo de Invalidación

```mermaid
graph TD
    EC[Editorial Change] --> C[Captions]
    EC --> AT[Audio Timing]
    EC --> LR[Local Render]
    
    TC[Text Change] --> L[Layout]
    TC --> CR[Caption Render]
    TC --> LQ[Linguistic QA]
    
    TiC[Timing Change] --> CR2[Caption Render]
    TiC --> SQ[Sync QA]
    
    VC[Visual Change] --> LR2[Local Render]
    VC --> VQ[Visual QA]
    
    AC[Audio Change] --> M[Mix]
    AC --> LQ2[Loudness QA]
    AC --> MA[Master]
```

## 6. Flujo de Renderizado

El renderizado final es un proceso determinista basado en el timeline consolidado.

1. **Timeline + artifacts**: Entradas validadas y versionadas.
2. **Render Worker**: Ejecuta el render (vía Remotion u otras herramientas de FFmpeg).
3. **Technical QA**: Verifica niveles de audio, bitrates, resolución.
4. **Perceptual QA**: Revisa artefactos visuales, macrobloques (Agente de QA).
5. **Human Review**: Si se supera un umbral de riesgo o por regla, se requiere aprobación humana.
6. **Master**: Se consolida el artefacto final inmutable.
7. **Delivery**: Entrega al destino especificado.

## Manejo de Errores

### Diagrama: Flujo de Errores

```mermaid
flowchart TD
    E[Error Detected] --> C{Classification}
    C -->|Transient/Network| R[Retry with Backoff]
    C -->|Validation/Rule| NE[Notify Origin Agent]
    C -->|Semantic Risk High| H[Escalate to Human]
    C -->|State Conflict| OC[Version Sync / Restart]
    C -->|Fatal/System| F[Halt Workflow & Alert]
    
    R -->|Success| Continue[Continue Flow]
    R -->|Fail Max Retries| F
    NE -->|Correction Submitted| Continue
    H -->|Approved| Continue
    H -->|Rejected| NE
    OC -->|Rebase Success| Continue
```
