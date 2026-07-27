# ADR 0002: OpenTimelineIO como Fuente de Verdad Editorial

## Estado
Aprobado

## Fecha
2026-07-26

## Contexto
El sistema **Multiagent Video Studio** requiere una representación única y autoritativa de la estructura editorial del video (clips, tiempos, tracks y metadatos). En el ecosistema audiovisual utilizado por el sistema, múltiples herramientas (`Video Use`, `HyperFrames`, `Remotion`, `FFmpeg`) poseen sus propias representaciones internas de línea de tiempo (*timeline*).

Sin un formato canónico y centralizado, el estado editorial se fragmentaría a través de las herramientas. Esto generaría inconsistencias en los puntos de corte, desincronización entre tracks de audio y video, e imposibilidad de auditar y hacer seguimiento de las decisiones editoriales propuestas por los agentes cognitivos.

## Decisión
Se adopta **OpenTimelineIO (OTIO)** como la representación editorial oficial y la fuente única de verdad del sistema. Específicamente, se establecen las siguientes reglas de diseño e implementación:

1. **Representación Editorial Oficial:** OpenTimelineIO (OTIO) es la estructura canónica para representar todas las decisiones editoriales, pistas, clips y tiempos del proyecto.
2. **Operaciones Tipadas (`TimelineOperations`):** Todas las operaciones editoriales se expresan como estructuras tipadas de datos (`TimelineOperation`) dirigidas contra la estructura OTIO.
3. **Escritor Único (`Timeline Commit Service`):** Únicamente el servicio **Timeline Commit Service** posee permisos de escritura sobre el archivo OTIO oficial. Ningún agente ni worker puede escribir directamente en la línea de tiempo oficial.
4. **Vistas de Solo Lectura para Agentes:** Los agentes cognitivos reciben únicamente vistas de solo lectura (*read-only timeline views*) para analizar el estado de la edición.
5. **Versionado Inmutable:** Los archivos OTIO son versionados. Cada *commit* genera una nueva versión inmutable de la línea de tiempo.
6. **Referencias a Medios (URIs / Hashes):** OTIO almacena únicamente referencias a los recursos audiovisuales (URIs o hashes SHA-256), nunca el contenido de los medios en sí mismos.
7. **Control de Concurrencia Optimista:** Las operaciones enviadas deben declarar su `base_timeline_version`. Si la versión base es obsoleta respecto a la versión actual en el **Timeline Commit Service**, la operación es rechazada inmediatamente.
8. **Registro de Diffs y Auditoría:** Se calcula y registra un *diff* por cada *commit* realizado, permitiendo trazabilidad y auditoría completa de cada cambio editorial.

## Consecuencias

### Positivas
- **Fuente única de verdad:** Proporciona coherencia absoluta sobre la estructura del proyecto para todos los agentes, adaptadores y ejecutoras (*workers*).
- **Interoperabilidad:** Permite el intercambio de líneas de tiempo con herramientas profesionales de la industria audiovisual compatibles con OTIO (e.g., DaVinci Resolve, Premiere Pro, Final Cut Pro).
- **Historial de versiones y rollback:** La inmutabilidad de cada versión permite revertir cambios (*rollback*) e inspeccionar estados anteriores con precisión.
- **Prevención de condiciones de carrera:** Evita que agentes concurrentes sobrescriban de forma silenciosa las modificaciones propuestas por otros agentes.

### Negativas / Retos
- **Overhead de serialización/deserialización:** Requiere transformar constantemente la estructura OTIO a los formatos requeridos por adaptadores como `remotion-adapter`, `hyperframes-adapter` o `video-use-adapter`.
- **Ecosistema en desarrollo:** El ecosistema de OTIO continúa madurando, por lo que ciertos metadatos avanzados o efectos específicos pueden requerir esquemas de extensión (*schema extensions*) personalizados.

## Alternativas Rechazadas

1. **EDL/XML por herramienta**
   - *Motivo de rechazo:* Genera fragmentación en múltiples formatos heterogéneos y carece de una representación canónica unificada con metadatos modernos.

2. **Línea de tiempo JSON propietaria (Custom JSON Timeline)**
   - *Motivo de rechazo:* Reinventa la rueda, incrementa los costos de mantenimiento y carece de interoperabilidad nativa con software de edición profesional.

3. **Línea de tiempo exclusiva en Base de Datos (Database-only Timeline)**
   - *Motivo de rechazo:* Elimina la capacidad de intercambio estándar mediante archivos de proyecto e incrementa la complejidad al acoplar la estructura temporal a esquemas relacionales rígidos.

4. **Línea de tiempo interna de Video Use**
   - *Motivo de rechazo:* No es la fuente de verdad del sistema y genera un acoplamiento rígido (*lock-in*) con una sola herramienta, violando los límites de diseño del sistema donde `Video Use` debe consumirse mediante su adaptador sin delegarle el control del estado oficial.
