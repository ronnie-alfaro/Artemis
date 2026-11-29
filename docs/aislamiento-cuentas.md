# Aislamiento por cuenta

## 1. Propiedad y cifrado de conexiones

WhatsApp y Telegram almacenan su configuración en PostgreSQL bajo `(owner_id, provider)`. El UUID de `ronnie` se obtiene de la cuenta aprovisionada en la base. El valor persistido se autentica con el contexto `account:<uuid>:channel:<provider>`. Los tokens administrados desde el entorno siguen siendo credenciales de la instalación durante esta etapa.

En el arranque, el almacén adopta las conexiones persistidas anteriores para `ronnie` en una única transacción. Primero descifra y valida cada registro, luego vuelve a cifrar bajo el nuevo contexto, verifica el resultado y elimina la fila anterior. Un error deja intactos los registros originales. La migración detecta un canal presente en ambos ámbitos y se detiene antes de reemplazar datos. Mantén un respaldo coordinado de PostgreSQL y de las claves anteriores antes de convertir una instalación con credenciales persistidas. Si la migración ya se aplicó, restaura el respaldo antes de ejecutar una imagen que solo lea la tabla anterior.

Una instalación sin cuenta aprovisionada conserva la compatibilidad con su tabla anterior. Una vez aprovisionado el administrador, el propietario se deriva de PostgreSQL aunque el acceso por navegador vuelva a usar el token de administrador. El ingreso de cuentas pendientes sigue cerrado. Esta etapa usa un rol de base de datos compartido y aplica el ámbito de propiedad en el almacén. Antes de abrir acceso multiusuario, agrega políticas de base de datos o un límite de acceso equivalente que se pueda verificar sin depender de los filtros de la interfaz.

## 2. Datos y entrega

Propagar la identidad de cuenta desde autenticación web y desde cada conexión entrante. Particionar conversaciones, perfiles, memoria, aprobaciones, webhooks y recordatorios. Añadir restricciones de propiedad que cubran consultas directas y trabajos pendientes. Migrar los datos existentes al dueño de la instalación con operaciones verificadas y reversibles.

Después, extender el patrón de las credenciales de canales a Seerr, Karakeep, Usenet y otras integraciones. La autorización para descifrar debe corresponder a la cuenta que originó la operación y al servicio que necesita el secreto.

## 3. Workers y activación

Vincular el dueño a cada trabajo y propagar la misma identidad en reintentos, aprobaciones y entregas. Separar ejecutores, almacenes de trabajo, credenciales y límites de consumo por cuenta. Conservar los trabajos antiguos en el ámbito de Ronnie hasta migrarlos. Probar dos cuentas concurrentes con los mismos nombres de agente, los mismos tipos de canal y trabajos pendientes en ambos ámbitos antes de habilitar a clientes.
