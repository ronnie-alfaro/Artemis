# OpenBao dentro de Artemis

OpenBao funciona junto a PostgreSQL y la API en el Compose principal. Por defecto, solo la API y OpenBao están en la red privada `secrets-internal`. El servicio tiene almacenamiento persistente, TLS interno y auditoría con rotación de logs. No publica puertos.

## Puesta en marcha

Desde la raíz del repositorio y como administrador del host Docker:

```bash
python3 scripts/openbao_setup.py prepare
docker compose up -d --no-deps openbao
python3 scripts/openbao_setup.py bootstrap
```

El asistente inicializa OpenBao, comprueba Transit con un AppRole limitado a cifrar y descifrar las configuraciones de Artemis y revoca el token inicial de administración. La clave de apertura está en `/var/lib/artemis-openbao/recovery/unseal-key`. Haz una copia protegida fuera del servidor y separada del respaldo del volumen de OpenBao. Por defecto esta instalación de un nodo usa una sola clave de apertura. El modo de producción se basa en un sello Shamir; sin apertura automática, después de reiniciar OpenBao, ábrelo desde el host. El comando también aparece en los logs de cada arranque (`docker compose logs openbao`).

```bash
python3 scripts/openbao_setup.py unseal
python3 scripts/openbao_setup.py verify
```

El directorio del host contiene TLS, las credenciales AppRole y la clave de apertura. La API monta solamente el certificado de confianza y el AppRole, en modo de solo lectura. Para usar otro directorio, configura `ARTEMIS_OPENBAO_STATE_DIR` en el Compose y pasa esa misma ruta con `--state-dir` en el asistente. Para proteger material criptográfico en memoria, mantén el swap del host deshabilitado o cifrado.

## Apertura automática al levantar Compose

Después del bootstrap y de verificar Transit, añade esta línea al archivo local `.env` en Linux si usas el Compose principal:

```dotenv
COMPOSE_FILE=docker-compose.yml:docker-compose.unseal.yml
```

Ejecuta `docker compose up -d`. El contenedor temporal `openbao-unseal` consulta el estado por TLS en la red privada y abre OpenBao solo si está sellado. La API espera a que termine correctamente y a que OpenBao y PostgreSQL estén saludables. Es normal que el auxiliar figure como `Exited (0)`. Si falla, consulta `docker compose logs openbao-unseal` y comprueba los archivos de apertura y TLS antes de repetir el arranque.

Actívalo solo en un host de confianza. El auxiliar puede leer la clave de apertura completa y el certificado público mediante montajes de solo lectura. Esto permite abrir la bóveda sin intervención humana. La API no recibe la clave. Para recuperar el procedimiento manual, quita el archivo adicional de `COMPOSE_FILE`.

Si indicas archivos con `-f`, incluye también `-f docker-compose.unseal.yml`. Un reinicio aislado de OpenBao o del daemon Docker no ejecuta el auxiliar. En ese caso ejecuta de nuevo `docker compose up -d` o usa la apertura manual.

## Activación y migración

Tras verificar Transit, fija `ARTEMIS_OPENBAO_ENABLED=true` en el entorno del Compose y recrea la API. Las nuevas escrituras de credenciales usan Transit. PostgreSQL guarda el texto cifrado; OpenBao custodia la clave y deriva el cifrado según el propósito de la conexión. Ante un fallo de OpenBao, las escrituras nuevas fallan de forma explícita. La API sigue leyendo los registros preexistentes mediante sus claves anteriores. Esos registros y las credenciales que se inyectan por entorno pueden seguir funcionando mientras OpenBao esté sellado; los registros Transit requieren que esté abierto.

Para migrar registros persistidos, conserva un respaldo de PostgreSQL anterior a la migración, así como sus claves anteriores. Mantén un respaldo del nuevo volumen y de su material de apertura por separado. El comando primero puede contar los registros pendientes, luego aplica la migración en una transacción:

```bash
docker compose exec -T artemis-api python -m app.infrastructure.migrate_config_kms --openbao
docker compose exec -T artemis-api python -m app.infrastructure.migrate_config_kms --openbao --apply
```

El diseño actual cifra por tipo de conexión. El aislamiento de secretos entre cuentas exige añadir la identidad del propietario al contexto de Transit cuando las conexiones tengan dueño. Si desaparece el AppRole o necesitas modificar políticas, usa el procedimiento oficial de [generación de un token raíz con la clave de apertura](https://openbao.org/docs/commands/operator/generate-root/). El proceso normal de Artemis no utiliza ese token.

## Credenciales de servicio

La API lee los archivos cifrados de `service-secrets` bajo el directorio de
OpenBao. Al arrancar, los descifra con Transit y conserva los valores en
memoria. Los archivos se montan en la API en modo de solo lectura. El token
compartido del Context Builder se monta por separado en la API y en el bridge
como `bridge-secrets/context-token`; el bridge no recibe el AppRole de la API.

Para importar una instalación que todavía tenga los secretos en Compose, ejecuta
`python3 scripts/openbao_service_secrets.py import-compose` en el host, antes de
retirarlos de la fuente anterior. El importador comprueba el descifrado y rechaza
sobrescribir por accidente un valor diferente. El comando
`python3 scripts/openbao_service_secrets.py verify` verifica los archivos
existentes sin mostrar valores.

`github_sync.py` lee el token cifrado con OpenBao Transit en el host. También
acepta un `GITHUB_TOKEN` exportado explícitamente para otros entornos. Respalda
los archivos cifrados de servicio junto con los datos que dependen de Transit.
Respalda el material de recuperación y el token del bridge por separado, en
almacenamiento de acceso restringido.
