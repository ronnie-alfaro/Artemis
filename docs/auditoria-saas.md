# Preparación operativa de Artemis SaaS

Artemis permite a equipos operar agentes conversacionales en WhatsApp y Telegram desde una consola administrativa. La edición disponible funciona como instalación privada administrada. Este documento define las condiciones que deben cumplirse antes de incorporar clientes a un servicio compartido.

## Alcance de la edición actual

| Área | Implementación en el repositorio |
| --- | --- |
| Canales y agentes | Configuración de WhatsApp y Telegram, perfiles de agente y asignación de habilidades desde el panel. |
| Acceso administrativo | El Compose principal exige una configuración de acceso. Los endpoints de instalación utilizan sesión administrativa o credencial de automatización. Las cuentas pendientes de Olympus permanecen deshabilitadas. |
| Propiedad de canales | Las conexiones persistidas de WhatsApp y Telegram se guardan por propietario y proveedor. El contexto de cifrado incluye ambos valores. Las credenciales del entorno siguen bajo el ámbito de la instalación. [Aislamiento por cuenta](aislamiento-cuentas.md) |
| Ejecución | Las operaciones sensibles pueden requerir aprobación humana. Los workers de desarrollo usan permisos y recursos de la instalación. |
| Telemetría y entrega | Métricas autenticadas cuando la API está protegida, pruebas de componentes en CI, análisis de secretos y escaneo de imágenes. Las condiciones para publicar imágenes se definen en los flujos de GitHub Actions. |

## Criterios para incorporar clientes

Los responsables de cada área se indican por función. Antes del piloto, dirección debe asignar una persona a cada función y registrar la evidencia de aceptación del control.

| Etapa | Responsable | Evidencia de aceptación |
| --- | --- | --- |
| Piloto | Plataforma y seguridad | Aislamiento comprobado entre dos cuentas para sesiones, agentes, conversaciones, memoria, aprobaciones, webhooks y entregas diferidas. Pruebas de lectura, escritura y reintentos con identificadores coincidentes. |
| Piloto | Plataforma y seguridad | Trabajos vinculados a su cuenta desde la solicitud hasta la entrega. Cualquier worker habilitado para clientes demuestra separación de ejecución, red, credenciales y almacenamiento, con límites de recursos por cuenta. |
| Piloto | Seguridad | Credenciales de automatización por ámbito, con revocación y rotación probadas. Acceso a secretos autorizado por cuenta e integración. Registro de acciones administrativas y accesos sin datos sensibles. |
| Piloto | Operaciones | Restauración ensayada de PostgreSQL, memoria, colas y claves aplicables. Registro de integridad y tiempos reales de recuperación. Alertas probadas para indisponibilidad de dependencias y atraso de colas. |
| Disponibilidad comercial | Producto y soporte | Alta, baja, recuperación de acceso y gestión de incidentes documentadas y ensayadas. Titulares, horarios y canales de escalamiento definidos. |
| Disponibilidad comercial | Producto y operaciones | Cuotas, reglas de retención, exportación y borrado comprobadas por cuenta. Objetivos de servicio y recuperación definidos a partir de mediciones operativas. |
| Disponibilidad comercial | Ingeniería y seguridad | Entrega validada en staging, controles requeridos y revisión en `main`, publicación trazable y plan de reversión probado, incluidas las migraciones de datos. |

## Operación y gobierno de releases

- **Incidentes.** Operaciones mantiene el registro de severidad, impacto por cuenta, responsable, comunicaciones y acciones de seguimiento. Seguridad participa cuando hay indicios de exposición o pérdida de datos.
- **Cambios.** Ingeniería registra la versión, los cambios de esquema, las comprobaciones de staging y el procedimiento de reversión. Operaciones verifica salud, dependencias, colas y entrega tras el despliegue.
- **Dependencias.** Seguridad revisa los resultados de escaneo y documenta cada excepción con alcance, responsable y fecha de revisión. Las excepciones históricas de ChromaDB corresponden al servidor independiente. La instalación descrita usa `PersistentClient` en el proceso de la API.
- **Compromisos con clientes.** Producto y operaciones aprueban las condiciones de soporte, retención y disponibilidad después de verificar los controles de la etapa correspondiente.

[Despliegue](deployment.md) · [Seguridad](security.md) · [Aislamiento por cuenta](aislamiento-cuentas.md) · [Hoja de ruta](roadmap.md)
