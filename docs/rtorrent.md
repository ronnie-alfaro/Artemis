# rTorrent y ruTorrent

Artemis usa la API XML-RPC de rTorrent que comparte las descargas con ruTorrent.
La página web de ruTorrent no es la URL de la API. Pide al proveedor la ruta
HTTPS exacta (por ejemplo, `https://servidor.example/RPC2`) y una cuenta Basic
con los permisos mínimos para consultar, detener e iniciar descargas.
La cuenta es común a los agentes autorizados en esta instalación.

1. Desde la raíz del servidor con OpenBao configurado, ejecuta en una terminal
   privada `python3 scripts/openbao_service_secrets.py configure-rtorrent`.
   Introduce la URL, el usuario y la contraseña en los campos ocultos. Evita
   credenciales en la URL, argumentos, chats o archivos de entorno.
2. El script verifica el cifrado de `ARTEMIS_RTORRENT.bao` con OpenBao Transit.
   La verificación no intenta conectarse al servidor. Reinicia la API con
   `docker compose restart artemis-api` para cargar el secreto.
3. En Agentes asigna `rtorrent.downloads` solo a bots de confianza. Quien pueda
   usar la habilidad podrá ver nombres y hashes y confirmar cambios.
4. Prueba la lectura con `torrents`. Muestra hasta diez resultados con estado,
   porcentaje y hash. Filtra por nombre con `torrents ubuntu` o por hash completo.

Para detener o iniciar una descarga usa `pausa torrent HASH` o
`reanuda torrent HASH` con los 40 caracteres hexadecimales del listado.
Revisa el hash y responde en el mismo chat con `confirmo torrent` o
`cancelar torrent` en cinco minutos. Una nueva propuesta sustituye a la anterior.
Si hay un fallo de conexión, consulta el estado antes de repetir la orden.
Para rotar credenciales repite la configuración y reinicia la API.

[Métodos XML-RPC](https://kannibalox.github.io/rtorrent-docs/cmd-ref.html)
empleados: `d.multicall2`, `d.stop` y `d.start`.
