# Artemis

![Artemis combina dos habilidades en una tarea; ilustración en pixel art de estilo NES](docs/images/snes.jpg)

Artemis es una plataforma autohospedada para operar un agente personal desde
WhatsApp, Telegram y una consola web. Un proceso FastAPI conserva la autoridad:
identidad del chat, habilidades asignadas, aprobaciones y entrega. Un bridge en
Rust pide una decisión a un CLI conversacional ya contratado (Codex o AGY) y la
API vuelve a validar esa decisión antes de ejecutar nada. PostgreSQL es la fuente
de verdad del estado durable. Está orientada a una instalación privada de un
solo host. El despliegue multiempresa tiene criterios propios.
[Alcance y preparación SaaS](docs/auditoria-saas.md)

La ilustración muestra el caso que el runtime sí resuelve: una petición sale del
agente, recorre dos habilidades asignadas y vuelve al mismo chat con un resultado
único. La segunda habilidad puede usar el resultado de la primera en el mismo
turno, o quedar registrada para ejecutarse cuando venza un plazo.

La ilustración resume cómo una petición puede recorrer dos habilidades y reunir
sus resultados. Cada habilidad debe estar disponible para ese agente; según la
tarea, Artemis las ejecuta en secuencia o programa la segunda para más tarde.

## Consola de operaciones

Ejecuta `./artemis` desde la raíz en Linux con Python 3.10 o posterior y Docker Compose v2 o posterior. El panel se actualiza cada cinco segundos. Usa ↑ y ↓ para elegir, Enter para ejecutar, 1–6 como atajos y Q para salir. El menú pide confirmación antes de interrumpir servicios. Los comandos directos se ejecutan sin confirmación.

| Comando | Efecto |
| --- | --- |
| `./artemis status` | Muestra el estado de los servicios del proyecto activo. |
| `./artemis start` | Inicia los servicios sin recrear contenedores existentes y comprueba la disponibilidad. |
| `./artemis restart` | Prepara las dependencias y recrea la API y la web con las imágenes locales. |
| `./artemis deploy` | Construye las imágenes de API y web antes de recrearlas. |
| `./artemis doctor` | Valida Compose, los servicios, la apertura de OpenBao y las respuestas HTTP. Devuelve un código distinto de cero si falla. |
| `./artemis stop` | Detiene los servicios del proyecto, incluidos PostgreSQL y OpenBao. Conserva los contenedores y volúmenes. |

La consola respeta `COMPOSE_FILE` y los perfiles activos. Para que `start` abra OpenBao tras una parada, configura la [apertura automática](docs/openbao.md#apertura-automática-al-levantar-compose). Con apertura manual, inicia OpenBao con `docker compose up -d --no-deps openbao`, ejecuta `python3 scripts/openbao_setup.py unseal` y después `./artemis start`.

## Capacidades

| Área | Funciones |
| --- | --- |
| Canales y agentes | Conversación natural por WhatsApp y Telegram, PERSONA por agente, habilidades asignables y comandos directos. [Canales y conversación](docs/conversation.md) |
| Productividad | Consultar calendarios y archivos, crear o modificar eventos y trabajar con Google Docs. [Google Workspace](docs/google-workspace.md) |
| Servicios personales | Consultar y gestionar contenido con [Seerr](docs/seerr.md), [Karakeep](docs/karakeep.md) y [Usenet](docs/usenet.md). Explorar catálogos con TMDB, actividad sísmica con USGS y TerraQuake, y repositorios, ramas, issues y PR con GitHub. |
| Automatización | [Recordatorios](docs/reminders.md) por fecha, condición o fin de trabajo; [notificaciones](docs/notifications.md) y [webhooks](docs/webhooks.md) autenticados. [Curiosidad](docs/curiosity.md) incorpora consultas HTTP de lectura a partir de contratos OpenAPI compatibles. |
| Memoria y contexto | Registrar y consultar recuerdos, inspeccionar colecciones y configurar qué información se envía al proveedor conversacional. [Cerebro](docs/brain-ui.md) · [Context Builder](docs/context-builder.md) |
| Resultados visuales | En WhatsApp, enviar gráficos creados a partir de datos e imágenes como respuesta; recibir imágenes como contexto temporal. [Ingesta de imágenes](docs/image-ingestion.md) |
| Escritura y desarrollo | Taller literario local y funciones de [Substack](docs/substack.md) al configurar sus conexiones. Delegar trabajos de desarrollo a trabajadores de [Codex](docs/codex.md) y [Antigravity](docs/antigravity.md) instalados en el host. Esos trabajadores son distintos del CLI que solo decide el turno. |
| Operación | Revisar tareas, resultados y cuentas en [Olympus](docs/olympus.md); configurar agentes, conexiones y aprobaciones desde la consola. |

Cada habilidad exige configuración y asignación explícita al agente. Una
mutación permanece pendiente hasta que el usuario confirma el cambio en ese
chat. La cuenta, el canal y la conversación fijan el ámbito: el modelo no puede
ampliarlo.

## Ciclo de un turno

WhatsApp y Telegram normalizan el mensaje, deduplican y resuelven el destinatario.
A partir de ahí hay dos caminos.

Un comando directo (`ayuda`, `estado`, `utiliza HABILIDAD`, `salir`) lo resuelve
la API. Ese camino no invoca un modelo.

Una petición en lenguaje natural entra en la cola `bridge_turns` de PostgreSQL.
La API reclama el turno con un plazo y serializa los pendientes del mismo bot
y la misma conversación, así el turno siguiente ve el resultado del anterior.
Prepara el paquete (PERSONA, habilidades vigentes, historial y observaciones) y
se lo pide al bridge. Allí Context Builder construye el prompt efectivo y el
adaptador del proveedor preferido arranca el CLI. La respuesta tiene que ser un
objeto JSON con tres textos: `reply`, `capability` y `command`. El bridge aplica
un plazo de 50 segundos por proveedor y un tope de 64 KiB de salida. Si el
proveedor falla, responde mal o vence el plazo, se prueba el siguiente de la
lista del bot. Codex es el inicial. Una lista vacía deja el bot en comandos
directos.

```mermaid
sequenceDiagram
    actor Usuario
    participant Canal as WhatsApp o Telegram
    participant API as API FastAPI
    participant PG as PostgreSQL
    participant Bridge as Bridge Rust
    participant CLI as Codex o AGY
    participant Minion as Minion

    Usuario->>Canal: Mensaje
    Canal->>API: Mensaje normalizado
    alt Comando directo
        API->>Canal: Resultado sin modelo
    else Lenguaje natural
        API->>PG: Encolar bridge_turns y reclamar el turno
        loop Hasta cuatro acciones o respuesta final
            API->>Bridge: Paquete del turno
            Bridge->>Bridge: Context Builder construye el prompt
            Bridge->>CLI: prompt
            CLI-->>Bridge: reply, capability, command
            Bridge-->>API: Decisión
            alt Pide una habilidad
                API->>API: Revalida asignación, argumentos y aprobación
                API->>Minion: Ejecutar la habilidad
                Minion-->>API: Observación para el paso siguiente
            else Respuesta final
                API->>PG: Guardar respuesta y envíos en la misma transacción
            end
        end
        API->>Canal: Fragmentos del buzón
    end
    Canal-->>Usuario: Entrega en el chat de origen
```

La API es la que ejecuta. Antes de lanzar la habilidad comprueba que siga
asignada a ese agente, que los argumentos cumplan el contrato y que, si la
operación muta estado, exista una aprobación vigente ligada a ese chat, esa
herramienta y esos argumentos. El texto del modelo y los datos devueltos por
una habilidad se tratan como datos: no conceden permisos ni sustituyen una
confirmación. Una confirmación solo cuenta cuando el usuario la escribió en
ese mensaje y ya había una aprobación pendiente.

Un turno admite hasta cuatro acciones de habilidad. Cada resultado vuelve al
modelo como observación y puede alimentar la acción siguiente. `charts.render`
en WhatsApp es el caso típico: la primera habilidad trae números y la segunda
pide la imagen. Al agotar las cuatro acciones, el turno cierra con lo obtenido.

El despachador local de minions admite cuatro ejecuciones a la vez. Las
operaciones del mismo agente y la misma conversación van en serie, para no
pisar aprobaciones ni estado de selección. La telemetría reciente de minions
vive en memoria del proceso. La cola del chat y el buzón de entrega viven en
PostgreSQL, así que el chat puede seguir recibiendo mensajes mientras una
habilidad corre.

Si el proceso cae antes de que la habilidad empiece, el trabajo vuelve a la
cola. Si ya empezó y el resultado no llegó a guardarse, la recuperación marca
el resultado como incierto y no repite la operación sola. La respuesta final y
los envíos pendientes se guardan juntos. Cada fragmento se confirma por
separado. Si el canal acepta el envío y se pierde la confirmación antes de
escribirla, ese fragmento puede aparecer dos veces. Cambiar de proveedor no
vuelve a llamar al canal: reutiliza el resultado de habilidad que ya estaba
guardado.

Los trabajadores de desarrollo de Codex y Antigravity quedan fuera de este
ciclo. Tienen su propia cola, sus credenciales y un permiso de escritura sobre
el repositorio. El CLI del turno conversacional solo propone; no ejecuta
herramientas locales ni recibe tokens de los servicios.

[Minions y contratos](docs/native-tools-minions.md) · [Bridge conversacional](docs/rust-bridge.md)

## Dos habilidades en una petición

### USGS y gráficos, en el mismo turno

> «Muéstrame un gráfico de los sismos recientes por día».

En WhatsApp la primera decisión pide `usgs.earthquakes`. La API ejecuta la
consulta, guarda la observación y devuelve el turno al modelo con las acciones
restantes. La segunda decisión pide `charts.render` con etiquetas y valores
numéricos tomados de esa observación. La imagen sale por el mismo chat. El
gráfico no consulta USGS por su cuenta: solo dibuja el resultado que ya está
en el turno. Una consulta de lectura aprendida por
[Curiosidad](docs/curiosity.md) puede ocupar el lugar de USGS.

```mermaid
flowchart TD
    A["Mensaje en WhatsApp"] --> B["Bridge pide decisión a Codex o AGY"]
    B --> C{"usgs.earthquakes<br/>sigue asignada"}
    C -- Sí --> D["Minion consulta USGS<br/>y guarda la observación"]
    C -- No --> X["El turno explica<br/>que falta la habilidad"]
    D --> E["El modelo recibe los datos<br/>y las acciones restantes"]
    E --> F["charts.render valida<br/>título, etiquetas y números"]
    F --> G["El buzón entrega la imagen<br/>al chat de origen"]
```

### Recordatorios y TMDB, en dos momentos

> «En dos horas busca Matrix en TMDB y dime qué encuentras».

`reminders.schedule` solo registra la tarea: fecha, comando y chat de origen.
TMDB no se consulta al crear el recordatorio. Cuando vence el plazo, Artemis
vuelve a comprobar que `tmdb.catalog` siga asignada a ese chat, ejecuta el
comando guardado y entrega el resultado al mismo chat. Una acción que pida
confirmación conserva su aprobación propia. El mismo mecanismo encadena una
condición de Usenet con una búsqueda, o el fin de un trabajo de Codex o
Antigravity con una notificación. [Más ejemplos](docs/reminders.md).

```mermaid
sequenceDiagram
    actor Usuario
    participant Chat as WhatsApp o Telegram
    participant API as API
    participant R as Recordatorios
    participant T as TMDB

    Usuario->>Chat: En dos horas busca Matrix en TMDB
    Chat->>API: Turno conversacional
    API->>R: Registrar fecha, comando y chat
    R-->>API: Tarea programada
    API-->>Usuario: Confirmación del registro
    Note over R,T: Al vencer el plazo se revalidan las asignaciones vigentes
    R->>API: Disparar la acción guardada
    API->>T: tmdb.catalog con el comando registrado
    T-->>API: Títulos encontrados
    API->>Chat: Entregar al chat de origen
    Chat-->>Usuario: Resultado de la búsqueda
```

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

El despliegue de referencia es un monolito modular en un solo host. FastAPI
coordina canales, planificación, aprobaciones e integraciones. Nginx sirve la
interfaz React y reenvía `/api`. El bridge en Rust no ve PostgreSQL ni el
árbol del proyecto: recibe el turno ya autorizado, habla con el CLI y devuelve
la decisión. OpenBao Transit cifra secretos. Chroma guarda la memoria vectorial
detrás de un puerto de la API.

```mermaid
flowchart TB
    subgraph entrada [Entrada]
        WA[WhatsApp]
        TG[Telegram]
        UI[Consola React]
    end
    WEB[Nginx]
    subgraph api [API FastAPI]
        AUTH[Permisos, aprobaciones y revalidación]
        Q[Colas de turnos, habilidades y entregas]
        PREP[Context Builder: prepara el paquete]
    end
    subgraph decision [Decisión conversacional]
        BR[Bridge Rust]
        CLI[Adaptadores Codex, AGY o propios]
    end
    subgraph run [Ejecución]
        MIN[Minions: cuatro en paralelo, serie por conversación]
        SK[Google, Seerr, TMDB, USGS, recordatorios y el resto]
    end
    subgraph state [Estado durable]
        PG[(PostgreSQL)]
        BAO[(OpenBao Transit)]
        MEM[(Chroma)]
    end
    DEV[Trabajadores de desarrollo en el host]

    UI --> WEB --> AUTH
    WA --> AUTH
    TG --> AUTH
    AUTH --> Q
    Q --> PG
    PREP --> BR
    BR --> CLI
    AUTH --> MIN --> SK
    AUTH --> BAO
    AUTH --> MEM
    AUTH --> DEV
```

Nginx publica la consola. La API conserva permisos y aprobaciones. El bridge
solo decide. Los minions ejecutan habilidades ya validadas. PostgreSQL guarda
cuentas, configuración, aprobaciones, colas y entregas pendientes. Los
trabajadores del host cumplen otro contrato y se instalan aparte.

[Arquitectura y contratos](docs/architecture.md) · [Decisiones](docs/adr)

## Contexto que ve el modelo

Context Builder está activo por defecto, en modo equilibrado. Un ajuste
guardado en un ámbito (global, bot o proveedor) puede desactivarlo o cambiar
el modo. PostgreSQL aplica los valores en ese orden y el siguiente turno ya
lee la revisión nueva.

Con las herramientas dinámicas activas, cada habilidad asignada viaja como una
línea `id: descripción`. El contrato completo entra solo cuando el mensaje
coincide con esa habilidad, cuando hay una aprobación vinculada o cuando es una
dependencia autorizada de la que sí coincidió. La lista de capacidades
permitidas sigue siendo el conjunto asignado: una llamada correcta no se
rechaza por haber quedado fuera del detalle. El modo conservador envía todos
los contratos completos.

El mensaje del usuario no se recorta. Identidad y operaciones pendientes son
obligatorias. Historial, resumen, recuerdos y PERSONA extendida entran por
presupuesto, con el prefijo estable delante para poder reutilizar el armado.
Si el contenido obligatorio no cabe, el turno vuelve al prompt heredado y el
modelo sigue recibiendo el catálogo asignado. El simulador usa la misma función
Rust y no envía mensajes ni ejecuta habilidades.

El presupuesto por defecto reserva espacio de respuesta, de herramientas y un
margen antes de elegir el resto. Es un tope de entrada por solicitud. Artemis
no aplica un límite monetario global: el coste solo se estima cuando el
adaptador reporta tokens y hay un precio configurado. Codex informa el uso al
cerrar el turno; AGY puede adjuntar un objeto `usage` opcional.

[Configuración, presupuestos y simulación](docs/context-builder.md)

## Despliegue

Compose levanta `artemis-api`, `artemis-web`, `artemis-bridge`, `postgres` y
`openbao`. La web escucha en `127.0.0.1` por defecto. API, PostgreSQL y OpenBao
se hablan por redes de Compose. Para acceso remoto, publica solo la web detrás
de un proxy TLS autenticado o de una VPN. La red externa `seerr_default` tiene
que existir antes del arranque.

En una base nueva, crea el archivo de contraseña sin pisar uno existente. En
una instalación con datos, conserva la contraseña vigente.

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
AppRole antes de activar el cifrado. Después levanta el entorno con `make up`
y abre [la consola local](http://127.0.0.1:8080), o el puerto definido en
`WEB_PORT`. Canales, CLIs conversacionales y trabajadores de desarrollo se
instalan aparte: el bridge espera binarios legibles por el UID 10001 y
credenciales en su directorio de estado.

[Despliegue](docs/deployment.md) · [OpenBao](docs/openbao.md) · [WhatsApp](docs/whatsapp.md) · [Telegram](docs/telegram.md) · [Bridge](docs/rust-bridge.md)

### Almacenamiento, secretos y recuperación

| Componente | Datos y operación |
| --- | --- |
| PostgreSQL | Cuentas, configuración, aprobaciones, colas de turnos y habilidades, y resultados pendientes de entregar. Compose monta la contraseña de conexión como archivo protegido. |
| OpenBao Transit | Cifrado de credenciales de integraciones y de servicio. Las conexiones gestionadas se guardan cifradas en PostgreSQL. Las credenciales OAuth de Google y algunos secretos de servicio viven en archivos cifrados. |
| Memoria y archivos | `memory-data` conserva Chroma y otros datos de aplicación. Los recuerdos nuevos exigen agente, canal y conversación antes de entrar en una solicitud. Los adjuntos tienen su propia retención. [Ingesta de imágenes](docs/image-ingestion.md) |
| Trabajadores del host | Los trabajos de desarrollo y sus resultados usan colas compartidas con Artemis. Cada trabajador administra su sesión y sus credenciales. |

Mantén `.env` para variables de despliegue. Respalda PostgreSQL, el
almacenamiento de OpenBao y los volúmenes de aplicación, y conserva el material
de recuperación con acceso restringido. Verifica una restauración en un
entorno aislado. Varias réplicas de la API exigirían revisar antes los pollers
y el estado local del proceso.

[Seguridad](docs/security.md) · [Despliegue y recuperación](docs/deployment.md)

## Desarrollo y verificación

El backend usa Python 3.12 y FastAPI. La interfaz usa React, TypeScript y Vite.
El bridge está en Rust. Los contratos de dominio viven aparte de los
adaptadores de infraestructura.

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
datos requieren esos servicios. La hoja de ruta separa el comportamiento actual
de los hitos siguientes. [Hoja de ruta](docs/roadmap.md)
