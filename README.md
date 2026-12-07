# Artemis

![Artemis combina dos habilidades en una tarea; ilustración en pixel art de estilo NES](docs/images/artemis-skills-nes.png)

Artemis es una plataforma autohospedada para operar agentes e integraciones desde
WhatsApp, Telegram y una consola web. Centraliza la asignación de habilidades,
las confirmaciones de cambios, el seguimiento de tareas y la configuración de
servicios. Está orientada a instalaciones privadas administradas por su operador.
El despliegue multiempresa requiere controles operativos adicionales y tiene
criterios de lanzamiento propios. [Alcance y preparación SaaS](docs/auditoria-saas.md)

La ilustración resume cómo una petición puede recorrer dos habilidades y reunir
sus resultados. Cada habilidad debe estar disponible para ese agente; según la
tarea, Artemis las ejecuta en secuencia o programa la segunda para más tarde.

## Capacidades

| Área | Funciones |
| --- | --- |
| Canales y agentes | Conversación natural por WhatsApp y Telegram, PERSONA por agente, habilidades asignables y comandos directos. [Canales y conversación](docs/conversation.md) |
| Productividad | Consultar calendarios y archivos, crear o modificar eventos y trabajar con Google Docs. [Google Workspace](docs/google-workspace.md) |
| Servicios personales | Consultar y gestionar contenido con [Seerr](docs/seerr.md), [Karakeep](docs/karakeep.md) y [Usenet](docs/usenet.md). Explorar catálogos con TMDB, actividad sísmica con USGS y TerraQuake, y repositorios, ramas, issues y PR con GitHub. |
| Automatización | [Recordatorios](docs/reminders.md) por fecha, condición o fin de trabajo; [notificaciones](docs/notifications.md) y [webhooks](docs/webhooks.md) autenticados. [Curiosidad](docs/curiosity.md) incorpora consultas HTTP de lectura a partir de contratos OpenAPI compatibles. |
| Memoria y contexto | Registrar y consultar recuerdos, inspeccionar colecciones y configurar qué información se envía al proveedor conversacional. [Cerebro](docs/brain-ui.md) · [Context Builder](docs/context-builder.md) |
| Resultados visuales | En WhatsApp, enviar gráficos creados a partir de datos e imágenes como respuesta; recibir imágenes como contexto temporal. [Ingesta de imágenes](docs/image-ingestion.md) |
| Desarrollo | Delegar trabajos de desarrollo a trabajadores de [Codex](docs/codex.md) y [Antigravity](docs/antigravity.md) instalados en el host. |
| Operación | Revisar tareas, resultados y cuentas en [Olympus](docs/olympus.md); configurar agentes, conexiones y aprobaciones desde la consola. |

Las habilidades requieren configuración y asignación explícita al agente. Las
operaciones que requieren aprobación permanecen pendientes hasta que el usuario
confirma el cambio. La cuenta, el canal y la conversación determinan el ámbito
de ejecución.

## Dos habilidades en una petición

### USGS + gráficos: datos que se convierten en una imagen

> «Muéstrame un gráfico de los sismos recientes por día».

En WhatsApp, Artemis puede consultar `usgs.earthquakes`, conservar los datos
como resultado de la primera habilidad y pasar sus valores numéricos a
`charts.render`. La imagen vuelve al mismo chat. La segunda habilidad depende
de la primera: no son dos consultas independientes.

```mermaid
flowchart LR
    A["Mensaje en WhatsApp:<br/>gráfico de sismos"] --> B{"¿USGS está asignada<br/>a este agente?"}
    B -- Sí --> C["USGS consulta sismos<br/>y devuelve datos por día"]
    B -- No --> X["Artemis explica que<br/>falta la habilidad"]
    C --> D["Artemis prepara etiquetas<br/>y valores numéricos"]
    D --> E["charts.render crea<br/>el gráfico"]
    E --> F["WhatsApp entrega la imagen<br/>al chat de origen"]
```

La verificación ocurre antes de consultar; el gráfico usa el resultado de
USGS y se entrega como imagen. Este flujo de gráficos está integrado en
WhatsApp. Una API de lectura aprendida por [Curiosidad](docs/curiosity.md)
también puede aportar los datos de un gráfico.

### Recordatorios + TMDB: una búsqueda futura

> «En dos horas busca Matrix en TMDB y dime qué encuentras».

`reminders.schedule` registra la tarea. Cuando llega la hora, Artemis invoca
`tmdb.catalog` con el comando guardado y envía el resultado al chat que creó
el recordatorio. Ambas habilidades deben estar asignadas a ese chat. La
búsqueda sucede después, no al crear el recordatorio.

```mermaid
sequenceDiagram
    actor Usuario
    participant Chat as WhatsApp o Telegram
    participant R as Recordatorios
    participant T as TMDB
    Usuario->>Chat: En dos horas busca Matrix en TMDB
    Chat->>R: Registrar fecha y acción para este chat
    R-->>Chat: Tarea programada
    Chat-->>Usuario: Confirmación del registro
    Note over R,T: Al llegar la hora, se verifican los permisos vigentes
    R->>T: Buscar Matrix
    T-->>R: Títulos y datos encontrados
    R->>Chat: Entregar resultado al chat de origen
    Chat-->>Usuario: Resultado de la búsqueda
```

El primer resultado confirma la programación; TMDB se consulta al vencer el
plazo. Una acción que requiera confirmación mantiene su flujo habitual. También
se pueden encadenar una condición de Usenet y una búsqueda en TMDB, o el fin de
un trabajo de Codex o Antigravity y una notificación. [Más ejemplos de
recordatorios](docs/reminders.md).

## Arquitectura

Artemis se organiza como una aplicación modular. FastAPI coordina los canales,
la planificación, las aprobaciones y las integraciones. Nginx sirve la interfaz
React y reenvía las solicitudes de API. El bridge en Rust gestiona el acceso a
los proveedores conversacionales cuando está habilitado.

```mermaid
flowchart TB
    UI["Consola React:<br/>operar agentes y aprobaciones"] --> Web["Nginx:<br/>sirve la web y reenvía la API"]
    Web --> API["API FastAPI:<br/>valida permisos y coordina tareas"]
    Bots["WhatsApp y Telegram:<br/>mensajes y entregas"] <--> API
    API <--> Bridge["Bridge Rust opcional:<br/>proveedores conversacionales"]
    API --> Minions["Minions:<br/>ejecutan habilidades autorizadas"]
    Minions --> Integrations["Google, TMDB, Seerr<br/>y otras integraciones"]
    API --> PG[("PostgreSQL:<br/>configuración, aprobaciones y colas")]
    API --> Bao[("OpenBao Transit:<br/>cifrado de secretos")]
    API --> Memory[("Memoria y archivos<br/>de aplicación")]
    API <--> Workers["Trabajadores del host:<br/>Codex y Antigravity"]
```

El diagrama separa la entrada, la decisión y la ejecución. Nginx sirve la
interfaz; la API conserva la autoridad sobre permisos y aprobaciones; los
minions ejecutan habilidades; PostgreSQL guarda el estado duradero. OpenBao
protege secretos de servicios. El bridge y los trabajadores del host cumplen
funciones diferentes y se habilitan según la instalación.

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
