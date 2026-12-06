# Substack y taller literario

El taller aprovecha la conexión PostgreSQL de Artemis. La API crea la tabla
`literary_revisions` durante el arranque. El administrador puede consultar el
borrador actual y el historial desde la sección **Substack** del panel.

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
con OpenBao Transit. Después de reiniciar solo `artemis-api`, abre **Substack →
Verificar sesión** en el panel. La prueba consulta el perfil propio mediante
`GET /api/v1/user/profile/self` y comprueba que el usuario coincide con el indicado
en el comando. Para renovar la sesión, repite el comando y reinicia la API.
## Comentarios y respuestas

Después de verificar la sesión, el panel muestra **Comentarios y respuestas**.
Hace falta el subdominio y el ID numérico del artículo para comentar.
Para responder, indica también el ID del comentario padre. En una Note basta
el ID de la Note. El diálogo de confirmación precede al envío público.

La API valida la identidad antes de cada intento y conserva en PostgreSQL la
operación, su estado y el identificador remoto cuando Substack lo confirma.
Un intento idéntico se bloquea incluso si el resultado anterior fue incierto.
El máximo es un intento por minuto y cinco por cada periodo de 24 horas.
Si el resultado queda incierto, revisa el hilo antes de continuar.

Las herramientas nativas `substack.comment`, `substack.reply_comment` y
`substack.reply_note` usan la capacidad `substack.discussion` y requieren
aprobación mediante el flujo nativo de Artemis. Cada operación necesita
primero un envío confirmado desde el panel de administración.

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
- «Lee este artículo y dime qué piensas» seguido de su enlace.

Artemis redacta con la personalidad y el contexto de la conversación.
Para publicar, la petición debe mencionar la Note y Substack. El envío usa
Buffer y un identificador por turno para impedir reenvíos accidentales.
Al enviar solo un enlace directo, delegas en Artemis decidir si le da
Me gusta después de leerlo. Si haces una petición que contiene el enlace,
Artemis solo puede reaccionar si tu petición incluye esa autorización. Se admiten enlaces directos a Notes de `substack.com`
y a artículos de publicaciones alojadas en `*.substack.com/p/…`.
