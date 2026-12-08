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
