# ADR 0004: Modelo Dual de Texto para Subtítulos

## Estado
**Aprobado (Approved)**

## Fecha
2026-07-26

## Contexto

En los flujos de trabajo de edición de video, los subtítulos y *captions* cumplen un propósito dual:
1. Representar exactamente lo que fue dicho en el audio original (transcripción literal ASR - *Automatic Speech Recognition*).
2. Proporcionar una presentación editorial optimizada para la lectura en pantalla (*display/editorial text*).

En flujos de trabajo tradicionales, la transcripción original suele ser modificada directamente (*in-place edit*), destruyendo la versión primaria de los datos. Esta sobrescritura impide la verificación posterior de precisión y linaje. En contenidos audiovisuales con declaraciones legales, médicas, corporativas o informativas factuales, alterar o borrar el texto de origen sin auditabilidad representa un riesgo crítico de alucinación, tergiversación o pérdida de contexto original.

Adicionalmente, cuando agentes automáticos de diseño visual o edición intervienen en la línea de tiempo, existe el riesgo de que alteren arbitrariamente el texto o desconecten las palabras mostradas en pantalla de sus marcas de tiempo (*timestamps*) originales.

Por lo tanto, se requiere un modelo de datos robusto que separe de manera tajante la verdad transcrita inmutable de la presentación visual editada, garantizando un rastreo de linaje (*lineage tracking*) completo desde el audio hasta el *render* final.

---

## Decisión

Adoptar un **Modelo Dual de Texto** para la entidad `SubtitleUnit`, gestionado de forma exclusiva por el **Subtitle Authority Service**. Cada `SubtitleUnit` mantendrá de forma explícita 8 capas de datos estructuradas e independientes:

### 1. Campos del Modelo de Datos `SubtitleUnit`

1. **`source_text`** (*string*): Transcripción literal ASR original. Es **INMUTABLE** tras su creación inicial y nunca puede ser sobrescrito ni modificado por ningún agente o proceso.
2. **`source_word_ids`** (*string[]*): Lista de identificadores únicos asignados a cada palabra del `Transcript` original, vinculando cada término con sus timestamps (`start_time`, `end_time`) y puntuación de confianza ASR.
3. **`normalized_text`** (*string*): Versión limpia del texto donde se eliminan muletillas o palabras de relleno (*filler words*) marcadas expresamente como removibles sin alterar la estructura gramatical primaria.
4. **`display_text`** (*string*): Texto procesado que se mostrará visualmente en pantalla. **Solo** puede ser editado por el agente cognitivo **Subtitle Linguistic Editor**.
5. **`canonical_meaning`** (*SemanticFingerprint*): Huella dactilar semántica (*semantic fingerprint* o *embedding* de intención) calculada sobre el `source_text`, utilizada para la detección automática de desviaciones o pérdidas de significado.
6. **`changes[]`** (*SubtitleEditRecord[]*): Registro completo e inmutable de auditoría (*audit trail*) que documenta cada modificación realizada sobre el texto, indicando el agente responsable, la justificación, la diferencia (*diff*) y el timestamp del cambio.
7. **`semantic_risk`** (*"low" | "medium" | "high"*): Nivel de riesgo semántico evaluado automáticamente mediante la comparación de `display_text` frente a `canonical_meaning`.
8. **`approvals[]`** (*ApprovalRecord[]*): Historial de aprobaciones formales registradas (quién aprobó qué versión de `display_text`, bajo qué rol y en qué timestamp).

---

### 2. Reglas Clave y Restricciones de Dominio

- **Inmutabilidad Absoluta de Transcripción:** `source_text` NUNCA se sobrescribe bajo ninguna circunstancia. La transcripción original de ASR se mantiene intacta como referencia de auditoría y verdad histórica.
- **Trazabilidad Mandatoria:** Todo `display_text` debe estar estrictamente trazado hacia sus correspondientes `source_word_ids` o, en su defecto, estar marcado explícitamente con la propiedad `editorial_caption = true`.
- **Validación Semántica Obligatoria:** El componente **Semantic Validator** compara de manera automatizada `display_text` contra `canonical_meaning`. Si la similitud semántica cae por debajo de los umbrales de tolerancia, la unidad es marcada con riesgo semántico elevado.
- **Aislamiento de Responsabilidad Visual:** El agente **Visual Designer** puede aplicar estilos, animaciones, fuentes, colores y disposición espacial (*layout*), pero tiene **PROHIBIDO** modificar el contenido del texto en `display_text`.
- **Escalamiento de Alto Riesgo:** Toda unidad clasificada con `semantic_risk = "high"` o que altere elementos protegidos debe ser enviada al **Human Review Gateway** para aprobación humana explícita antes del *commit* oficial en la línea de tiempo OpenTimelineIO (OTIO).
- **Protección de Elementos Sensibles:** Se declaran como **elementos protegidos** (*protected elements*) los cuales desencadenan validaciones estrictas y alerta de riesgo ante cualquier modificación:
  - Nombres propios (*proper nouns*)
  - Entidades nombradas (*entities*)
  - Fechas (*dates*)
  - Números y cantidades (*numbers*)
  - Monedas y valores financieros (*currencies*)
  - Negaciones (*negations*)
  - Condicionales (*conditionals*)
  - Atribuciones de citas (*attributions*)
  - Grados de certeza o modalidad (*certainty degrees*)
  - Términos técnicos, legales o médicos (*technical/legal/medical terms*)

---

### 3. Especificación de Interfaces (TypeScript Contracts)

```typescript
export type SemanticRiskLevel = 'low' | 'medium' | 'high';

export interface WordLink {
  word_id: string;
  word: string;
  start_time: number; // segundos en el timeline
  end_time: number;   // segundos en el timeline
  confidence: number; // 0.0 - 1.0
}

export interface SubtitleEditRecord {
  edit_id: string;
  timestamp: string;
  author_agent: string; // ej. 'SubtitleLinguisticEditorAgent'
  previous_display_text: string;
  new_display_text: string;
  rationale: string;
  trace_id: string;
}

export interface ApprovalRecord {
  approval_id: string;
  approver_id: string; // agente o usuario humano
  approver_role: 'QA_Agent' | 'Human_Reviewer' | 'Subtitle_Authority_Service';
  timestamp: string;
  approved_display_text_hash: string;
}

export interface SemanticFingerprint {
  embedding_vector_ref?: string;
  intent_summary: string;
  key_entities: string[];
  protected_terms_present: string[];
}

export interface SubtitleUnit {
  id: string;
  project_id: string;
  segment_id: string;
  editorial_caption: boolean;
  
  // 1. Literal ASR (Inmutable)
  source_text: string;
  
  // 2. Links a palabras de la transcripción
  source_word_ids: string[];
  word_links?: WordLink[];
  
  // 3. Texto normalizado
  normalized_text: string;
  
  // 4. Texto mostrado en pantalla (Edición exclusiva de Subtitle Linguistic Editor)
  display_text: string;
  
  // 5. Huella semántica
  canonical_meaning: SemanticFingerprint;
  
  // 6. Audit Trail
  changes: SubtitleEditRecord[];
  
  // 7. Evaluación de Riesgo
  semantic_risk: SemanticRiskLevel;
  
  // 8. Registro de Aprobaciones
  approvals: ApprovalRecord[];
}
```

---

### 4. Flujo de Transformación y Linaje (Mermaid Diagram)

```mermaid
graph TD
    A["Audio Original (Immutable Media)"] -->|"Worker ASR Ingest"| B["Transcript & Word Timestamps"]
    B -->|"Extract source_text & source_word_ids"| C["SubtitleUnit (Draft)"]
    
    subgraph "Subtitle Authority Service (Domain Control)"
        C -->|"Calculate Semantic Fingerprint"| D["canonical_meaning"]
        C -->|"Filter Fillers"| E["normalized_text"]
        
        E -->|"Subtitle Linguistic Editor Agent"| F["display_text (Edited)"]
        F -->|"Register Audit Record"| G["changes[]"]
    end

    subgraph "Validation & QA Layer"
        F & D -->|"Semantic Validator"| H{"Compare Meaning vs Risk"}
        H -->|"Low / Medium Risk"| I["QA Agent Approval"]
        H -->|"High Risk / Protected Term Edit"| J["Human Review Gateway"]
    end

    I -->|"Approval Registered"| K["approvals[]"]
    J -->|"Human Approved"| K

    subgraph "Timeline & Visual Pipeline"
        K -->|"Subtitle Authority Service"| L["Publish Subtitle Track"]
        L -->|"Visual Designer Agent (Style & Layout Only)"| M["Remotion / Caption Layout Worker"]
        M -->|"Timeline Commit Service"| N["OTIO Official Timeline"]
        N -->|"Render Workers"| O["Final Video Render"]
    end

    style A fill:#f9f9f9,stroke:#333,stroke-width:2px
    style C fill:#e1f5fe,stroke:#0288d1,stroke-width:2px
    style F fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style J fill:#ffebee,stroke:#c62828,stroke-width:2px
    style N fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
```

---

## Consecuencias

### Positivas
- **Linaje Completo (*End-to-End Lineage*):** Trazabilidad 100% transparente desde la señal de audio original (`Audio` → `Words` → `Edits` → `Meaning` → `Timing` → `Layout` → `Render` → `Approval`).
- **Detección Automatizada de Alucinaciones o Desviaciones:** El `Semantic Validator` identifica discrepancias entre `display_text` y `canonical_meaning` antes de la fase de renderizado.
- **Inviolabilidad Contenido vs Estilo:** El agente `Visual Designer` no puede modificar involuntariamente el contenido ni la redacción del texto aprobado.
- **Cumplimiento Legal y Médico:** Protege la integridad de términos sensibles, cifras, negaciones y nombres propios mediante la regla de escalamiento obligatorio para alto riesgo semántico.

### Negativas / Desafíos
- **Mayor Complejidad en el Modelo de Datos:** Aumenta el volumen de metadatos persistidos en PostgreSQL por cada unidad de subtítulo.
- **Overhead de Computación y Validación:** La generación de embeddings/huellas semánticas y las comparaciones automatizadas añaden latencia en la etapa de pre-procesamiento editorial.

### Mitigación de Riesgos
- Almacenamiento eficiente de la auditoría mediante estructuras JSONB en PostgreSQL.
- Evaluación asíncrona de `canonical_meaning` dentro de flujos duraderos de Temporal.

---

## Alternativas Rechazadas

1. **Campo Único de Texto (`text` mutable)**
   - *Razón de rechazo:* Al modificar el texto para adaptarlo al espacio o legibilidad en pantalla, se pierde permanentemente la transcripción literal ASR. Imposibilita la auditoría posterior y no permite verificar si una palabra fue dicha o inferida por el modelo.

2. **Seguimiento basado únicamente en *Diffs* (Git-like text diffs)**
   - *Razón de rechazo:* Los diffs sintácticos (diferencias de caracteres/palabras) no capturan la variación en la intención o el significado. Una diferencia de una sola palabra (ej. de "sí" a "no") representa un cambio mínimo en diff pero un cambio de 180 grados en la semántica.

3. **Revisión Manual Exclusiva sin Validación Semántica de Agente**
   - *Razón de rechazo:* No escala para volúmenes altos de video. Es propenso a fatiga y error humano, y no previene fallas sistémicas provocadas por modificaciones no autorizadas en fases posteriores del pipeline visual.

4. **Publicación Directa del Output ASR como Subtítulo Final**
   - *Razón de rechazo:* Los sistemas ASR incluyen muletillas, errores de reconocimiento fonético, falta de puntuación adecuada para lectura en pantalla y aperturas/cierres de oraciones deficientes, lo que degrada la experiencia de usuario y la calidad editorial.
