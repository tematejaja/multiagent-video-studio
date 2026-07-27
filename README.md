# multiagent-video-studio

Sistema multiagéntico de edición de video: un workflow audiovisual determinista asistido por agentes de IA.

## Visión General

`multiagent-video-studio` es un sistema que combina agentes de IA (plano cognitivo) con workers deterministas (plano de ejecución) para asistir en la edición de video. Los agentes toman decisiones creativas y editoriales mediante propuestas estructuradas; los workers ejecutan operaciones audiovisuales idempotentes; los validadores comprueban la integridad de los resultados.

### Principios Arquitectónicos

1. **OpenTimelineIO** es la fuente de verdad editorial
2. **Timeline Commit Service** es el único escritor del timeline
3. **Subtitle Authority Service** es la única autoridad de publicación de subtítulos
4. **La transcripción literal es inmutable** — nunca se sobrescribe
5. **Los agentes proponen, no ejecutan** — toda modificación pasa por servicios autorizados
6. **Workers idempotentes** — la misma operación produce el mismo resultado
7. **Originales inmutables** — identificados por hash SHA-256
8. **Skills oficiales con adapters propios** — Video Use, HyperFrames y Remotion se consumen mediante adapters delgados y versionados

## Estructura del Proyecto

```
docs/
  architecture.md           # Arquitectura general del sistema
  system-context.md         # Contexto del sistema y actores
  data-flow.md              # Flujos de datos end-to-end
  security-boundaries.md    # Fronteras de seguridad
  development-roadmap.md    # Hoja de ruta de desarrollo
  decisions/                # Architecture Decision Records (ADR)
    0001-hybrid-agentic-workflow.md
    0002-opentimelineio-source-of-truth.md
    0003-official-skills-with-adapters.md
    0004-subtitle-dual-text-model.md
    0005-single-writer-timeline.md
    0006-durable-workflow-engine.md
```

## Estado Actual

**Fase 0 — Contrato y Fundamentos**: Documentación arquitectónica y ADRs completados.

### Preguntas Arquitectónicas Clave

| # | Pregunta | Respuesta |
|---|----------|-----------|
| 1 | ¿Quién decide? | Agentes del plano cognitivo (Director, Editores, Diseñadores) |
| 2 | ¿Quién ejecuta? | Workers deterministas (FFmpeg, renderizado, layout) |
| 3 | ¿Quién escribe el timeline? | Timeline Commit Service exclusivamente |
| 4 | ¿Quién puede modificar subtítulos? | Subtitle Authority Service + Editor Lingüístico |
| 5 | ¿Dónde reside el estado? | PostgreSQL, Object Store, OTIO, Temporal (fuera de agentes) |
| 6 | ¿Cómo se recupera un proyecto? | Checkpoints de Temporal + historial de commits OTIO |
| 7 | ¿Cómo se incorporan las skills oficiales? | Adapters delgados versionados sobre skills fijadas |
| 8 | ¿Qué partes son deterministas? | Ingesta, inspección, OTIO, FFmpeg, layout, QA técnico |
| 9 | ¿Cuándo interviene una persona? | Riesgo semántico alto, claims sensibles, aprobación final |
| 10 | ¿Qué no pertenece al MVP? | VFX, B-roll auto, clonación de voz, multicámara |

## Licencia

Pendiente de definición.

## Contribuciones

Ver `CONTRIBUTING.md` (próxima fase).
