# Documento de Contexto del Sistema

Este documento describe el contexto externo del **multiagent-video-studio**, identificando quién interactúa con él, de qué sistemas externos depende y cuáles son los límites de su responsabilidad.

## 1. Actores del Sistema

El sistema interactúa con dos tipos de actores: usuarios humanos y agentes de inteligencia artificial que operan como componentes de toma de decisiones dentro del flujo de trabajo determinista. Todos los agentes son instancias efímeras.

### Actores Humanos

*   **Producer/Creator:** Actor principal del negocio. Sube el video, crea el *brief* del proyecto, revisa las propuestas, aprueba o rechaza los cambios y finalmente descarga los entregables renderizados (deliverables).
*   **Reviewer:** Especialista de calidad o cumplimiento. Revisa los subtítulos y las propuestas editoriales buscando riesgos semánticos o de marca.
*   **System Administrator:** Personal técnico. Gestiona la infraestructura subyacente, configura los secretos y credenciales, y monitoriza la ejecución técnica y salud del sistema.

### Actores Agentes (Efímeros)

*   **Director de Producción:** Toma decisiones estratégicas a alto nivel. Se encarga de la selección de capacidades, la delegación a otros agentes y la resolución de conflictos cuando surgen dudas estructurales.
*   **Editor Narrativo:** Encargado de las propuestas editoriales. Sus decisiones se basan en la *transcript* literal combinada con evidencias visuales provistas por el pipeline de extracción de metadatos.
*   **Editor Lingüístico de Subtítulos:** Se encarga de la transformación de `source_text` a `display_text`. Su única responsabilidad es el formato y la legibilidad lingüística, manteniendo los enlaces (links) a las palabras de origen.
*   **Diseñador Visual:** Encargado de las especificaciones de los componentes visuales (captions, lower thirds, overlays, CTAs). No puede cambiar las palabras aprobadas (wording).
*   **Diseñador de Audio:** Elabora planes de audio detallados (EQ, compresión, ducking, mezcla de música de fondo) aplicables al renderizado final.
*   **Agente de QA:** Realiza una evaluación ciega de calidad multi-nivel (blind multi-level quality assessment) de las propuestas antes del commit al pipeline o revisión humana.
*   **Especialista de Acabado (Conditional Finishing Specialist):** Ejecuta tareas de acabado condicionales como corrección de color básica, geometría y *reframing* dependiendo del aspecto del video.

## 2. Dependencias Externas

El sistema requiere de una serie de componentes e infraestructuras externas para operar:

*   **OpenAI API (o proveedor de modelo aprobado):** Proveedor principal del razonamiento (reasoning) para todos los agentes del sistema.
*   **FFmpeg / ffprobe:** Motor de procesamiento y análisis multimedia determinista para todo el trabajo pesado a nivel de frames.
*   **OpenTimelineIO (OTIO) Library:** Librería oficial y representación definitiva (serialization) de los timelines editoriales.
*   **Temporal Server:** Motor de orquestación responsable de los flujos de trabajo duraderos (durable workflow orchestration), garantizando recuperación y estado de ejecución persistente.
*   **PostgreSQL:** Base de datos relacional para el estado persistente y oficial del sistema, el cual siempre reside fuera de las conversaciones de los agentes.
*   **MinIO / AWS S3:** Almacenamiento de objetos inmutables identificados por hash (videos originales, proxies, artefactos generados).
*   **ASR Provider (Opcional, vía adaptador Video Use):** Proveedor de Speech-to-Text para la transcripción inicial del audio.

## 3. Skills Oficiales (Upstream)

El sistema aprovecha plataformas especializadas *upstream* bajo estrictas interfaces controladas por *adapters*:

*   **Video Use:** Utilizado para *transcription*, navegación semántica, análisis de tomas (shot analysis) y propuestas de *rough cut*. **Límites estables:** NO es una autoridad sobre el Timeline, ni es la autoridad de publicación de subtítulos. Accedido vía `video-use-adapter`.
*   **HyperFrames:** Usado para el renderizado de composiciones 2D (captions, lower thirds, overlays). **Límites estables:** El Diseñador Visual puede especificar el *layout*, pero HyperFrames no puede modificar el `display_text`. Accedido vía `hyperframes-adapter`.
*   **Remotion:** Orientado a plantillas parametrizadas, composiciones guiadas por datos y variantes multi-idioma. Se usa para series/templates estructurados, no para *overlays* simples. Accedido vía `remotion-adapter`.

## 4. Fronteras del Sistema

Define claramente el alcance del sistema para el Minimum Viable Product (MVP).

### Dentro del Alcance (In Scope - MVP)

*   Ingesta, inspección y normalización de videos de origen único.
*   Transcripción ASR (Speech-to-Text) con marcas de tiempo a nivel de palabra (word-level timestamps).
*   Generación de propuestas de *rough cut*.
*   Pipeline de subtítulos dual-text (separación estricta de `source_text` y `display_text`).
*   Gráficos 2D básicos, enfocados en *captions*, *lower thirds* y CTAs.
*   Acabado básico de audio (EQ, compresión, loudness normalization).
*   Aseguramiento de calidad multi-nivel (Multi-level QA).
*   Portal/Gateway de revisión para la intervención y aprobación humana.
*   Orquestación de flujos de trabajo duraderos (durable workflows) con capacidades de recuperación.

### Fuera del Alcance (Out of Scope - MVP)

*   Efectos Visuales (VFX) avanzados o Motion Graphics complejos.
*   Generación automática de material B-roll (Stock footage u otros).
*   Clonación de voz (Voice cloning) para diálogos sintetizados.
*   Edición multi-cámara (Multi-camera editing o *Multicam*).
*   Colaboración y edición en tiempo real de múltiples usuarios.
*   Autenticación de nivel corporativo (Enterprise auth/SSO/SAML).
*   Renderizado en la nube (Cloud rendering) escalable para alto rendimiento (render farm).

## 5. Diagrama de Contexto del Sistema

A continuación, un diagrama contextual estilo C4 que ilustra los límites, actores e integraciones externas.

```mermaid
C4Context
    title Diagrama de Contexto: multiagent-video-studio

    Person(producer, "Producer/Creator", "Sube video, da brief, revisa y aprueba")
    Person(reviewer, "Reviewer", "Revisión humana, aprueba riesgos")
    Person(sysadmin, "System Administrator", "Gestiona infraestructura y config")

    System_Boundary(c1, "Multiagent Video Studio") {
        System(mavs, "Durable Orchestrator & Agents", "Flujo de trabajo determinista de video apoyado por agentes (Temporal)")
    }

    System_Ext(openai, "LLM Provider", "Proporciona capacidades de razonamiento (OpenAI API)")
    System_Ext(ffmpeg, "FFmpeg / ffprobe", "Procesamiento de media y frames")
    System_Ext(otio, "OpenTimelineIO", "Representación editorial de Timeline")
    System_Ext(db, "PostgreSQL", "Estado relacional oficial")
    System_Ext(storage, "S3 / MinIO", "Almacenamiento inmutable")
    
    System_Ext(video_use, "Video Use", "Transcripción, semantic navigation (ASR)")
    System_Ext(hyperframes, "HyperFrames", "Renderizado 2D de overlays")
    System_Ext(remotion, "Remotion", "Video guiado por datos, templates")

    Rel(producer, mavs, "Sube video, gestiona proyectos, aprueba entregables")
    Rel(reviewer, mavs, "Revisa compliance y subtítulos")
    Rel(sysadmin, mavs, "Mantiene infraestructura")

    Rel(mavs, openai, "Consulta razonamiento (Agents)")
    Rel(mavs, ffmpeg, "Ejecuta procesos de media (Skills)")
    Rel(mavs, otio, "Lee/Escribe timelines")
    Rel(mavs, db, "Guarda estado oficial (commits)")
    Rel(mavs, storage, "Lee blobs inmutables, guarda renders")
    
    Rel(mavs, video_use, "Consume vía video-use-adapter")
    Rel(mavs, hyperframes, "Consume vía hyperframes-adapter")
    Rel(mavs, remotion, "Consume vía remotion-adapter")
```
