# ADR 0005: Timeline Commit Service como Único Escritor del Timeline

* **Estado:** Aprobado
* **Fecha:** 2026-07-26
* **Autores:** Arquitectura Multi-Agent Video Studio
* **Revisores:** Director de Producción, Agente de QA

---

## Contexto

En el sistema `multiagent-video-studio`, múltiples agentes especializados (como el Narrative Editor, Visual Designer y Audio Designer) y skills automatizadas operan concurrentemente para evaluar, proponer y refinar cambios sobre la línea de tiempo del proyecto. La línea de tiempo oficial está representada bajo el estándar de la industria **OpenTimelineIO (OTIO)**.

Permitir que múltiples agentes o servicios modifiquen de forma directa y concurrente el archivo u objeto OTIO oficial genera serias deficiencias técnicas y riesgos operativos:

1. **Condiciones de Carrera y Pérdida de Actualizaciones (Race Conditions & Lost Updates):** Dos agentes escribiendo simultáneamente causan la sobrescritura silenciosa de cambios o la corrupción estructural del archivo OTIO.
2. **Falta de Trazabilidad y Auditoría:** Imposibilidad de atribuir autoría precisa sobre quién realizó un corte determinado, aplicó un efecto o modificó la sincronización.
3. **Sin Detección de Conflictos Semánticos:** Imposibilidad de verificar si una modificación narrativa entra en colisión con una composición de video o una pista de audio previamente aprobada.
4. **Ausencia de Capacidad de Reversión (Rollback):** Sin un registro centralizado y versionado de cambios, resulta impráctico o imposible restaurar el timeline a un estado anterior seguro.
5. **Sin Propagación Granular de Invalidaciones:** Cuando la línea de tiempo cambia, los artefactos derivados (subtítulos, renders locales de video, mezclas de audio) deben invalidarse de manera selectiva. Sin un punto central de emisión de commits, no existe un mecanismo determinista para disparar dicha cascada de invalidación.

---

## Decisión

Adoptar un patrón de **Escritor Único (Single-Writer Pattern)** mediante un servicio centralizado denominado **Timeline Commit Service (TCS)**.

Se establecen las siguientes reglas operativas e infraestructurales:

1. **Exclusividad Absoluta de Escritura:**
   El **Timeline Commit Service (TCS)** es el *ÚNICO* componente del sistema con autorización para modificar el archivo/estado oficial del timeline OTIO. Ningún agente, skill o worker posee permisos directos de escritura sobre la línea de tiempo oficial.

2. **Propuestas Editoriales (`EditorialProposal`):**
   Cualquier agente o skill que requiera efectuar un cambio en la línea de tiempo debe generar y enviar un objeto `EditorialProposal` al TCS. Este objeto debe incluir un conjunto de operaciones atómicas fuertemente tipadas (`TimelineOperation[]`).

3. **Concurrencia Optimista (`base_timeline_version`):**
   Toda `EditorialProposal` debe indicar explícitamente la versión base sobre la cual el agente construyó sus modificaciones (`base_timeline_version`).

4. **Validación Previa al Commit:**
   Antes de aplicar los cambios, el TCS valida:
   * **Integridad Sintáctica:** Que las operaciones cumplan con la especificación OTIO.
   * **Validez Semántica:** Que no existan solapamientos inválidos, clips con duración negativa o referencias a assets inexistentes.
   * **Consistencia de Versión:** Que la `base_timeline_version` coincida con la versión actual del timeline.

5. **Atomidad del Commit:**
   Cada commit se ejecuta bajo el principio de todo o nada (all-or-nothing). Si una sola operación dentro de la propuesta falla la validación, toda la propuesta es rechazada y el timeline permanece inalterado.

6. **Inmutabilidad y Versionado Secuencial:**
   Cada commit exitoso genera un nuevo estado inmutable del timeline y hace avanzar secuencialmente la versión oficial (`v1`, `v2`, `v3`, ...).

7. **Registro de Auditoría y Diffing:**
   El TCS almacena en el registro de auditoría el delta exacto (`TimelineDiff`), el ID del autor (agente o servicio) y la justificación del cambio para cada versión generada.

8. **Gestión de Versiones Obsoletas (Stale Version Rejection):**
   Si la `base_timeline_version` de una propuesta es inferior a la versión actual gestionada por el TCS, la propuesta es rechazada inmediatamente con error `STALE_BASE_VERSION`. El agente emisor debe leer la versión más reciente del timeline (`re-read`), resolver el conflicto localmente y volver a someter la propuesta (`re-propose`).

9. **Cascada de Invalidaciones Reversibles:**
   Inmediatamente después de aplicar un commit exitoso, el TCS emite eventos de invalidación dirigidos a los subsistemas correspondientes, garantizando la regeneración oportuna de artefactos derivados:

| Tipo de Cambio | Áreas Afectadas | Artefactos Invalidados / Tareas Desparadas |
| :--- | :--- | :--- |
| **Cambio Editorial** | Cortes, reordenamiento, trimming de clips | Subtítulos, timing de audio, render local |
| **Cambio de Texto** | Correcciones ortográficas o de estilo en leyendas | Layout de subtítulos, render de captions, QA lingüístico |
| **Cambio de Timing** | Ajustes finos de in/out points en subtítulos | Render de captions, QA de sincronía |
| **Cambio Visual** | Transiciones, efectos, composiciones HyperFrames/Remotion | Render local, QA visual |
| **Cambio de Audio** | Volumen, ecualización, música de fondo, locución | Mezcla de audio, QA de sonoridad (Loudness QA), Master final |

---

## Flujo Arquitectónico de Commit

```mermaid
sequenceDiagram
    autonumber
    participant Agente as Agente (e.g., Narrative Editor)
    participant TCS as Timeline Commit Service (TCS)
    participant OTIO as OTIO Official Store
    participant Bus as Event Bus / Invalidation Cascade

    Agente->>TCS: submitProposal(EditorialProposal { base_timeline_version: 3, operations: [...] })
    
    rect rgb(240, 240, 240)
        note over TCS: Validación de Transacción
        TCS->>TCS: Verificar base_timeline_version == current_version (3)
        TCS->>TCS: Validar integridad OTIO & reglas semánticas
    end

    alt Validación Exitosa
        TCS->>OTIO: Escribir nueva versión inmutable (v4)
        TCS-->>Agente: ProposalAcceptedResponse { new_version: 4, commit_id: "tx-892" }
        TCS->>Bus: publish(TimelineCommittedEvent { version: 4, change_type: "EDITORIAL" })
        Bus->>Bus: Disparar Cascada de Invalidaciones (captions, audio timing, local render)
    else Versión Obsoleta (Stale Version)
        TCS-->>Agente: ProposalRejectedResponse { error: "STALE_BASE_VERSION", current_version: 4 }
        note over Agente: Re-read timeline v4, re-evaluar y re-propose
    else Falla de Validación Semántica
        TCS-->>Agente: ProposalRejectedResponse { error: "INVALID_OPERATIONS", details: [...] }
    end
```

---

## Consecuencias

### Positivas

* **Garantía de Consistencia:** Imposibilidad estructural de condiciones de carrera o escrituras simultáneas sobre el timeline OTIO.
* **Auditoría Completa:** Registro inmutable de cada decisión editorial, identificando con precisión el agente o proceso autor de cada modificación.
* **Capacidad de Rollback:** Facilidad para revertir el estado del proyecto a cualquier versión previa registrada en el historial inmutable.
* **Invalidación Determinista:** Re-procesamiento eficiente de renders y subtítulos al gatillar únicamente las tareas afectadas según el tipo de cambio.
* **Alineación Normativa:** Cumplimiento directo de las Reglas Arquitectónicas Núcleo 3 (*No agent may directly modify the official timeline*), 7 (*OpenTimelineIO is the official editorial representation*) y 8 (*Timeline Commit Service is the ONLY writer of the timeline*).

### Negativas / Riesgos Mitigados

* **Cuello de Botella Centralizado:** El TCS procesa las propuestas de forma serializada.
  * *Mitigación:* La fase de validación y aplicación en memoria se diseña para ejecutarse en milisegundos (<50ms).
* **Manejo de Reintentos en Agentes:** Los agentes deben incluir lógica de manejo de rechazos cuando su versión base queda desactualizada.
  * *Mitigación:* Exposición de un cliente SDK para agentes que abstrae el ciclo de `re-read` y `re-propose` de forma transparente.

---

## Alternativas Consideradas y Rechazadas

1. **Multi-writer con Bloqueos Distribuidos (Locks por Pista/Sección):**
   * *Razones de rechazo:* Incurre en alta complejidad de coordinación distribuida, riesgo elevado de bloqueos mutuos (deadlocks) entre agentes y fragilidad ante caídas de agentes que dejen recursos bloqueados.

2. **Last-Write-Wins (LWW):**
   * *Razones de rechazo:* Provoca la pérdida silenciosa de modificaciones editoriales legítimas al sobrescribir arbitrariamente cambios paralelos sin validación semántica previa.

3. **Línea de Tiempo basada en CRDT (Conflict-free Replicated Data Type):**
   * *Razones de rechazo:* Complejidad de implementación desproporcionada para el dominio de edición de video, además de que el estándar de la industria OpenTimelineIO (OTIO) no posee una estructura de datos nativamente compatible con CRDT.

4. **Escrituras Directas por Agente con Fusión Posterior (Post-hoc Merge):**
   * *Razones de rechazo:* Incapacidad para detectar conflictos semánticos (e.g. solapamientos visuales o inconsistencias de audio) antes de comprometer el estado del archivo, resultando en estados corruptos difíciles de reparar.
