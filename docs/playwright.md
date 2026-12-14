# Playwright en Artemis

`artemis-browser` renderiza una página por vez, inicia Chromium al recibir
una solicitud y lo cierra al terminar. El contenedor tiene un límite de
768 MiB y se comunica con la API por un socket local. Solo queda activo el
proceso que escucha ese socket cuando no hay una consulta.

En **Agentes**, asigna **Navegador · Playwright** al bot que lo necesite.
Desde el canal del bot puedes compartir una URL HTTPS pública y solicitar
una lectura o un resumen. Artemis valida las direcciones de destino en
cada redirección. El resultado de la página se trata como datos externos.

Esta versión admite documentos HTML públicos. El navegador renderiza el
HTML sin acceso a la red y con JavaScript desactivado. Las páginas que
requieren inicio de sesión o JavaScript y las acciones que escriben en
cuentas externas quedan fuera de esta versión.

## Ventana privada para iniciar sesión

Desde la raíz del servidor, inicia la ventana.

```sh
docker compose up -d artemis-browser-login
```

Desde tu equipo, abre un túnel con el mismo usuario y servidor que usas
habitualmente para entrar por SSH.

```sh
ssh -N -L 6080:127.0.0.1:6080 usuario@servidor
```

Obtén el código temporal de noVNC desde el servidor.

```sh
docker compose exec -T artemis-browser-login cat /tmp/browser-runtime/viewer-code
```

Abre [noVNC](http://127.0.0.1:6080/vnc.html?autoconnect=true) e introduce ese
código cuando lo pida. Chromium abre Substack para que entres como `@yosoyartemisa` y completes allí la
verificación que solicite. El puerto público del servicio está limitado
a la interfaz local del servidor. La ventana admite un visor a la vez.
La sesión se desconecta tras cinco minutos de inactividad y el servicio
termina si pasan quince minutos sin un visor conectado.

Cuando termines, cierra Chromium o detén solo la ventana.

```sh
docker compose stop artemis-browser-login
```

El volumen `browser-profile` conserva el perfil al detener o recrear la
ventana. El perfil se trata como una credencial local y su directorio solo
permite acceso al usuario del contenedor. La habilidad de lectura sigue
usando el navegador aislado. La ventana autenticada queda bajo control
del operador. El perfil seccomp está basado en el [perfil de Playwright
1.64.1](https://github.com/microsoft/playwright/blob/v1.64.1/utils/docker/seccomp_profile.json).

## Comentarios de Substack

`artemis-browser-act` usa ese mismo perfil, sin mostrar la ventana, solo
cuando la API de Substack rechaza un comentario o una respuesta que el
usuario pidió. Abre la Note, escribe en el cuadro de comentario y pulsa
el botón de publicar. No navega fuera de Substack. Si el perfil está
abierto en noVNC, no lo usa a la vez. La cookie no entra en la conversación.
