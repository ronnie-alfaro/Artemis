# Auditoría de preparación SaaS

Artemis puede seguir operando como instalación administrada por Ronnie. La apertura a clientes queda condicionada al aislamiento de datos y ejecución. Las cuentas que se preparan en Olympus siguen pendientes durante esta etapa.

## Controles de esta revisión

| Área | Control |
| --- | --- |
| Autenticación | El Compose principal exige una configuración de acceso válida. Los endpoints de instalación solo admiten una sesión administrativa o el token de automatización existente. |
| Telemetría | Las métricas requieren autenticación cuando la API está protegida. El identificador de ruta en Prometheus usa la plantilla del endpoint o un valor fijo. |
| Respuestas y navegador | El API marca las respuestas como `no-store`, limita el identificador de solicitud y deshabilita la documentación interactiva en producción. El proxy limita orígenes de formularios y bloquea objetos embebidos. |
| Compilaciones | GitHub Actions usa acciones fijadas por SHA. Python, Node y Rust toman dependencias de sus archivos de bloqueo. Las imágenes de aplicación fijan sus bases por digest y el modelo de embeddings fija su revisión. |
| Entrega | CI prueba los tres componentes, ejecuta integraciones con PostgreSQL y el bridge de prueba, y escanea sus imágenes. Las releases requieren CI, escanean cada imagen publicable y suben a GHCR la imagen que pasó ese escaneo. Los escaneos bloquean vulnerabilidades altas y críticas con corrección disponible. CodeQL conserva SARIF para revisión cuando Code Scanning no está disponible. |

## Dependencias revisadas

Se actualizaron `certifi` y `pytest` tras detectar versiones vulnerables. Las imágenes instalan parches de su distribución y la web usa Nginx de Alpine, sin módulos opcionales. El escaneo de Python conserva excepciones explícitas para cuatro avisos de ChromaDB sin corrección reportada por el catálogo de avisos al revisar el proyecto. Se refieren al servidor independiente y sus controles de acceso. Artemis usa `PersistentClient` en proceso. Mantener ChromaDB sin un servidor HTTP y revisar esas excepciones regularmente es parte del criterio de operación.

## Requisitos antes de habilitar clientes

| Prioridad | Hallazgo | Criterio de salida |
| --- | --- | --- |
| P0 | Los almacenes de agentes, canales, memoria, webhooks, notificaciones y trabajos todavía comparten el ámbito de instalación. | Identificador de cuenta obligatorio en la sesión, las consultas y los trabajos, con pruebas persistentes entre dos cuentas para lectura, escritura y entrega asíncrona. |
| P0 | Codex, Antigravity y el bridge operan recursos de la instalación. | Aislar ejecución, red, almacenamiento y credenciales por cuenta antes de habilitar estos workers para clientes. Mantener límites de tiempo y recursos por cuenta. |
| P0 | El token de automatización conserva privilegios administrativos amplios. OpenBao deriva el cifrado por integración; el AppRole tiene acceso al ámbito de instalación. | Inventariar consumidores del token y migrarlos a credenciales con ámbitos y revocación. Incluir dueño e identificador en el contexto de cada secreto y autorizar las operaciones en el servicio que consume la credencial. |
| P1 | Alta de usuarios, recuperación, autenticación reforzada y auditoría aún están acotadas. | Probar invitaciones de un solo uso, revocación y recuperación. Exigir autenticación reforzada para funciones administrativas y retener eventos sin secretos. |
| P1 | PostgreSQL, OpenBao y los servicios de ejecución dependen de un host; la disponibilidad de la API no ejercita todas las dependencias. | Probar restauración coordinada de PostgreSQL y OpenBao, definir objetivos de recuperación, readiness de dependencias y alertas operativas. |
| P1 | Faltan controles y procesos comerciales por cuenta. | Definir cuotas, retención y borrado de datos, auditoría, responsables de incidentes y validación repetible de releases en staging. |

La API de GitHub reportó que `main` carece de protección. Antes de publicar releases comerciales, exige checks y revisión en esa rama y limita quién puede crear etiquetas de versión. El escaneo automatizado complementa la revisión humana y las pruebas de aislamiento.
