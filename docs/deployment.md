# Production deployment

Artemis is designed to run as one private Compose stack. The web interface is bound to `127.0.0.1` by default; do not publish the API or PostgreSQL ports. For remote operator access, put only the web service behind an authenticated TLS reverse proxy or a private VPN.

## Install on a new machine

Install Docker Engine with the Compose plugin, clone this repository, then create the production environment file:

```bash
cp .env.production.example .env.production
sudo install -d -m 0700 /var/lib/artemis-postgres
sudo sh -ec 'umask 077; set -C; openssl rand -base64 36 > /var/lib/artemis-postgres/password; chown 10001 /var/lib/artemis-postgres/password; chmod 0400 /var/lib/artemis-postgres/password'
openssl rand -base64 32       # ARTEMIS_ADMIN_TOKEN
openssl rand -base64 32 | tr '+/' '-_'  # ARTEMIS_CONFIG_ENCRYPTION_KEY
```

Set the generated administrator and encryption values in `.env.production`, along with the WhatsApp agent token created inside WhatsApp. The encryption key is required to read locally encrypted Seerr and Karakeep credentials after a restart: retain it in the host secret manager or encrypted password vault. Losing or replacing it intentionally makes previously stored skill credentials unreadable; configure the skills again in that case.

Start the stack:

```bash
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml up -d --build
```

Open `http://127.0.0.1:8080`, enter `ARTEMIS_ADMIN_TOKEN`, then configure Seerr or Karakeep from **Skills**. Each key is encrypted in PostgreSQL and is never returned to the browser after saving. Bind its capability to the WhatsApp agent only after **Test connection** succeeds.

## Verify before use

```bash
curl http://127.0.0.1:8080/api/v1/health
curl http://127.0.0.1:8080/api/v1/ready
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml ps
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml logs --tail=100 artemis-api
```

Check the WhatsApp agent status in the authenticated UI. Send a normal greeting first; it must receive the configured status response. Then make one read-only Seerr search or Karakeep connection test and verify that selecting a Seerr title or saving a Karakeep link produces an approval before any write is created.

## Backup and recovery

Back up PostgreSQL and `.env.production` together. The database contains durable WhatsApp inbox/idempotency state, approval/audit records, and encrypted Seerr/Karakeep credentials; `.env.production` contains the key required to decrypt those credentials.

```bash
docker compose --env-file .env.production -f docker-compose.yml -f docker-compose.production.yml exec -T postgres pg_dump -U artemis artemis > artemis-$(date +%F).sql
```

Test restoration on an isolated host before relying on a backup. Do not copy a production database or `.env.production` into source control.

## PostgreSQL password file

Compose mounts the existing password file as `/run/secrets/postgres_password`
for the API and PostgreSQL. Set `ARTEMIS_POSTGRES_PASSWORD_PATH` to use a
different host file. Back it up separately from the database alongside the
installation's recovery material. The API only accepts direct `DATABASE_URL`
configuration when no password file is configured.

For an existing database, put its current password in the file. PostgreSQL's
`POSTGRES_PASSWORD_FILE` initializes a new cluster and does not rotate the
password on an existing volume. An already running PostgreSQL container
retains its original Docker environment until it is recreated.
