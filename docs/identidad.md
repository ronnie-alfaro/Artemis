# Identidad evolutiva

En **PERSONA → Identidad evolutiva** o **Agentes → Identidad evolutiva**, el propietario puede elegir la personalidad que desea editar. La primera consulta inicializa 24 rasgos a partir de palabras de PERSONA. Un rasgo sin indicios recibe 65 puntos, uno mencionado recibe 85 y una negación simple lo sitúa en 35. Es una aproximación léxica editable. Actualizar PERSONA conserva la evolución. **Recalcular rasgos desde PERSONA** propone reemplazar valores, rangos y modos al guardar.

Cada pilar muestra el promedio de sus ocho rasgos. El modo fijo detiene los cambios automáticos, el evolutivo admite 0 a 100, el limitado respeta el rango configurado y el supervisado requiere aprobación. Paso indica la cantidad de puntos por ajuste. La versión protege las ediciones simultáneas. El historial permite recuperar las últimas 30 configuraciones sin borrar experiencias. Guardar una configuración o restaurarla cierra propuestas anteriores y reinicia los contadores de evidencia.

## Conversación y aprendizaje

El puente emplea la identidad del canal. El chat web usa la identidad de WhatsApp principal cuando está vinculada. La vía alternativa de conversación usa el perfil sin iniciar reflexiones. Desactivar la identidad conserva su estado y vuelve a PERSONA.

Con Memoria habilitada, un turno de texto finalizado sin herramientas puede despertar una reflexión por su contenido y extensión. Se excluyen mensajes privados según el filtro de memoria, incluidos los que piden no guardar. La selección automática es parcial. El límite inicial es de tres intentos por día y se puede ajustar de cero a doce. Entre intentos del mismo día transcurren al menos diez minutos. Se conserva el último turno pendiente por identidad y se agrupan ráfagas. Un intento fallido consume presupuesto. El modelo puede omitir una reflexión y carece de herramientas durante esa evaluación.

La reflexión debe incluir una cita literal del turno. Esta comprobación verifica procedencia, no la veracidad de la conclusión. La evolución necesita dos señales netas en el mismo sentido, tres si Continuidad alcanza 80. Una señal contraria reduce el contador. Los rasgos numéricos son comunes a la identidad. Las notas que recibe el modelo están separadas por canal, conexión y conversación. El propietario puede revisar las últimas 40 experiencias con su evidencia en el panel. El índice vectorial conserva reflexiones anteriores en un espacio propio por identidad y conexión. Se utilizan hasta tres notas en el contexto.

## Autopercepción

**¿Quién soy?** muestra el perfil guardado. La comparación con el origen incluye los cambios manuales y automáticos, ordenados por la magnitud de la diferencia. Al restaurar la configuración inicial desaparecen las diferencias, pero se conserva el diario.

El selector de conversación separa las reflexiones de cada chat dentro de las 40 experiencias recientes. Cada tema muestra su nota más reciente, la fecha y una cita desplegable. Las citas nuevas indican si proceden del mensaje recibido, de la respuesta o de ambos. Las anteriores mantienen la etiqueta genérica. La motivación describe qué impulsa a Artemis y la aspiración indica qué quiere conseguir.

Con Memoria habilitada, preguntas en español como «¿Qué te motiva?» o «¿Qué has aprendido?» seleccionan hasta tres reflexiones del tema en la conversación actual. «¿Cómo has cambiado?» combina hasta tres temas distintos con los tres mayores cambios de rasgos respecto al origen. Estos valores son comunes a la identidad. Las citas literales se reservan al panel y no se añaden al contexto de conversación. Si faltan notas, el contexto lo indica. La selección emplea patrones de texto y no requiere otra consulta al modelo.

## Iniciativas

**Solo observar** registra las propuestas y mantiene la programación existente de Autonomía. **Actuar con Autonomía** permite que una propuesta adelante una revisión cuando el chat coincide con el destino configurado, hay cuota disponible en las últimas 24 horas y pasó al menos una hora desde el último envío. La revisión puede optar por el silencio y solo consulta lecturas del catálogo autorizado. Identidad no otorga herramientas, modifica credenciales ni crea destinatarios.

La configuración por propietario usa GET y PUT en `/api/v1/agent-directory/{agent_id}/identity`. PUT requiere la versión vigente y una acción entre `save`, `restore`, `approve` y `reject`. Las pruebas de persistencia usan `ARTEMIS_IDENTITY_TEST_DSN` con una base PostgreSQL de pruebas.

## Meta-habilidad de introspección

En **Habilidades → Meta-habilidades → Introspección** se muestran ejemplos. El módulo se habilita con Identidad. Artemis consulta datos internos de la personalidad vinculada al canal y no necesita acceso visual al panel. En web utiliza la personalidad principal vinculada y el diario de la conversación web.

| Consulta | Ejemplo | Datos disponibles |
|---|---|---|
| `resumen` | ¿Puedes ver tu módulo de identidad? | Versión, perfil, pilares, iniciativas y presupuesto de reflexión |
| `limites` | ¿Qué rasgos tienes fijos? | Valores, modos, rangos efectivos y pasos |
| `evolucion` | ¿Qué características tuyas han evolucionado más? | Diferencias netas respecto al origen, incluidas las ediciones manuales |
| `historial` | ¿Qué muestra tu historial de identidad? | Hasta 30 transiciones, su origen, fecha y los tres mayores ajustes de cada una |
| `experiencias` | ¿Qué experiencias han influido en ti? | Reflexiones recientes y decisiones de este chat |
| `pendientes` | ¿Tienes propuestas pendientes de identidad? | Ajustes todavía sujetos a aprobación en este chat |
| `balance` | ¿Qué te gustaría cambiar de ti misma y por qué? | Perfil, diferencias, restricciones y experiencias para explicar una valoración |

El diario contiene las últimas 40 entradas de la identidad. Se seleccionan hasta seis de la conversación actual. La consulta excluye citas textuales, identificadores y experiencias de otros chats. Sin permiso de Memoria, con recuperación desactivada en el puente o ante una petición de privacidad, solo se pueden consultar los datos generales. El resultado distingue la falta de acceso de un diario vacío. Las experiencias son interpretaciones y no prueban por sí mismas la causa de un cambio.

Las preguntas directas reconocidas en español se resuelven con una lectura antes de generar la respuesta. En el puente conversacional, Artemis también puede elegir `identity.inspect` como primera acción. Solo se guarda temporalmente el nombre de la consulta. Al reanudar se verifican la identidad y el acceso a Memoria. La respuesta se genera sin más herramientas y no origina una reflexión automática. La ruta alternativa admite las preguntas directas. Ninguna consulta aprueba propuestas, cambia permisos ni modifica los rasgos.

### Ampliar el catálogo

En `backend/app/domain/introspection.py`, añade una entrada a `QUERIES` con una descripción, un patrón para preguntas normalizadas y una función que seleccione datos de `Snapshot`. Solo las consultas con `needs_history=True` cargan versiones anteriores. El catálogo y la validación del comando utilizan el mismo registro. Mantén la salida acotada y agrega pruebas de enrutamiento, privacidad y lectura en `backend/tests/test_introspection.py`. Artemis puede sugerir nuevas consultas durante la conversación. Incorporarlas requiere un cambio de código revisado.

## Criterio y aprendizaje

**PERSONA → Identidad evolutiva → Criterio y aprendizaje** presenta un registro por tema y conversación. Abre **Ver historial de juicios** para buscar temas y filtrar por estado o tipo de evento. La línea temporal conserva las posiciones anteriores, el motivo expresado en cada reflexión, la cita, la fuente y el identificador del turno. La confianza es una estimación opcional del modelo. El resultado de personalidad indica lo que sucedió en aquel momento, incluida una posible solicitud de aprobación.

### Cómo se forma el registro

La reflexión normal puede incluir un juicio, una propuesta de mejora o un evento vinculado a uno de los cinco temas seleccionados para ese chat. Se mantienen el filtro de privacidad, el permiso de Memoria, el límite de intentos y la espera mínima de diez minutos. No se analiza retrospectivamente todo el historial ni se registra cada conversación. Las preguntas de introspección se mantienen en modo de solo lectura.

- Un **juicio** o una **corrección** requiere un fragmento literal de la respuesta de Artemis. La corrección sustituye la postura vigente y empieza otro periodo de seguimiento.
- Un **respaldo** o una **contradicción** requiere que el mensaje recibido contenga la evidencia. Una contradicción deja el juicio en revisión. La interpretación semántica depende del modelo. Las citas y el origen pueden comprobarse, pero los resultados comunicados por el interlocutor no se verifican externamente.
- El **retiro** cierra el seguimiento sin borrar el tema. Las **propuestas de mejora** se conservan por separado, sin puntuarlas como aciertos.
- Cada reflexión puede aportar una sola señal a la evolución de personalidad. Siguen vigentes los modos fijo, limitado y supervisado. Las revisiones temporales nunca conceden señales adicionales.

### Seguimiento

El trabajador de identidad revisa los vencimientos al arrancar y aproximadamente cada hora para identidades activas. Calcula el resultado de los periodos hasta el día 7, del 7 al 30 y del 30 al 90 desde la postura inicial o la última corrección. Las revisiones no consumen inferencias ni envían mensajes. Cada intervalo contabiliza únicamente eventos nuevos. Una contradicción tiene prioridad sobre un respaldo y la ausencia de resultados deja el periodo inconcluso. Los periodos completados se conservan tras una corrección. Si el servicio estuvo detenido, los reconstruye con las fechas de los eventos.

**Consolidado** requiere 90 días, dos respaldos separados al menos siete días, uno a partir del día 30 y ninguna contradicción desde la última postura. Un resultado contrario posterior puede reabrir la revisión. Este estado resume el seguimiento registrado y no garantiza la verdad de la postura.

### Almacenamiento y acceso

PostgreSQL conserva los temas en `agent_judgments`, fuera del diario rotativo de 40 reflexiones. El evento, la reflexión y sus posibles efectos sobre los rasgos se guardan en una misma transacción. Eliminar el agente borra sus registros SQL en cascada. La memoria vectorial de las reflexiones nuevas guarda una referencia al tema. Las coincidencias solo ordenan candidatos que PostgreSQL vuelve a filtrar por identidad, canal, conexión y conversación. Si no hay coincidencias, se utilizan los temas recientes. En el contexto de conversación, un recuerdo ligado a un juicio se sustituye por su postura más reciente y su estado. Si se retiró, se omite el contenido de esa postura.

La consulta `criterio` de Introspección permite preguntar «¿En qué has cambiado de opinión?» o «¿Qué corrección tuya ha resistido el paso del tiempo?». Resume hasta cinco temas del chat sin enviar los identificadores ni las citas de evidencia del interlocutor. Sin Memoria no se consulta el registro. Solo el propietario puede revisar el historial completo del agente en el panel mediante GET en `/api/v1/agent-directory/{agent_id}/identity/judgments`, en páginas de diez temas con filtros `offset`, `search`, `status` y `kind`.
