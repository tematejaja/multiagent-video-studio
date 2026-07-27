# Política de Seguridad / Security Policy

## Supported Versions / Versiones Soportadas

Actualmente, las siguientes versiones están siendo soportadas con actualizaciones de seguridad:

| Versión | Soportada |
| ------- | --------- |
| 1.0.x   | ✅ Sí     |
| < 1.0   | ❌ No      |

## Reporting a Vulnerability / Cómo reportar una vulnerabilidad

*Por favor no reportes vulnerabilidades de seguridad a través de issues públicos.*

Si encuentras una vulnerabilidad, por favor contáctanos de manera privada al correo oficial de los mantenimientos del proyecto o a través del mecanismo de Security Advisories de GitHub de este repositorio. Nos comprometemos a confirmar la recepción en 48 horas y proporcionar un cronograma de parche.

## Prácticas de Seguridad (Security Practices)

Este proyecto rige su arquitectura bajo estrictas reglas de seguridad (Non-Negotiable Rules). Todos los contribuidores y agentes deben adherir a ellas:

1. **No Secrets en Git:** Bajo ninguna circunstancia se debe subir credenciales, claves de API, secretos de estado o cualquier información sensible al repositorio Git.
2. **Originales Inmutables:** Los medios originales (video, audio, etc.) no deben ser sobreescritos nunca y siempre deben identificarse por su hash correspondiente.
3. **Validación de Rutas (Path Validation):** Cualquier operación en el sistema de archivos debe validar que los paths de salida y lectura se mantengan restringidos al espacio de trabajo designado, evitando ataques de path traversal.
4. **Sandboxed Execution:** Ningún agente puede ejecutar comandos de shell arbitrarios (Ej. No `subprocess.run(user_input, shell=True)` u operaciones sin un validador de skill).
5. **Aislamiento de Estado Oficial:** El estado oficial del proyecto (Timeline, Subtítulos Aprobados) se mantiene fuera de las conversaciones de los agentes y es solo modificado por los servicios de autoridad (Timeline Commit Service, Subtitle Authority Service).
