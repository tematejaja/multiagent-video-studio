# ADR 0003: Consumo de Skills Oficiales mediante Adapters Propios

## Estatus
Aprobado (Approved)

## Fecha
2026-07-26

## Contexto y Problema
Las herramientas de procesamiento y edición de video **Video Use**, **HyperFrames** y **Remotion** distribuyen cada una sus *skills* oficiales (archivos `SKILL.md`, scripts ejecutables, esquemas de configuración y plantillas). Estas *skills* encapsulan capacidades complejas de análisis, composición 2D, renderizado dinámico y generación de secuencias.

Sin embargo, en el sistema `multiagent-video-studio`, el consumo directo de estas *skills* externas presenta serios riesgos arquitectónicos:
1. **Corrupción de Estado Oficial**: Las herramientas *upstream* no conocen las reglas de inmutabilidad del sistema (por ejemplo, OpenTimelineIO [OTIO] como representación editorial oficial o el *Timeline Commit Service* como único escritor autorizado). Permitirles modificar el estado directamente violaría las garantías del sistema.
2. **Inestabilidad por Cambios Externos**: La evolución no controlada de repositorios o paquetes globales puede romper los contratos de ejecución o introducir comportamientos no deterministas.
3. **Violación de Límites de Autoridad**: Herramientas de composición como HyperFrames o Remotion podrían alterar inadvertidamente el texto aprobado de subtítulos si no se imponen restricciones de solo lectura a nivel de contrato.
4. **Carga de Mantenimiento y Complicaciones de Licencia**: Duplicar o bifurcar (*fork*) el código fuente de proyectos externos genera deuda técnica insostenible.

Por ende, se requiere un mecanismo estandarizado para consumir *skills* oficiales externas manteniendo el aislamiento, el determinismo y la integridad del estado oficial.

## Drivers de Decisión
* **Inmutabilidad y Autoridad Única**: Ningún componente externo debe escribir directamente sobre la línea de tiempo oficial (OTIO) o sobre los subtítulos publicados.
* **Separación de Responsabilidades**: Las *skills* encapsulan procedimientos; los *adapters* traducen contratos e imponen restricciones; las herramientas *upstream* realizan el procesamiento pesado.
* **Trazabilidad y Auditoría**: Cada versión de *skill* debe estar fijada (*pinned*) y ser plenamente auditable en repositorios de código.
* **Cero Duplicación**: Aprovechar capacidades existentes sin copiar o forquear código fuente original.

## Decisión

Adoptar un patrón de **Adapters Propios para el Consumo de Skills Oficiales**, estructurado bajo las siguientes reglas obligatorias:

### 1. Registro de Skills (`catalog.yaml`)
Cada *skill* oficial *upstream* consumida por el sistema debe registrarse explícitamente en `catalog.yaml` especificando:
* `repository_url`: URL oficial del repositorio origen.
* `upstream_owner`: Entidad o mantenedor del proyecto *upstream*.
* `license`: Licencia del proyecto.
* `selected_version_or_commit`: Tag o SHA del *commit* fijado (*pinned*) obligatoriamente.
* `capabilities`: Lista de capacidades declaradas (ej. `[transcription, rough_cut, overlay_2d]`).
* `limitations`: Restricciones identificadas.
* `security_risks`: Evaluación de riesgos de seguridad.
* `adapter_required`: `true` (requerido para todas las *skills* externas).

### 2. Capa de Adapters Propios (`video-use-adapter`, `hyperframes-adapter`, `remotion-adapter`)
Los *adapters* son capas delgadas (*thin layers*) desarrolladas dentro del sistema que cumplen las siguientes funciones:
* **Traducción de Contratos**: Traducen entre los formatos/contratos de la *skill* externa y los contratos de datos tipados internos del estudio.
* **Aplicación de Permisos de Estado**: Imponen restricciones de acceso. Por ejemplo, en `hyperframes-adapter`, el campo `display_text` de los subtítulos es estrictamente de **solo lectura** para evitar que la herramienta modifique la redacción aprobada por el *Subtitle Linguistic Editor*.
* **Validación I/O**: Verifican esquemas de entrada y salida antes y después de invocar la *skill*.
* **Normalización de Errores**: Capturan excepciones externas y las transforman en errores estructurados internos.
* **Trazabilidad Integrada**: Registran eventos de auditoría y trazas de ejecución (*traceability*).
* **Integración con el Plano de Estado**: Transmiten propuestas de edición exclusivamente hacia los servicios autorizados (*Timeline Commit Service* y *Subtitle Authority Service*).

> **Regla de ORO**: Los *adapters* NO contienen lógica de procesamiento audiovisual en sí misma; únicamente actúan como fachada, validador y puente de comunicación.

### 3. Reglas de Enrutamiento Programático (Routing Rules)
El sistema enruta los requerimientos de edición a las *skills* oficiales mediante reglas programáticas deterministas:

| Herramienta / Skill | Enrutamiento / Dominio de Responsabilidad | Adapter Propietario |
| :--- | :--- | :--- |
| **Video Use** | Análisis de video, transcripción inicial, generación de propuestas de corte preliminar (*rough cut proposals*). | `video-use-adapter` |
| **HyperFrames** | Composición 2D en tiempo real (subtítulos visuales, *captions*, *lower thirds*, superposiciones gráficas). | `hyperframes-adapter` |
| **Remotion** | Renderizado dinámico de plantillas parametrizadas y composiciones complejas basadas en datos (*data-driven compositions*). | `remotion-adapter` |

### 4. Gestión de Versiones y Auditoría (`skills audit`)
* Queda strictly prohibido usar versiones flotantes (`latest`, `main`, `master`).
* El CLI del sistema proporcionará el comando `skills audit` para:
  * Verificar la integridad de los *commits* y versiones fijadas en `catalog.yaml`.
  * Detectar vulnerabilidades o desviaciones de contrato frente a las *skills* *upstream*.
  * Validar que cada *skill* registrada cuente con su correspondiente *adapter* implementado y probado.

## Diagrama de Arquitectura de Adapters

```mermaid
graph TD
    subgraph Agents ["Plano de Agentes (Reasoning)"]
        VE["Visual Designer"]
        NE["Narrative Editor"]
    end

    subgraph Adapters ["Capa de Adapters Propios (Thin Layers)"]
        VUA["video-use-adapter"]
        HFA["hyperframes-adapter"]
        RMA["remotion-adapter"]
    end

    subgraph UpstreamSkills ["Skills Oficiales Upstream (External)"]
        VU["Video Use Skill"]
        HF["HyperFrames Skill"]
        RM["Remotion Skill"]
    end

    subgraph StatePlane ["Plano de Estado Oficial"]
        TCS["Timeline Commit Service (OTIO)"]
        SAS["Subtitle Authority Service"]
    end

    NE -->|Propuesta de Corte| VUA
    VE -->|Composición 2D| HFA
    VE -->|Plantilla Dinámica| RMA

    VUA -->|Contrato Traducido| VU
    HFA -->|Contrato Traducido / Text Read-Only| HF
    RMA -->|Contrato Traducido| RM

    VUA -->|Propuesta OTIO| TCS
    HFA -->|Overlay Layout Proposal| TCS
    RMA -->|Rendered Segment Proposal| TCS

    TCS -->|Commit Oficial| StatePlane
```

## Consecuencias

### Positivas
* **Control Estricto de Cambios Externos**: La fijación de versiones (*pinning*) e inspección mediante `skills audit` evita sorpresas por cambios imprevistos en repositorios externos.
* **Independencia Tecnológica (No Vendor Lock-in)**: Los *adapters* desacoplan la lógica interna del estudio de las APIs específicas de las herramientas de renderizado o composición.
* **Garantía de Inmutabilidad del Estado**: Se evita que herramientas externas escriban directamente sobre la línea de tiempo o sobre los subtítulos aprobados.
* **Reusabilidad Máxima**: Se aprovechan *skills* oficiales de alto nivel mantenidas por la comunidad sin asumir su carga de mantenimiento.

### Negativas / Riesgos
* **Capa Adicional de Indirección**: Añade complejidad ligera de mantenimiento en la capa de *adapters*.
* **Mantenimiento de Compatibilidad**: Al actualizar versiones fijadas de las *skills* *upstream*, los *adapters* deben auditarse y actualizarse si existen cambios de contrato en la herramienta externa.

## Alternativas Rechazadas

1. **Bifurcar (*fork*) los repositorios *upstream***
   * *Razón de rechazo*: Carga de mantenimiento inmanejable para sincronizar mejoras y posibles complicaciones o inconsistencias de licencias.
2. **Copiar el contenido de los archivos `SKILL.md` dentro del proyecto**
   * *Razón de rechazo*: Viola el principio de fuente única de verdad, provoca obsolescencia rápida (*stale documentation*) y pierde la trazabilidad de versión origen.
3. **Dependencia directa de herramientas *upstream* sin Adapter**
   * *Razón de rechazo*: Inaceptable. Permitiría que librerías o scripts externos escriban directamente sobre el timeline (OTIO) o alteren textos de subtítulos sin pasar por las autoridades oficiales (*Timeline Commit Service* y *Subtitle Authority Service*).
4. **Construir toda la tecnología de edición/composición desde cero**
   * *Razón de rechazo*: Duplicación ineficiente de esfuerzos y reinvención de herramientas robustas y probadas como Remotion, HyperFrames y Video Use.

## Cumplimiento de Reglas Arquitectónicas
* **Reglas 7 y 8**: El estado editorial reside en OTIO y solo es modificable a través del *Timeline Commit Service*. Los *adapters* envían propuestas, nunca escrituras directas.
* **Reglas 9 y 12**: `display_text` es de solo lectura para HyperFrames/Visual Designer; la autoridad sobre subtítulos reside únicamente en *Subtitle Authority Service*.
* **Regla 13**: Video Use, HyperFrames y Remotion son consumidos mediante *skills* oficiales y *adapters* propios — nunca recreados.
* **Regla 20**: Toda invocación a través de un *adapter* genera registros de trazabilidad y auditoría.
