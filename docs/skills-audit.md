# Auditoría y Registro de Skills Oficiales (Upstream Skills Audit)

Este documento detalla la auditoría técnica exhaustiva realizada sobre los skills oficiales upstream utilizados por el sistema `multiagent-video-studio`. Cumple con los requerimientos arquitectónicos de **ADR 0003 (Consumo de Skills Oficiales mediante Adapters Propios)** y establece las reglas de ruteo programático y fronteras de seguridad.

---

## 1. Resumen Ejecutivo de la Auditoría

El ecosistema de edición de video asistida por IA depende de motores y herramientas externas especializadas. Para garantizar el **determinismo editorial**, la **seguridad del workspace** y la **inmutabilidad de los recursos**, nuestro sistema audita y congela (pinnea) las versiones de cada skill upstream, prohibiendo categóricamente su invocación directa.

| Suite Upstream | Skills Audited | Categoría Principal | Estado en Catálogo | Adapter Responsable |
|---|---|---|---|---|
| **Video Use Suite** | `video-understand`, `video-edit`, `video-download` | Ingesta, Análisis visual, Corte local CLI | Pinned (v1.0.0) | `video-use-adapter` |
| **Agent Media OS** | `media-use` | Resolución y caché de activos (BGM, SFX, Iconos) | Pinned (v0.2.1) | `media-use-adapter` |
| **HyperFrames Suite** | `hyperframes-core`, `hyperframes-creative` | Composición 2D determinista, Especificación de diseño | Pinned (v1.2.0 / v1.1.0) | `hyperframes-adapter` |
| **Remotion Suite** | `remotion`, `remotion-render`, `remotion-captions`, `remotion-markup` | Composición paramétrica React, Render CLI, Subtítulos | Pinned (v4.0.0) | `remotion-adapter` |
| **Audio Suite** | `speech-to-text`, `elevenlabs-audio` | Transcripción ASR Scribe v2, Síntesis TTS / SFX | Pinned (v2.0 / v2.5) | `asr-adapter` / `audio-adapter` |
| **Media Core** | `ffmpeg-skill` | Procesamiento CLI determinista (normalización, mix) | Pinned (v7.0.0) | `ffmpeg-adapter` |

---

## 2. Hallazgos Detallados por Suite

### 2.1 Video Use & Media Suite (`video-understand`, `video-edit`, `video-download`, `media-use`)
* **Capacidades**:
  * Extracción local de fotogramas (escenas, keyframes o intervalos periódicos) mediante `ffmpeg`.
  * Transcripción de audio offline con modelos OpenAI Whisper.
  * Operaciones CLI de corte (`-ss`, `-to`), concatenación y redimensionamiento sin interfaz gráfica.
  * Gestión centralizada de activos secundarios en `.media/manifest.jsonl` (Agent Media OS) con hashing SHA-256.
* **Limitaciones**:
  * Operan exclusivamente en CLI sin contexto semántico global del proyecto.
  * `video-edit` no realiza evaluaciones perceptuales ni valida coherencia audiovisual.
  * El modo de copia rápida (`-c copy`) en cortes puede causar pérdida de fotogramas si no coincide con un keyframe I-frame.
* **Riesgos de Seguridad**:
  * Ejecución de subprocesos (`ffmpeg`, `python3`, `yt-dlp`). Peligro de inyección de comandos en argumentos no sanitizados.
  * `video-download` descarga ficheros arbitrarios de internet; requiere aislamiento en zona temporal.
* **Mitigación en Sistema**:
  * El `video-use-adapter` encapsula todas las llamadas CLI usando listas de argumentos (`[cmd, arg1, arg2]`), prohibiendo `shell=True` en Python.
  * Todo archivo descargado pasa por un escaneo de cabeceras e integridad en el `Hash Service` antes de promoverse al registro de medios.

### 2.2 HyperFrames Suite (`hyperframes-core`, `hyperframes-creative`)
* **Capacidades**:
  * Renderizado determinista de composiciones 2D en HTML/CSS/GSAP.
  * Estructuración jerárquica con sub-composiciones aisladas dentro de etiquetas `<template>`.
  * Reglas estrictas de determinismo visual (validación por CLI: `lint`, `validate`, `inspect`).
  * Interpretación normativizada de ficheros `design.md` / `frame.md` mediante tokens frontmatter.
* **Limitaciones**:
  * Prohibido animar propiedades CSS de diseño (`display`, `visibility`).
  * No soporta transiciones 3D complejas ni motores de partículas no deterministas.
  * No tiene autoridad para modificar el texto literario (`display_text`) del subtítulo.
* **Riesgos de Seguridad**:
  * Fuga de contexto o colisión de IDs DOM cuando se ensamblan múltiples escenas.
* **Mitigación en Sistema**:
  * El `hyperframes-adapter` aplica nombres de ámbito (namespace prefixes) obligatorios para cada ID de escena en el DOM.
  * El entorno de renderizado se ejecuta en un sandbox de navegador desprovisto de acceso a red (offline blocking).

### 2.3 Remotion Suite (`remotion`, `remotion-render`, `remotion-captions`, `remotion-markup`)
* **Capacidades**:
  * Creación de plantillas paramétricas en React/TypeScript orientadas a datos.
  * Sincronización milimétrica exacta basada en conteo de fotogramas (`useCurrentFrame()`).
  * Biblioteca de transiciones y efectos visuales de alta calidad para series o formatos recurrentes.
* **Limitaciones**:
  * Prohibido el uso de transiciones CSS estándar o animaciones de Tailwind CSS debido a parpadeos asíncronos en el render.
  * Altísimo consumo de recursos computacionales (CPU/RAM) durante `remotion render`.
* **Riesgos de Seguridad**:
  * Evaluación de código Node/React y resolución de paquetes de terceros.
  * Posible XSS al renderizar subtítulos SRT sin escapar.
* **Mitigación en Sistema**:
  * El `remotion-adapter` valida todas las props de entrada contra esquemas `Zod` y `Pydantic` estrictos antes de instanciar el proceso de renderizado.
  * Se impone un límite de concurrencia en el `Policy Engine` para evitar el agotamiento de memoria del servidor.

### 2.4 Audio & ASR Suite (`speech-to-text`, `elevenlabs-audio`, `ffmpeg-skill`)
* **Capacidades**:
  * Transcripción ASR con timestamps a nivel de palabra y diarización (`Scribe v2`).
  * Síntesis de efectos de sonido y música de fondo bajo demanda con control de duración.
* **Limitaciones**:
  * `Scribe v2` y `ElevenLabs` son servicios cloud; requieren latencia de red y consumen créditos comerciales.
* **Riesgos de Seguridad**:
  * Fuga de claves `ELEVENLABS_API_KEY` en trazas del agente o repositorios de Git.
* **Mitigación en Sistema**:
  * Los adapters de audio (`asr-adapter`, `audio-adapter`) obtienen las credenciales exclusivamente desde el `Secret Manager` del plano de control; ningún token se expone jamás en los prompts o logs de los agentes.

---

## 3. Contrato de Adapters (Thin Translation Layers)

Para cumplir con el **ADR 0003**, ningún agente del Plano Cognitivo se comunica directamente con las bibliotecas upstream. Todos los skills se consumen a través de **Adapters Propios y Delgados**.

### 3.1 Responsabilidades del Adapter
1. **Traducción de Contratos**: Recibir modelos de dominio limpios (`Pydantic v2`) y traducirlos a los argumentos CLI o esquemas JSON requeridos por la herramienta upstream.
2. **Enforcement de Permisos y Rutas**: Asegurar que todas las rutas de lectura y escritura estén dentro del workspace aislado del proyecto y de las carpetas temporales permitidas.
3. **Validación de Determinismo**: Despojar parámetros no deterministas (como semillas aleatorias no fijas o marcas de tiempo del reloj del sistema).
4. **Normalización de Errores**: Capturar códigos de salida CLI y excepciones de proveedores externos para mapearlos a jerarquías de error tipificadas (`DomainError`, `TransientWorkerError`, `PermanentValidationError`).
5. **Trazabilidad sin Fugas**: Emitir logs estructurados vinculados al `trace_id` del proyecto, omitiendo cualquier contenido literario masivo o claves de acceso.

---

## 4. Reglas de Ruteo Programático (Skill Router & Director Agent)

El `Skill Router` y el `Director de Producción` utilizan reglas deterministas para seleccionar el motor de renderizado y análisis más adecuado para cada segmento o tarea del proyecto.

```mermaid
flowchart TD
    Task[Tarea de Edición / Brief] --> TypeQuery{¿Tipo de Tarea?}
    TypeQuery -->|Ingesta / Análisis| VU[video-use-adapter<br><i>video-understand / ffmpeg</i>]
    TypeQuery -->|Audio / ASR| Audio[asr-adapter / audio-adapter<br><i>Scribe v2 / ElevenLabs</i>]
    TypeQuery -->|Gráficos / Visuales| VisualQuery{¿Complejidad y Formato?}
    
    VisualQuery -->|Subtítulos, Lower Thirds, CTAs<br>Composición 2D Estática/Simple| HF[hyperframes-adapter<br><i>hyperframes-core / creative</i>]
    VisualQuery -->|Plantillas Paramétricas, Series,<br>Datos Dinámicos, Multilingüe| REM[remotion-adapter<br><i>remotion / remotion-render</i>]
```

### 4.1 Criterios de Decisión Visual (HyperFrames vs Remotion)
* **Seleccionar `hyperframes-adapter` cuando**:
  * Se requiere superponer subtítulos quemados (captions) con estilos tipográficos limpios.
  * Se insertan elementos gráficos 2D estándar (lower thirds, tarjetas de título, barras de progreso, marcos de altavoz).
  * Se prioriza la ligereza de ejecución, velocidad de renderizado local y aislamiento HTML/CSS.
* **Seleccionar `remotion-adapter` cuando**:
  * El proyecto forma parte de una serie con plantillas de marca complejas altamente orientadas a datos.
  * Se requieren pantallas divididas dinámicas (SplitScreen), animaciones paramétricas de gráficos o transiciones avanzadas entre múltiples fuentes de video.
  * Se necesita renderizar variantes multilingües automatizadas a escala a partir de un único set de componentes React.

---

## 5. Verificación del Registro

El catálogo oficial de skills se encuentra serializado en [`skills/registry/catalog.yaml`](file:///C:/Users/Asus%20VivoBook/.gemini/antigravity/scratch/multiagent-video-studio/skills/registry/catalog.yaml) y validado programáticamente mediante los esquemas Pydantic en [`skills/registry/schema.py`](file:///C:/Users/Asus%20VivoBook/.gemini/antigravity/scratch/multiagent-video-studio/skills/registry/schema.py).

Cualquier intento de registrar un skill sin la bandera `adapter_required: true` es rechazado automáticamente en tiempo de carga por el validador del esquema.
