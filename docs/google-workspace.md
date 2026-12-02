# Google Workspace en Artemis

En Google Cloud, habilita Calendar API, Drive API y Docs API en el mismo proyecto
que contiene el cliente OAuth web. Registra exactamente `http://localhost:8765`
en **Google Auth Platform → Clients → Authorized redirect URIs**. Si la
audiencia es externa y el proyecto está en Testing, agrega la cuenta que vaya
a conceder el acceso a la lista de usuarios de prueba.

En **Data Access**, añade `https://www.googleapis.com/auth/calendar.events`
y `https://www.googleapis.com/auth/calendar.calendarlist.readonly` para consultar
y modificar eventos y listar calendarios. Agrega `https://www.googleapis.com/auth/drive`
para que Artemis pueda encontrar y editar archivos
existentes por nombre o ID, con los permisos que ya tiene tu cuenta. Google
clasifica el permiso de Drive como restringido. Una aplicación externa en
Testing suele requerir volver a vincular la cuenta tras siete días.

## Importar y vincular

Desde la raíz de Artemis, con OpenBao abierto, importa la credencial de cliente
por entrada estándar. Solo hace falta al instalar o rotar el cliente OAuth.

```bash
docker compose exec -T artemis-api python -m app.infrastructure.google_workspace import-client < cs.json
```

El cliente y las autorizaciones de usuario usan OpenBao Transit. El volumen
persistente de Artemis guarda los textos cifrados con permisos de archivo 0600.
Cada autorización queda vinculada al UUID de una conversación de WhatsApp.

1. En **Agentes**, asigna **Calendar, Drive y Docs · Google Workspace** al bot.
2. Desde tu chat privado con ese bot, escribe **google vincular** y copia el UUID.
3. En una terminal del servidor, ejecuta este comando sustituyendo `UUID_DEL_CHAT`.

   ```bash
   docker compose exec artemis-api python -m app.infrastructure.google_workspace link UUID_DEL_CHAT
   ```

4. Abre el enlace del comando en tu navegador y acepta los permisos. Google
   volverá a localhost en tu navegador. Es normal que aparezca un error de
   conexión. Copia la URL de la barra de direcciones y pégala directamente en
   la terminal que está esperando. El comando valida el estado y canjea el
   código de un solo uso con PKCE. Este flujo funciona con Artemis detrás de
   Cloudflare sin publicar una ruta de retorno.

Puedes probar la lectura desde el chat con `google {"action":"events"}` o
`google {"action":"files"}`. También puedes pedir las acciones con lenguaje
natural cuando el bot use el asistente conversacional. Para un cambio, revisa
los datos preparados y escribe **confirmo** o **cancelar**. Drive admite
buscar y renombrar archivos y leer, crear y actualizar archivos de texto
plano. Docs admite leer, crear, añadir texto y reemplazar texto.

Para desconectar el chat, usa el mismo comando con `unlink UUID_DEL_CHAT`.
Para revocar el acceso de la cuenta en Google, retira Artemis en
[Conexiones de tu cuenta de Google](https://myaccount.google.com/connections).
