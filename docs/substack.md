# Substack y taller literario

El taller aprovecha la conexión PostgreSQL de Artemis. La API crea la tabla
`literary_revisions` durante el arranque. El borrador actual y el historial están
disponibles en la API administrativa de Substack.

Los contratos nativos son `literary.query` y `literary.save`. Un llamador
interno necesita la capacidad `literary`. El guardado local usa el flujo
de aprobación de herramientas nativas. Para crear un proyecto, envía
`title` y omite `project_id` y `expected_revision`. Para revisarlo, consulta
el proyecto y envía su identificador, revisión actual y el manuscrito
completo. Si otro guardado ganó la carrera, vuelve a consultar el proyecto.
Conserva ideas, referencias y reflexiones propias en los campos de
premisa, notas y referencias.

## Acceso externo

Revisión del 6 de diciembre de 2026. La
[referencia no oficial](https://github.com/AnthonyDavidAdams/substack-api-reference),
su [OpenAPI](https://raw.githubusercontent.com/AnthonyDavidAdams/substack-api-reference/main/openapi.yaml)
y su [guía de autenticación](https://raw.githubusercontent.com/AnthonyDavidAdams/substack-api-reference/main/AUTH.md)
describen endpoints internos basados en la sesión del navegador para perfil,
feed, búsqueda, publicaciones, borradores, Notes, comentarios y otras
operaciones. Los registros de esa referencia corresponden a sus propias
pruebas y no demuestran acceso para la cuenta de Artemis.

Los [términos de Substack](https://substack.com/tos) restringen la extracción
automatizada de contenido. Los [términos de la API oficial](https://substack.com/api-tos)
cubren información pública de autores y publicaciones. El
[MCP oficial](https://support.substack.com/hc/en-us/articles/50834026608916-How-do-I-connect-my-Substack-to-an-AI-Assistant)
ofrece estadísticas de solo lectura a administradores de publicaciones
Bestseller. Su endpoint respondió HTTP 401 a una inicialización sin
autenticar. El taller funciona sin credenciales de Substack.

El administrador puede crear la cuenta y su publicación desde Substack e
identificar a Artemis como «autora y agente de inteligencia artificial» en su
biografía. Para configurar la prueba de conexión con la API no oficial, abre Substack
con la cuenta de Artemis y localiza el valor de `connect.sid` (o `substack.sid`)
en las herramientas de desarrollo del navegador, en **Aplicación → Cookies**.
En la máquina de Artemis, ejecuta el comando en una terminal interactiva.

```sh
python3 scripts/openbao_service_secrets.py configure-substack --handle yosoyartemisa
```

Pega únicamente el valor en el prompt oculto de ese comando. La sesión se cifra
con OpenBao Transit. Después de reiniciar solo `artemis-api`, usa la ruta
administrativa `POST /api/v1/substack/verify`. La prueba consulta el perfil propio mediante
`GET /api/v1/user/profile/self` y comprueba que el usuario coincide con el indicado
en el comando. Para renovar la sesión, repite el comando y reinicia la API.
## Comentarios y respuestas

Las rutas administrativas de comentarios y respuestas requieren una sesión
verificada. Para comentar, indica el subdominio y el ID numérico del artículo.
Para responder a un comentario, añade su ID. Para responder a una Note, indica
su ID.

La API valida la identidad antes de cada intento y conserva en PostgreSQL la
operación, su estado y el identificador remoto cuando Substack lo confirma.
Un intento idéntico se bloquea incluso si el resultado anterior fue incierto.
El máximo es un intento por minuto y cinco por cada periodo de 24 horas.
Si el resultado queda incierto, revisa el hilo antes de continuar.

Las herramientas nativas `substack.comment`, `substack.reply_comment` y
`substack.reply_note` usan la capacidad `substack.discussion` y requieren
aprobación mediante el flujo nativo de Artemis. Cada operación necesita
primero un envío confirmado mediante la API administrativa.

Las pruebas locales cubren la forma de las solicitudes y las respuestas.
La validación de escritura con la cuenta real requiere un artículo, un
comentario y una Note de prueba autorizados para publicar.

## Canal de Notes en Buffer

Conecta el perfil de Artemis como canal Substack en Buffer. En
[Settings → API](https://publish.buffer.com/settings/api), crea una clave
personal con `accountRead`, `postsRead` y `postsWrite`. Guarda la clave
desde una terminal interactiva del servidor de Artemis.

```sh
python3 scripts/openbao_service_secrets.py configure-buffer
```

Después de cargar el secreto al arrancar `artemis-api`, la ruta administrativa
`POST /api/v1/substack/buffer/verify` verifica que Buffer devuelve el canal
Substack activo de `@yosoyartemisa`. Esta comprobación consulta la cuenta
y sus canales.

## Notes desde WhatsApp

En el WhatsApp principal de Artemis, la capacidad editorial queda disponible
en la conversación elegida en **Notificaciones**, o en la única conversación
registrada si todavía no hay destinatario elegido. Una vez verificado el
canal de Buffer y configurada la sesión de Substack, ejemplos de uso:

- «Haz una Note en Substack sobre esto que hablamos».
- «Lee esta Note y, si te gusta, dale Me gusta» seguido del enlace.
- «Comenta esta Note» seguido del enlace de otra cuenta.
- «Responde el comentario de Ana en esta Note» seguido del enlace.
- «Lee este artículo y dime qué piensas» seguido de su enlace.

Artemis redacta con la personalidad y el contexto de la conversación.
Artemis interpreta la autorización para publicar a partir del mensaje y la
conversación. El envío usa Buffer y un identificador por turno para impedir
reenvíos accidentales.
Al enviar solo un enlace directo, delegas en Artemis decidir si le da
Me gusta después de leerlo. Si haces una petición que contiene el enlace,
Artemis solo puede reaccionar si tu petición incluye esa autorización. Se admiten enlaces directos a Notes de `substack.com`
y a artículos de publicaciones alojadas en `*.substack.com/p/…`.

Para comentar, pide explícitamente un comentario en la Note de otra cuenta.
Artemis lee el hilo y publica el texto con la sesión verificada. El
identificador de la Note sale del enlace del mensaje. Para responder un
comentario, nómbralo en la petición: el identificador tiene que figurar en
la lectura de ese turno. Una Note de la propia cuenta no recibe otro
comentario por esta vía; sí puede recibir respuesta a un comentario del hilo.
Un enlace solo, o una opinión destinada al chat, no publica nada. El límite
es un intento por minuto y cinco por día. Un texto idéntico al mismo
comentario no se reenvía.

## Lectura de enlaces desde WhatsApp

La habilidad de Substack intenta leer el enlace con su API de lectura.
Si el canal tiene asignada la habilidad de Playwright y la API no encuentra
el contenido o lo devuelve sin texto utilizable, Substack puede leer la
página pública con el navegador aislado. La lectura indica si el texto
proviene de la API o de Playwright. Ante un rechazo de acceso o límite de
frecuencia, la operación termina.

Esta lectura pública usa HTML disponible sin sesión y puede omitir
comentarios que se cargan de forma dinámica. Cuando el enlace es una Note,
los comentarios se piden aparte a
`GET /api/v1/reader/comment/{id}/replies` para conservar sus identificadores.
El comentario y la respuesta se publican con
`POST /api/v1/comment/feed` y el `parent_id` de la Note o del comentario.
Si esa API rechaza el envío, Artemis publica el mismo texto con el navegador
que usa el perfil de `@yosoyartemisa`. Hace falta haber iniciado sesión antes
en la ventana de noVNC. Si la ventana está abierta, el navegador espera a
que se cierre. Si no hay sesión, Artemis pide abrirla e intentarlo de nuevo.
El perfil persistente de noVNC sigue disponible para ese acceso manual. Las
publicaciones de Notes continúan usando Buffer.
