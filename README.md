# Artemis

Artemis es una plataforma autohospedada para operar agentes e integraciones desde
WhatsApp, Telegram y una consola web. Centraliza la asignación de habilidades,
las confirmaciones de cambios, el seguimiento de tareas y la configuración de
servicios. Está orientada a instalaciones privadas administradas por su operador.
El despliegue multiempresa requiere controles operativos adicionales y tiene
criterios de lanzamiento propios. [Alcance y preparación SaaS](docs/auditoria-saas.md)

## Capacidades

| Área | Funciones |
| --- | --- |
| Canales y agentes | Conversación por WhatsApp y Telegram, perfiles de agente, habilidades asignables y comandos directos. [Canales y conversación](docs/conversation.md) |
| Productividad | Consultar calendarios y archivos, crear o modificar eventos y trabajar con Google Docs. [Google Workspace](docs/google-workspace.md) |
| Servicios personales | Consultar y gestionar contenido con [Seerr](docs/seerr.md), [Karakeep](docs/karakeep.md) y [Usenet](docs/usenet.md). Explorar catálogos con TMDB, actividad sísmica con USGS y TerraQuake, y repositorios con GitHub. |
| Automatización | [Recordatorios](docs/reminders.md), [notificaciones](docs/notifications.md) y [webhooks](docs/webhooks.md) autenticados. [Curiosidad](docs/curiosity.md) incorpora operaciones de lectura a partir de contratos OpenAPI compatibles. |
| Memoria y contexto | Registrar y consultar recuerdos, inspeccionar colecciones y configurar qué información se envía al proveedor conversacional. [Cerebro](docs/brain-ui.md) · [Context Builder](docs/context-builder.md) |
| Operación y desarrollo | Revisar tareas y resultados en [Olympus](docs/olympus.md). Delegar trabajos de desarrollo a trabajadores de [Codex](docs/codex.md) y [Antigravity](docs/antigravity.md) instalados en el host. |

Las habilidades requieren configuración y asignación explícita al agente. Las
operaciones que requieren aprobación permanecen pendientes hasta que el usuario
confirma el cambio. La cuenta, el canal y la conversación determinan el ámbito
de ejecución.

## Arquitectura

Artemis se organiza como una aplicación modular. FastAPI coordina los canales,
la planificación, las aprobaciones y las integraciones. Nginx sirve la interfaz
React y reenvía las solicitudes de API. El bridge en Rust gestiona el acceso a
los proveedores conversacionales cuando está habilitado.

```mermaid
flowchart LR
    UI["Consola web"] --> Web["Nginx"]
    Web --> API["API Artemis"]
    Bots["WhatsApp y Telegram"] <--> API
    API <--> Bridge["Bridge conversacional"]
    API --> Minions["Despachador de minions"]
    Minions --> Integrations["Habilidades e integraciones"]
    API --> PG[("PostgreSQL")]
    API --> Bao[("OpenBao Transit")]
    API --> Memory[("Memoria persistente")]
    API <--> Workers["Trabajadores Codex y Antigravity"]
```

### Flujo de trabajo

1. Artemis identifica el chat y las habilidades asignadas. Un comando directo
   puede resolverse sin invocar un modelo.
2. Para una petición en lenguaje natural, el proveedor conversacional puede
   proponer una capacidad del catálogo. El servidor vuelve a verificar la
   asignación, los argumentos y los requisitos de aprobación.
3. El orquestador envía la habilidad al despachador de minions. En WhatsApp y
   Telegram, PostgreSQL conserva la cola y el buzón de entrega. El chat puede
   seguir recibiendo mensajes mientras se ejecuta la tarea.
4. Artemis entrega el resultado al chat de origen. Si una ejecución se
   interrumpe tras comenzar, la recuperación informa que el resultado es
   incierto y evita repetir la operación automáticamente.

El despachador local admite cuatro ejecuciones concurrentes. Las operaciones
del mismo agente y conversación se serializan para proteger el estado y las
confirmaciones. La telemetría reciente de minions reside en memoria. Los
trabajadores de desarrollo se ejecutan en el host con permisos más amplios y
requieren su propia instalación y autenticación. [Minions y contratos](docs/native-tools-minions.md) · [Bridge conversacional](docs/rust-bridge.md)

### Contexto y consumo

El Context Builder permite configurar presupuestos de contexto por proveedor,
seleccionar historial y recuerdos pertinentes y estimar el tamaño de la
solicitud. El simulador prepara el contexto sin enviar mensajes al chat ni
ejecutar habilidades. Las métricas de consumo real dependen de los datos
reportados por el proveedor. El presupuesto de contexto se aplica a cada
solicitud. Artemis aún carece de un límite monetario global de consumo.
[Configuración y evaluación](docs/context-builder.md)

## Despliegue

El Compose principal ejecuta `artemis-api`, `artemis-web`, `artemis-bridge`,
`postgres` y `openbao`. La web se enlaza a `127.0.0.1` por defecto. La API,
PostgreSQL y OpenBao se comunican por redes de Compose. Para acceso remoto,
expón únicamente la web mediante un proxy TLS autenticado o una VPN privada.
La red externa `seerr_default` debe existir antes del arranque.

Para una base **nueva**, prepara el archivo de contraseña sin sobrescribir un
archivo existente. En una instalación con datos, usa la contraseña vigente.

```bash
cp --no-clobber .env.example .env
sudo install -d -m 0700 /var/lib/artemis-postgres
sudo sh -ec '
  umask 077
  set -C
  openssl rand -base64 36 > /var/lib/artemis-postgres/password
  chown 10001 /var/lib/artemis-postgres/password
  chmod 0400 /var/lib/artemis-postgres/password
'
docker network inspect seerr_default >/dev/null 2>&1 || docker network create seerr_default
```

Configura el origen de autenticación y el acceso de operador para el dominio
de la instalación. Si vas a usar Transit, inicializa OpenBao y verifica su
AppRole según la guía antes de activar el cifrado. Después levanta el entorno
con `make up` y abre [la consola local](http://127.0.0.1:8080), o el puerto
definido en `WEB_PORT`. Configura e instala por separado los canales y
trabajadores que vayas a usar. [Despliegue](docs/deployment.md) · [OpenBao](docs/openbao.md) · [WhatsApp](docs/whatsapp.md) · [Telegram](docs/telegram.md)

### Almacenamiento, secretos y recuperación

| Componente | Datos y operación |
| --- | --- |
| PostgreSQL | Cuentas, configuración, aprobaciones, colas y resultados pendientes de entregar. Compose monta la contraseña de conexión como archivo protegido. |
| OpenBao Transit | Cifrado de credenciales de integraciones y servicio. Las conexiones gestionadas se guardan cifradas en PostgreSQL. Las credenciales OAuth de Google y algunos secretos de servicio se guardan en archivos cifrados. |
| Memoria y archivos | `memory-data` conserva Chroma y otros datos de aplicación. Los adjuntos tienen su propia política de retención. [Ingesta de imágenes](docs/image-ingestion.md) |
| Trabajadores del host | Los trabajos de desarrollo y sus resultados usan colas compartidas con Artemis. Cada trabajador administra su sesión y credenciales. |

Mantén `.env` para variables de despliegue. Respalda PostgreSQL, el almacenamiento
de OpenBao y los volúmenes de aplicación. Conserva el material de recuperación
y las credenciales de arranque con acceso restringido. Verifica una restauración
en un entorno aislado. La instalación de referencia usa un solo host. La
replicación de la API requiere revisar primero los pollers y el estado local.
[Seguridad](docs/security.md) · [Despliegue y recuperación](docs/deployment.md)

## Desarrollo y verificación

El backend usa Python 3.12 y FastAPI. La interfaz usa React, TypeScript y Vite.
El bridge se implementa en Rust. Los contratos de dominio se mantienen
separados de los adaptadores de infraestructura.

| Comando | Propósito |
| --- | --- |
| `make setup` | Instalar dependencias de desarrollo. |
| `make dev` | Mostrar los comandos para iniciar la API y la interfaz en desarrollo. |
| `make test` | Ejecutar las pruebas del backend y del frontend. |
| `make lint` y `make typecheck` | Verificar estilo y tipos. |
| `make security` y `make eval` | Ejecutar análisis estático de seguridad y evaluaciones del backend. |
| `make build` y `make up` | Construir imágenes e iniciar los servicios de Compose. |

La API expone `/api/v1/health`, `/api/v1/ready` y el esquema
`/api/v1/openapi.json`. Las pruebas de integración con proveedores y bases de
datos requieren configurar los servicios correspondientes. Consulta
[arquitectura y contratos](docs/architecture.md), las [decisiones de arquitectura](docs/adr)
y la [hoja de ruta](docs/roadmap.md) para separar el alcance actual de los hitos
de evolución.
