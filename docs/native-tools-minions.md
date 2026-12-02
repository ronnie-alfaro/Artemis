# Function Calling y minions: arquitectura base

## Contratos y límites

`NativeTools` adapta `ToolRegistry` sin comandos de texto. Cada herramienta registra
un modelo Pydantic estricto que genera JSON Schema, una capacidad y el runner
existente. `schemas(context)` produce el catálogo function/tool calling; `execute`
valida argumentos, permisos, activación actual, timeout y confirmación. La primera
migración incluye memory.search, memory.remember y memory.forget. Los agentes de
texto existentes continúan funcionando. No se añade un proveedor LLM ni se cambia
su bucle de conversación en esta entrega.

El contexto se construye en el servidor: identidad autenticada, conversación y
capacidades obtenidas de la configuración vigente del panel. Nunca aceptar estas
propiedades del modelo. El callback `enabled` permite volver a consultar la
configuración al ejecutar, incluso si se desactivó después de generar el catálogo.
La composición inicial exige capacidades explícitas; no interpreta una lista vacía
como permiso universal. El llamador debe renovar el contexto o instalar un resolver
de configuración para reflejar cambios del panel en tareas encoladas.

## Confirmación

Toda mutación nativa requiere ApprovalStore, aunque el runner legado no la exija.
Flujo: request_approval → panel existente approve/reject → execute con approval_id.
La aprobación queda vinculada a agente, conversación, herramienta y argumentos
normalizados, tiene caducidad y se reclama antes del primer await. Una operación
fallida o interrumpida consume la aprobación; no hay reintentos automáticos.
Las confirmaciones legadas no cambian. Los procesos distribuidos requieren una
reclamación transaccional compartida antes de habilitar múltiples ejecutores.

## Minions efímeros

`MinionDispatcher.submit` devuelve inmediatamente un trabajo con UUID, nombre
mitológico con sufijo aleatorio, mitología, estado, tarea y target. La tarea pública
es el nombre de herramienta: argumentos y resultados quedan fuera de telemetría.
Estados: pending → running → completed/failed/cancelled. Ejecución concurrente con
semáforo, capacidad limitada, plazo total que incluye espera en cola, cancelación
al cerrar y retención acotada. No son agentes autónomos con autoridad adicional.

`LocalExecutor` utiliza el mismo control nativo. `HTTPExecutor` exige destino HTTPS
configurado, autenticación y no sigue redirecciones. `SSHExecutor` usa argv sin
shell local, host configurado, host keys verificadas y comando remoto fijo
`artemis-minion-worker`; intercambia JSON por stdin/stdout. Cancelar SSH termina el
cliente local; no garantiza terminar una operación ya iniciada en el servidor.

Los destinos remotos se inyectan desde configuración confiable, nunca desde el
modelo. Sus adaptadores implementan el transporte, no despliegan workers. El worker
debe autenticar al coordinador, reconstruir permisos desde su configuración,
validar FunctionCall y deduplicar job_id. Las aprobaciones locales no se transfieren:
las mutaciones remotas deben obtener confirmación en el worker o implementar un
protocolo firmado y transaccional. No habilitar workers que omitan este control.

## Ejecución de habilidades

El orquestador envía a `MinionDispatcher` los nodos de habilidades del plan.
Esto se aplica a cualquier agente registrado, incluidas las habilidades nuevas.
Los nodos de conversación y estado se resuelven en el coordinador. Los minions
locales comparten un límite de cuatro ejecuciones y respetan los permisos,
confirmaciones y límites de tiempo de cada habilidad. Las operaciones del mismo
agente y conversación se ejecutan en serie para conservar su estado.

En WhatsApp y Telegram, PostgreSQL guarda los comandos directos y las decisiones
de habilidad del asistente. El bridge usa colas separadas para los turnos de
conversación y las habilidades. Así un chat puede seguir enviando mensajes y
ejecutar una habilidad distinta mientras espera una tarea. El bridge revalida la
asignación antes de ejecutar y entrega el resultado a la conversación de origen.
El buzón guarda el avance de cada entrega, incluidos los menús y las imágenes.

Si un minion se interrumpe antes de empezar, el trabajo vuelve a estar disponible
en la cola. Si ya empezó y se pierde la comunicación con el ejecutor, la
recuperación informa que el resultado es incierto y evita repetir la operación.
La autorización de Google queda vinculada al chat y la confirmación a la
operación que estaba pendiente cuando llegó el mensaje.

## Integración y telemetría

La aplicación compone `native_tools` y `minions` en `app.state`, con destino local.
La API administrativa existente protege estas rutas:

- GET /api/v1/tools/contracts para consultar inventario de esquemas.
- GET /api/v1/minions para consultar el historial reciente de ejecuciones.
- GET /api/v1/minions/events?after=N para eventos y cursores de retención.

La telemetría del minion conserva el nombre de la capacidad y su estado. El
historial de telemetría se reinicia con el proceso. La cola de chat y su buzón
se mantienen en PostgreSQL. Los transportes remotos quedan disponibles para
herramientas nativas que tengan un destino y una política configurados.

Los nombres enviados al proveedor sustituyen puntos por `__` (`memory__search`),
compatibles con APIs que restringen nombres de funciones. FunctionCall los
normaliza al nombre interno. Los argumentos son objetos JSON.
