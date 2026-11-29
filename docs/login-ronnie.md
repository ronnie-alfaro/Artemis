# Inicio de sesión de Ronnie

La instalación conserva su modo de acceso actual mientras `ARTEMIS_AUTH_ORIGIN` esté vacío. La primera etapa habilita una única cuenta, **ronnie**, con el rol de administrador. El token Bearer existente sigue disponible para clientes API y automatizaciones.

## Activación en el Compose principal

1. Comprueba que el dominio público de Artemis tenga HTTPS y que el proxy preserve la cabecera `Origin`. Usa el origen exacto que muestra el navegador, incluido el puerto si aplica.
2. Con la nueva imagen ya desplegada, ejecuta desde la raíz `docker compose exec artemis-api python -m app.infrastructure.operator_auth`. Introduce dos veces una contraseña aleatoria de al menos 20 caracteres, guardada en tu gestor de contraseñas. La terminal no muestra lo que escribes. Volver a ejecutar el comando cambia la contraseña y revoca las sesiones anteriores.
3. Define `ARTEMIS_AUTH_ORIGIN` en el `.env` del Compose con el origen público HTTPS, sin barra final ni ruta. Recrea API y web con el comando habitual del proyecto.
4. Abre el dominio HTTPS en una ventana privada y comprueba el inicio y el cierre de sesión. Verifica también cualquier cliente que dependa del token Bearer.

Para volver al acceso anterior, elimina `ARTEMIS_AUTH_ORIGIN` del entorno y recrea API y web. Si después reactivas el acceso por cuenta, aprovisiona de nuevo la contraseña antes de recrearlos para revocar cualquier sesión anterior.

PostgreSQL guarda una sal aleatoria y un hash scrypt por contraseña. Las sesiones contienen identificadores aleatorios de 256 bits y la base guarda su huella SHA-256. La cookie de sesión exige HTTPS, evita acceso desde JavaScript y tiene una vigencia máxima de ocho horas. Las operaciones autenticadas con cookie que modifican datos requieren el origen HTTPS configurado. Cinco intentos fallidos bloquean el login por contraseña durante cinco minutos y el contador se mantiene al reiniciar la API.

## Etapas siguientes

1. Habilitar `/olympus` con autorización de administrador en la API y una pantalla de gestión. Mantener acotado el acceso a los usuarios mientras lo demás siga siendo global.
2. Asociar datos y credenciales existentes a Ronnie. Aislar agentes, memoria e historial, y después ejecutar y enrutar cada canal por propietario.
3. Habilitar cuentas adicionales cuando las comprobaciones entre dos usuarios cubran API, canales, recepción de mensajes y tareas en segundo plano.
