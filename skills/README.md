# Capa de Skills y Adapters (Skills Layer)

Este paquete gestiona la integración con herramientas y capacidades upstream (`Video Use`, `HyperFrames`, `Remotion`, `ElevenLabs`, `FFmpeg`) en cumplimiento estricto de **ADR 0003 (Consumo de Skills Oficiales mediante Adapters Propios)**.

## Estructura del Directorio

```
skills/
├── adapters/          # Adapters propios y delgados para consumo seguro de skills upstream
├── custom/            # Skills propios del sistema (subtítulos, validación semántica, layout)
├── registry/          # Catálogo oficial de skills upstream y cargador programático
│   ├── catalog.yaml   # Registro inmutable de skills con versiones pinneadas y reglas de ruteo
│   ├── schema.py      # Esquemas Pydantic v2 para validación del catálogo
│   └── loader.py      # Funciones de carga y consulta del catálogo
└── README.md          # Esta guía
```

## Regla de Oro: Ninguna Invocación Directa

Ningún agente del Plano Cognitivo puede invocar CLI o librerías externas directamente. Todos los accesos deben realizarse a través de los adaptadores en `skills/adapters/`, los cuales aseguran:
1. **Inmutabilidad**: Prohibición de sobrescritura de videos originales o textos aprobados.
2. **Aislamiento**: Restricción de lectura y escritura al workspace del proyecto activo.
3. **Determinismo**: Eliminación de variables aleatorias o dependientes del reloj del sistema.
4. **Trazabilidad**: Emisión de logs vinculados al `trace_id` sin exponer secretos ni tokens.

Para un desglose técnico completo de las capacidades, limitaciones y riesgos de cada skill upstream, consulte el informe de auditoría en [`docs/skills-audit.md`](file:///C:/Users/Asus%20VivoBook/.gemini/antigravity/scratch/multiagent-video-studio/docs/skills-audit.md).
