# Arquitectura de Seguridad y Fronteras de Aislamiento (Security Boundaries)

Este documento define la arquitectura de seguridad, las fronteras de aislamiento, la superficie de ataque y los mecanismos de protección para el sistema **multiagent-video-studio**. 

---

## 1. Principios de Seguridad

El sistema **multiagent-video-studio** está diseñado bajo una premisa fundamental: **un flujo de trabajo audiovisual determinista asistido por agentes**. Los agentes toman decisiones estratégicas y creativas, pero el procesamiento y la manipulación de recursos ejecutables y medios están rigurosamente delimitados por código determinista y servicios especializados.

```mermaid
flowchart TD
    subgraph SecurityShield["Frontera de Seguridad y Principios Core"]
        DID["Defense in Depth"]
        LP["Least Privilege"]
        IMO["Immutability of Originals"]
        NSE["No Arbitrary Shell Execution"]
        SNL["Secrets Never in Git / Logs"]
    end

    DID --> LP
    LP --> IMO
    IMO --> NSE
    NSE --> SNL
```

### 1.1 Defense in Depth (Defensa en Profundidad)
La seguridad no depende de una sola barrera. Se implementa una estrategia multicapa que combina:
* Aislamiento de red y entornos de ejecución sandboxed.
* Validación estricta de esquemas de datos de entrada y salida mediante **Pydantic**.
* Verificación previa y posterior a la ejecución por parte del **QA Agent** y los validadores deterministas.
* Autoridad única de escritura para componentes críticos (**Timeline Commit Service** y **Subtitle Authority Service**).

### 1.2 Least Privilege (Mínimo Privilegio)
* Cada agente de la arquitectura (Director de Producción, Editor Narrativo, Editor Lingüístico de Subtítulos, Diseñador Visual, Diseñador de Audio, Agente de QA y Especialista condicional de acabado) dispone exclusivamente de una **allowlist de herramientas (tools)** explícitamente asignada.
* Ningún agente posee permisos de ejecución en el shell ni acceso arbitrario al sistema de archivos del host.
* Los servicios y workers operan con permisos de acceso a disco limitados únicamente a su directorio de trabajo asignado (*isolated workspace*).

### 1.3 Immutability of Originals (Inmutabilidad de los Archivos Originales)
* Los medios de entrada (video, audio, imágenes de origen) son **estrictamente de lectura**.
* Una vez ingresados al sistema, se calcula su hash **SHA-256** único y se almacenan en un área inmutable (*Immutable Store*).
* Queda prohibida cualquier modificación, sobrescritura o eliminación de los archivos originales. Todas las transformaciones se generan como artefactos derivados en directorios aislados del proyecto.

### 1.4 No Arbitrary Shell Execution (Prohibición de Ejecución Arbitraria de Shell)
* Ningún componente ni agente puede invocar explicaciones de terminal arbitrarias, scripts bash o `shell=True` en Python.
* El procesamiento audiovisual (FFmpeg, WebM, WAV, MP4, etc.) se expone a través de funciones fuertemente tipadas y llamadas a subprocesos con vectores de argumentos explícitos (`list[str]`).

### 1.5 Secrets Never in Git or Logs (Secretos Nunca en Git ni en Logs)
* Las llaves de API, credenciales de proveedores cloud y secretos de servicios de IA jamás se incluyen en el repositorio de código ni en archivos de log o trazas de ejecución.
* Toda credencial se administra mediante un gestor abstracto de secretos (`SecretManager`) e inyección por variables de entorno sanitizadas.

---

## 2. Fronteras de Aislamiento (Isolation Boundaries)

```mermaid
graph TB
    subgraph ImmutableZone["Zona Inmutable de Archivos Originales (Read-Only)"]
        RawVideo["raw_video_SHA256.mp4"]
        RawAudio["raw_audio_SHA256.wav"]
    end

    subgraph AgentBoundary["Frontera de Agentes (Ephemeral & Max 2 Reasoning)"]
        Ag1["Director de Producción"]
        Ag2["Editor Narrativo / Visual / Audio / QA"]
        Contract["Contratos Tipados (Pydantic / OTIO)"]
    end

    subgraph WorkerBoundary["Frontera de Workers (Idempotentes & Sandboxed)"]
        FFmpegWorker["FFmpeg Adapter (ArgVector Only)"]
        RemotionWorker["Remotion Adapter"]
        VideoUseWorker["Video Use Adapter"]
        HyperFramesWorker["HyperFrames Adapter"]
    end

    subgraph WorkspaceZone["Workspace Aislado de Proyecto (Write-Only Outputs)"]
        ProjOut["/projects/{project_id}/outputs/"]
        TmpOut["/projects/{project_id}/tmp/"]
    end

    subgraph TimelineAuth["Servicio Único de Escritura"]
        TCS["Timeline Commit Service (Único Escritor OTIO)"]
        SAS["Subtitle Authority Service (Único Escritor Subtítulos)"]
    end

    RawVideo -->|Referencia Hash| WorkerBoundary
    AgentBoundary -->|Propuestas / Contratos| TimelineAuth
    TimelineAuth -->|Modifica OTIO Oficial| WorkspaceZone
    WorkerBoundary -->|Renderiza a| WorkspaceZone
```

### 2.1 Aislamiento de Originales (Original Assets Isolation)
* **Lectura Exclusiva:** Los archivos de medios importados se transfieren inmediatamente a una zona reservada y de solo lectura (`/storage/originals/` u Object Store inmutable).
* **Identificación por Content Hash:** Cada archivo original se registra indexado por su algoritmo digest **SHA-256** (ejemplo: `sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`).
* **Inmutabilidad Absoluta:** No existe API ni función dentro del sistema con capacidad para sobrescribir o modificar un asset inmutable. Cualquier intento de escritura hacia esta zona desencadena una excepción `ImmutableAssetViolationError`.

### 2.2 Aislamiento de Workspace (Workspace Isolation)
* **Estructura por Proyecto:** Cada proyecto de edición audiovisual recibe un workspace completamente aislado en disco (`/workspace/projects/{project_id}/`).
* **Rutas de Salida Controladas:** Los workers de renderizado y transformaciones solo pueden escribir dentro de `/workspace/projects/{project_id}/outputs/` y `/workspace/projects/{project_id}/tmp/`.
* **Prohibición de Acceso Cruzado:** Se implementan chequeos en los adapters para evitar que un proceso que trabaja en el `project_id_A` acceda a las rutas o archivos temporales de `project_id_B`.
* **Limpieza Automática:** Al concluir una tarea de pipeline o renderizado, los archivos temporales intermediarios son eliminados automáticamente mediante políticas de retención deterministas.

### 2.3 Aislamiento de Agentes (Agent Isolation)
* **Allowlists Explícitas por Agente:** Cada agente opera dentro de una sandbox conceptual donde solo se registran las herramientas (`tools`) indispensables para su rol.
  * *Director de Producción:* Coordinación global y delegación.
  * *Editor Narrativo:* Modificación conceptual del guion (hacia `timeline-proposal`).
  * *Editor Lingüístico de Subtítulos:* Corrección de puntuación/ortografía sin alterar marcas de tiempo ni transcripción literal (vía `subtitle-language-editing` y `subtitle-semantic-validation`).
  * *Diseñador Visual:* Selección de composiciones y layouts (vía `caption-layout`, adapters de `video-use-adapter`, `hyperframes-adapter`, `remotion-adapter`). **El Diseñador Visual no puede modificar texto aprobado.**
  * *Diseñador de Audio:* Ajustes de niveles, música y mezcla sonora.
  * *Agente de QA:* Verificación determinista (vía `render-qa`).
  * *Especialista condicional de acabado:* Tareas avanzadas de corrección de color o masterizado final bajo solicitud expresada.
* **Sin Acceso Directo:** Ningún agente posee herramientas para invocar comandos de shell, navegar el sistema de archivos del host de forma libre ni consultar llaves de APIs externas directamente.
* **Comunicación Mediante Contratos Tipados:** Los agentes dialogan entre sí y con los servicios del sistema mediante mensajes basados en esquemas Pydantic y estructuras **OpenTimelineIO (OTIO)**.
* **Máximo 2 Agentes Razonando Simultáneamente:** Para prevenir condiciones de carrera y mantener la determinidad del flujo, la arquitectura limita a un máximo de **2 agentes de razonamiento en ejecución concurrente**.
* **Sesiones Efímeras:** Las instancias de agentes son efímeras. Todo estado persistente del proyecto reside en la base de datos oficial y en el timeline OTIO, nunca en la memoria del agente ni en historiales de chat.

### 2.4 Aislamiento de Workers (Worker Isolation)
* **Vector de Argumentos en Subprocesos:** La ejecución de herramientas binarias (como FFmpeg) se realiza invocando listas explícitas de argumentos, deshabilitando la interpretación de comandos por parte de terminales o intérpretes de comandos:
  ```python
  # CORRECTO: Vector de argumentos sin shell
  subprocess.run(
      ["ffmpeg", "-y", "-i", input_path, "-vf", "scale=1920:1080", output_path],
      shell=False,
      check=True,
  )

  # INVIABLE / PROHIBIDO:
  # subprocess.run(f"ffmpeg -i {input_path} -vf scale=1920:1080 {output_path}", shell=True)
  ```
* **Timeouts Obligatorios:** Toda llamada a un subproceso debe incluir un parámetro estricto `timeout` (ej. `timeout=300` segundos para renders parciales). Si transcurre el tiempo límite, el proceso finaliza con `SIGKILL` y emite un error de timeout en la traza auditora.
* **Límites de Recursos:** Asignación de límites de CPU (números de hilos `-threads`), límite de memoria RAM por contenedor/proceso y tiempo de procesamiento.
* **Filtros Personalizados Prohibidos:** Se prohíbe pasar cadenas de filtros FFmpeg arbitrarias proporcionadas por agentes o entradas de usuario sin sanitizar. Los filtros de video/audio deben construirse únicamente a través de funciones tipadas internas.
* **Sanitización de Logs:** La salida estándar (`stdout`) y la salida de error (`stderr`) de los subprocesos se escanean y limpian antes de registrarse en el sistema de telemetría para suprimir rutas absolutas sensibles o variables de entorno.

---

## 3. Protección de Datos (Data Protection)

| Mecanismo | Descripción | Implementación Técnica |
| :--- | :--- | :--- |
| **Prevención Path Traversal** | Rechazo de secuencias `..`, caracteres nulos (`\0`) y enlaces simbólicos. | `Path(path).resolve()` verificado contra `workspace_root`. |
| **Sanitización de Archivos** | Limpieza de nombres de archivos de usuario. | Regex `^[a-zA-Z0-9_\-\.]+$`, remoción de espacios y acentos. |
| **Exclusión de Audio Base64** | Prohibición de adjuntar audio o video binario en logs o trazas. | Uso exclusivo de referencias a hashes y URIs internas. |
| **Referencias por ID** | Registro en logs mediante IDs de artefactos. | Inclusión de `artifact_id` y `trace_id` sin incluir el payload. |
| **Modelos Tipados Pydantic** | Ocultamiento de datos sensibles en serialización. | Uso de `SecretStr` y `Field(exclude=True)`. |
| **Banderas de Privacidad** | Control de envío a APIs externas. | Flag `external_processing_allowed: bool` obligatorio. |

### 3.1 Rechazo Estricto de Path Traversal
Todo parámetro de ruta de archivo proporcionado por un contrato o entrada externa es validado antes de ser consumido:
```python
def validate_safe_path(base_dir: Path, user_path: str) -> Path:
    target_path = (base_dir / user_path).resolve()
    if not str(target_path).startswith(str(base_dir.resolve())):
        raise SecurityBoundaryViolationError(f"Intento de Path Traversal detectado: {user_path}")
    if target_path.is_symlink():
        raise SecurityBoundaryViolationError(
            f"Acceso por enlace simbólico no permitido: {user_path}"
        )
    return target_path
```

### 3.2 Transcripción Literal y Subtítulos
* **Inmutabilidad de la Transcripción Literal:** La transcripción literal generada por el motor ASR (ej. Whisper) se almacena como artefacto inalterable (`literal_transcript.json`).
* **Subtitle Authority Service:** Únicamente el `Subtitle Authority Service` puede autorizar la publicación final de subtítulos.
* **Conservación de Links Palabra a Visual:** Las modificaciones lingüísticas realizadas por el **Subtitle Linguistic Editor** generan una capa semántica que mantiene siempre los punteros o índices hacia las palabras exactas y marcas de tiempo del audio original. El **Diseñador Visual** tiene prohibido alterar el texto aprobado.

---

## 4. Gestión de Secretos (Secrets Management)

```mermaid
classDiagram
    class SecretManager {
        <<interface>>
        +get_secret(key: str) SecretStr
        +has_secret(key: str) bool
    }
    class EnvSecretManager {
        -env_prefix: str
        +get_secret(key: str) SecretStr
        +has_secret(key: str) bool
    }
    class VaultSecretManager {
        -vault_client: Client
        +get_secret(key: str) SecretStr
        +has_secret(key: str) bool
    }
    SecretManager <|-- EnvSecretManager
    SecretManager <|-- VaultSecretManager
```

### 4.1 Interfaz Abstracta de Gestión de Secretos
El acceso a las credenciales se realiza estrictamente a través de una interfaz abstracta `SecretManager`. Los componentes no leen directamente `os.environ` ni inspeccionan archivos de configuración local.

### 4.2 Control de Plantillas y Entorno
* **`.env.example` Seguro:** El repositorio incluye únicamente la plantilla `.env.example` con los nombres de las variables permitidas (ej. `OPENAI_API_KEY=`, `ELEVENLABS_API_KEY=`), pero **nunca** valores reales ni ejemplos de llaves funcionales.
* **Degradación Elegante (Credenciales Opcionales):** Los adaptadores de proveedores externos (ej. síntesis de voz, transcripción en nube) se diseñan para ofrecer fallback local (ej. Whisper local / TTS local) si la credencial no está configurada, evitando fallos catastróficos del sistema.

### 4.3 Prevención en Control de Versiones
* `.gitignore` configurado rigurosamente para ignorar `.env`, `.env.local`, llaves PEM, secretos de GCP/AWS y cualquier carpeta de trabajo temporal.
* Uso recomendado de herramientas de escaneo de secretos como **gitleaks** o **detect-secrets** en hooks de pre-commit y pipelines de CI/CD.

---

## 5. Seguridad de Red (Network Security)

```mermaid
flowchart LR
    subgraph InternalSystem["Entorno Interno de Producción (Deny Default)"]
        Ag["Agentes & Pipeline"]
        Adapters["Adapters Oficiales (video-use, hyperframes, remotion)"]
    end

    subgraph ExternalNetwork["Red Externa (Allowlist Única)"]
        OpenAI["api.openai.com"]
        ElevenLabs["api.elevenlabs.io"]
    end

    Ag -->|Solo mediante| Adapters
    Adapters -->|HTTPS Sanitizado| ExternalNetwork
    Ag -.-x|Bloqueado: Llamadas Directas| ExternalNetwork
```

### 5.1 Bloqueo por Defecto (Network Deny by Default)
* Todos los servicios internos y workers deben operar sin acceso irrestricto a Internet.
* Las peticiones salientes hacia Internet están deshabilitadas por defecto y se canalizan únicamente a través de los **Adapters Oficiales** (`video-use-adapter`, `hyperframes-adapter`, `remotion-adapter`, etc.).

### 5.2 Whitelisting de Dominios
* Los adapters solo pueden conectarse a URLs remotas previamente registradas en una allowlist oficial de dominios permitidos (ej. endpoints oficiales de OpenAPI / Anthropic / ElevenLabs). Peticiones a dominios no listados se rechazan automáticamente.

### 5.3 Sanitización de HTML/JSX para Renderizado
* Al utilizar el `remotion-adapter` o `hyperframes-adapter` para renderizar componentes visuales o subtítulos dinámicos en HTML/React, cualquier cadena de texto proveniente de la transcripción o de la entrada del usuario es sanitizada para evitar ataques de inyección (XSS / HTML Injection) dentro del motor de renderizado de la plantilla.

---

## 6. Auditoría y Trazabilidad (Audit & Traceability)

### 6.1 Cadena de Rastreo `trace_id`
Cada ejecución de proyecto crea un árbol de trazabilidad indeleble. Todas las operaciones, solicitudes de agentes, cambios en la propuesta de la línea de tiempo y tareas de workers heredan y propagan el mismo `trace_id` y `parent_span_id`.

```mermaid
sequenceDiagram
    participant P as Proyecto (trace_id: tr-8821)
    participant TCS as Timeline Commit Service
    participant W as FFmpeg Worker
    participant LOG as Audit Log Store

    P->>TCS: Inicia modificación OTIO (span_id: sp-01)
    LOG-->>P: Log Trace (trace_id: tr-8821, action: TIMELINE_PROPOSAL)
    TCS->>W: Genera Render Parcial (span_id: sp-02)
    LOG-->>W: Log Trace (trace_id: tr-8821, artifact_id: art-4412)
    W-->>P: Artefacto Renderizado Guardado
```

### 6.2 Reglas de Registro de Auditoría
1. **Regla de la Huella:** Todo cambio en la línea de tiempo oficial debe ser registrado con su autor (Agente o Servicio), marca de tiempo UTC e ID de la propuesta en el log de auditoría (`audit.jsonl`).
2. **Acceso a Archivos:** Todo acceso a los archivos de la zona inmutable genera un registro auditable de lectura.
3. **Retención de Artefactos Temporales:** Los artefactos del workspace temporal se conservan durante el ciclo de vida de la sesión o según la directiva del proyecto (ej. 7 días), tras lo cual se aplica una tarea de purga automática respaldada por auditoría.

---

## 7. Resumen del Modelo de Amenazas (Threat Model Summary)

> *Nota: Este apartado constituye un resumen ejecutivo. El análisis exhaustivo de modelado de amenazas se encuentra detallado en `docs/threat-model.md`.*

### 7.1 Matriz de Amenazas y Controles

| Dimensión | Elementos Definidos |
| :--- | :--- |
| **Activos (Assets)** | Medios originales (video/audio), transcripción literal, subtítulos finales, credenciales de API, línea de tiempo OTIO oficial, renders masterizados. |
| **Actores (Actors)** | Agentes (Director, Editor Narrativo, Editor Lingüístico, Diseñador Visual, Diseñador de Audio, QA, Especialista condicional de acabado), Workers (FFmpeg, Whisper, Remotion), APIs externas, Usuarios/Operadores. |
| **Superficies de Ataque** | Endpoints de API REST/gRPC, entrada de parámetros en el sistema de archivos, vectores de argumentos a subprocesos, prompts enviados a modelos LLM. |

### 7.2 Amenazas Clave y Mecanismos de Control

```mermaid
graph TD
    Threat1["Prompt Injection"] --> Control1["Validación con Pydantic + Agent Allowlist + QA Agent"]
    Threat2["Path Traversal / Symlink Hijack"] --> Control2["validate_safe_path() + Resolve Check"]
    Threat3["Secret Leakage en Logs"] --> Control3["SecretManager + Sanitización de Logs + Pydantic Exclude"]
    Threat4["Modificación No Autorizada del Timeline"] --> Control4["Timeline Commit Service (Escritor Único OTIO)"]
    Threat5["Inyección de Comandos en FFmpeg"] --> Control5["Argument Vectors (shell=False) + Filtros Deshabilitados"]
```

1. **Prompt Injection (Inyección de Prompts):**
   * *Riesgo:* Un texto dentro de la transcripción o la entrada del usuario intenta dar órdenes al agente para omitir restricciones o alterar la línea de tiempo.
   * *Control:* Estricta separación entre datos y código de prompt. Los agentes utilizan esquemas de salida tipados Pydantic. El **QA Agent** valida que la salida cumpla con las reglas del negocio. El **Diseñador Visual** no puede modificar texto aprobado.

2. **Modificación No Autorizada de la Línea de Tiempo (Timeline Tampering):**
   * *Riesgo:* Un agente intenta modificar directamente la representación editorial oficial OpenTimelineIO (OTIO).
   * *Control:* Ningún agente tiene permisos de escritura directa en el archivo OTIO. El **Timeline Commit Service** es el **único escritor autorizado** de la línea de tiempo oficial.

3. **Inyección de Comandos en Subprocesos (Subprocess Command Injection):**
   * *Riesgo:* Creación de filtros o parámetros maliciosos para ejecutar código en el host a través de FFmpeg o intérpretes de comandos.
   * *Control:* Invocación de subprocesos exclusivamente con listas de argumentos binarias (`shell=False`). Prohibición absoluta de filtros FFmpeg proporcionados libremente por el usuario.

4. **Fuga de Secretos o Datos Sensibles:**
   * *Riesgo:* Exposición de llaves de API o transcripciones privadas en trazas de error o repositorios.
   * *Control:* Implementación de `SecretManager`, exclusión de payload sensible en los logs (solo IDs de artefactos), uso de `.gitignore` y escaneo automático de secretos.

---

## 8. Cumplimiento de Reglas Arquitectónicas Core

Este documento y el diseño del sistema garantizan el cumplimiento estricto de las 20 reglas arquitectónicas core:

1. **Flujo determinista asistido por agentes:** Las operaciones audiovisuales son funciones deterministas fuertemente tipadas.
2. **Separación de roles:** Los agentes deciden; los skills encapsulan procedimientos; los workers ejecutan; los validadores verifican.
3. **Protección del timeline:** Ningún agente modifica directamente el timeline oficial.
4. **Protección de originales:** Ningún agente u operación sobrescribe archivos originales.
5. **Sin shell arbitrario:** Prohibida la ejecución de comandos shell arbitrarios.
6. **Funciones tipadas:** Las operaciones audiovisuales se exponen como funciones tipadas.
7. **Formato OTIO:** OpenTimelineIO es la representación editorial oficial.
8. **Escritor único de timeline:** Timeline Commit Service es el ÚNICO escritor del timeline.
9. **Escritor único de subtítulos:** Subtitle Authority Service es la ÚNICA autoridad para la publicación de subtítulos.
10. **Inmutabilidad de la transcripción:** La transcripción literal nunca se sobrescribe.
11. **Punteros de subtítulos:** El texto visual del subtítulo mantiene vínculos con las palabras de origen.
12. **Restricción del Diseñador Visual:** El Diseñador Visual no puede cambiar el texto aprobado.
13. **Uso de adapters oficiales:** Video Use, HyperFrames y Remotion se consumen mediante sus adaptadores oficiales (`video-use-adapter`, `hyperframes-adapter`, `remotion-adapter`).
14. **Estado fuera de conversaciones:** El estado oficial reside fuera de las conversaciones de agentes.
15. **Agentes efímeros:** Las instancias de agentes son efímeras.
16. **Concurrencia de agentes:** Máximo dos agentes de razonamiento concurrentes.
17. **Idempotencia:** Los workers son idempotentes.
18. **Inmutabilidad y hash:** Los originales son inmutables e identificados por hash (SHA-256).
19. **Sin secretos en Git:** Ningún secreto, video real, transcripción sensible ni credencial en Git.
20. **Trazabilidad total:** Cada acción deja huella (`trace_id`).
