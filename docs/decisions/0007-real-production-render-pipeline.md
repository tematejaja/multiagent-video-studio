# ADR 0007: contrato de produccion multiasset y render real

- Estado: aceptado
- Fecha: 2026-07-27

## Contexto

El sistema necesitaba una ruta de entrega que utilizara las decisiones de los agentes y
los workers existentes para renderizar piezas reales con varios activos, sin convertir
FFmpeg en una herramienta manual ni subir originales, renders o datos sensibles a Git.
La edicion tambien puede incluir rotulos editoriales aprobados por la persona responsable;
estos no son subtitulos de voz.

## Decision

`ProductionJob` es el contrato humano-aprobado de una entrega. Declara el brief, los
activos de origen, los rangos, los encuadres, los rotulos editoriales y las restricciones
por activo. La validacion rechaza un activo restringido si no conserva exactamente el
texto obligatorio. El contrato se persiste como `production_job.json` junto al proyecto y
cada clip guarda sus datos de render en los metadatos OTIO comprometidos.

`ProductionPipeline` coordina ingesta inmutable, propuesta de `ProductionPlannerAgent`,
commit mediante `TimelineCommitService`, render por `ProductionRenderer` y QA tecnico. El
pipeline nunca escribe OTIO directamente. El renderer recibe argumentos estructurados y
ejecuta FFmpeg sin shell. Los originales se copian con hash SHA-256 y un reintento compara
el contrato, la linea OTIO y el hash de cada original antes de volver a renderizar.

`ProductionWorkflow` es la entrada durable de Temporal. Recibe el JSON ya aprobado y deja
su validacion de rutas y acceso a medios dentro de una actividad, para mantener el sandbox
del workflow determinista. La actividad tiene un reintento acotado: el pipeline revalida
contrato, hashes y OTIO antes de retomar; el renderer usa un directorio temporal unico y
publica el master validado mediante reemplazo atomico, sin procesos FFmpeg superpuestos ni
entregas parciales.

Los rotulos de `ProductionJob` son identificaciones editoriales aprobadas y trazables al
contrato y al commit OTIO. Los subtitulos que representan palabras habladas siguen siendo
responsabilidad exclusiva de `SubtitleAuthorityService`; esta ruta no los genera ni altera.
La QA automatizada valida artefacto, codec, resolucion, audio, loudness y true peak. La
revision visual final comprueba el uso contextual de imagenes y rotulos sensibles.

Para el despliegue Docker, el despachador valida el contrato en el host, copia cada original a
`runtime/dispatch/` identificado por hash y envia una copia del JSON con rutas del volumen
`/workspace/runtime`. Asi el worker no requiere acceso a carpetas personales ni interpreta
rutas de Windows.

## Consecuencias

- La API no inventa activos, renders ni resultados de QA: rechaza proyectos sin un plan
  OTIO de produccion real.
- Los trabajos, originales, temporales y renders viven bajo `runtime/`, excluido de Git.
- Una nueva edicion con otra narrativa requiere un nuevo `project_id` o una nueva
  aprobacion de contrato; no puede sustituir silenciosamente un render ya comprometido.
