# Olympus y conexiones

El panel de usuario de Artemis muestra Inicio, Agentes, Conexiones, Recordatorios y Ajustes. Olympus conserva las herramientas de instalación, incluidos Cerebro, Context Builder, Webhooks globales y Habilidades. Los enlaces anteriores siguen funcionando para el administrador.

`/olympus` exige la sesión web de administrador. El token heredado de la API conserva su uso para automatizaciones y no concede acceso al directorio de Olympus. Preparar o suspender una cuenta y revocar las otras sesiones del administrador requiere haber iniciado sesión en los últimos diez minutos. Las operaciones se registran en PostgreSQL. Las cuentas pendientes carecen de credenciales y acceso hasta que los agentes, canales, memoria y ejecución estén aislados por propietario. El despliegue no crea cuentas de ejemplo.

## Visor de tareas

En **Olympus → Tareas**, selecciona un usuario y abre el agente y el estado que
quieres revisar. El visor incluye Codex, Antigravity, conversación y tareas
programadas. Muestra el total por rama y hasta 50 tareas recientes en cada una.
Busca por ID completo o por el prefijo que aparece en el chat para encontrar una
tarea anterior.

El detalle incluye la petición, el resultado o error registrado, el canal, las
fechas y, cuando están disponibles, la entrega y los intentos del proveedor. Para
un fallo de Codex o Antigravity muestra la referencia al registro en el host del
trabajador. El visor es de solo lectura.

Las colas existentes pertenecen al administrador de esta instalación. Las
cuentas pendientes o suspendidas no tienen una cola propia.

## Cifrado local

El cifrado local usa AES-256-GCM de la biblioteca `cryptography`, con un nonce aleatorio por escritura y el propósito de la conexión autenticado con cada registro. La clave AES se deriva con HKDF de la clave de cifrado existente, cuyo valor queda en el entorno del servidor, fuera de PostgreSQL. Conserva la clave en un respaldo protegido y separado de los respaldos de la base.

El lector admite configuraciones Fernet anteriores. Con la API actualizada se puede revisar y migrar las configuraciones persistidas en una sola transacción.

```bash
docker compose exec -T artemis-api python -m app.infrastructure.migrate_config_kms --local
docker compose exec -T artemis-api python -m app.infrastructure.migrate_config_kms --local --apply
```

Una imagen anterior a esta actualización solamente puede leer Fernet local. Conserva un respaldo previo a la migración si necesitas volver a esa versión. El código actualizado conserva la opción de AWS KMS y no modifica los secretos que ya suministra Compose por entorno.

El cifrado autentica hoy el tipo de integración, que todavía pertenece a la instalación. Cuando se introduzcan conexiones por usuario, el propósito deberá incorporar el identificador del dueño y de la conexión. Un servidor comprometido con acceso a la clave local puede descifrar las configuraciones.

[OpenBao](https://openbao.org/) es una opción de código abierto para separar la custodia de secretos en otro servicio. El cifrado local permite mantener por ahora el despliegue existente.
