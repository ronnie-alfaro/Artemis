# Despliegue de Artemis

El Compose principal está diseñado para una instalación privada. La web se
enlaza a `127.0.0.1`. Para acceso remoto, publica la web mediante un proxy TLS
autenticado o una VPN. PostgreSQL, OpenBao y la API se conectan por las redes
privadas de Compose.

## Preparar una instalación nueva

Instala Docker con Compose y copia `.env.example` a `.env`. Configura
`ARTEMIS_AUTH_ORIGIN` con el origen HTTPS del panel, sin ruta. Configura
`ARTEMIS_OPENBAO_ENABLED=true` para usar OpenBao Transit. Mantén los valores
de autenticación fuera de `.env`.

Sigue la sección de preparación del [README](../README.md) para crear el archivo
de contraseña de PostgreSQL y la red externa requerida. En una base existente,
conserva la contraseña vigente en el archivo. Inicializa OpenBao y prepara el
usuario administrador antes de iniciar la API.

```bash
sudo python3 scripts/openbao_setup.py prepare
docker compose up -d postgres openbao
sudo python3 scripts/openbao_setup.py bootstrap
docker compose build artemis-api
docker compose run --rm --no-deps artemis-api python -m app.infrastructure.operator_auth
docker compose up -d --build --wait
```

El comando de aprovisionamiento solicita la contraseña del operador en una
terminal interactiva. Abre el origen HTTPS configurado e inicia sesión. Guarda
los tokens de los canales y las credenciales de las integraciones desde la
consola. Prueba cada conexión antes de asignar una habilidad. Para migrar
credenciales de una instalación anterior, consulta [OpenBao](openbao.md).

## Verificar el despliegue

```bash
curl -fsS http://127.0.0.1:8080/api/v1/health
curl -fsS http://127.0.0.1:8080/api/v1/ready
docker compose ps
docker compose logs --tail=100 artemis-api
```

Ajusta el puerto si cambiaste `WEB_PORT`. Desde la consola autenticada,
verifica el estado de cada bot. Envía un mensaje normal al canal configurado,
ejecuta una consulta de solo lectura y verifica que los cambios que requieran
confirmación queden pendientes hasta su aprobación.

## Respaldo y recuperación

Respalda PostgreSQL, el almacenamiento de OpenBao y el volumen de aplicación.
Conserva el material de recuperación, la contraseña de PostgreSQL y las copias
de los archivos de servicio en almacenamiento restringido. Verifica una
restauración en un entorno aislado.

```bash
umask 077
docker compose exec -T postgres sh -ec 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "artemis-$(date +%F).dump"
```

Compose monta el archivo de contraseña como `/run/secrets/postgres_password`
para la API y PostgreSQL. Usa `ARTEMIS_POSTGRES_PASSWORD_PATH` para indicar
otro archivo del host. En una ejecución independiente de Compose, la API
admite `DATABASE_URL` cuando no se configura el archivo.

`POSTGRES_PASSWORD_FILE` inicializa una base nueva. Para una base existente
usa la contraseña actual o coordina una rotación explícita del rol. Un
contenedor en marcha conserva su configuración inicial hasta que se recree.
