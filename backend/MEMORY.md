Memoria vectorial
=================

`app/infrastructure/memory_manager.py` usa ChromaDB persistente y embeddings
normalizados de `sentence-transformers/all-MiniLM-L6-v2` calculados en CPU.
Las colecciones son `agent_memory` y `agent_relations`.
Todas las consultas y borrados filtran por el agente que invoca la herramienta.

Las herramientas registradas son `memory.search`, `memory.remember` y
`memory.forget`. Reciben `collection` (por defecto `agent_memory`) y `text`;
para borrar se usa `id`. La búsqueda acepta `limit` entre 1 y 50 y devuelve
ID, texto y distancia coseno (menor es más similar). Las escrituras y borrados
requieren aprobación mediante el registro de herramientas existente.
La conversación tiene además una ruta de selección automática. Con
`memory.records` asignada, Artemis detecta en español preferencias, proyectos,
metas, decisiones y avances. Selecciona hasta cinco fragmentos por mensaje.
En WhatsApp y Telegram el modelo también puede proponer una cita literal
del usuario. Los comandos explícitos de memoria tienen su propio flujo.
Evita incluir datos sensibles. Los filtros automáticos son parciales.
Para excluir un mensaje de la selección automática indica «no guardes esto».

En la web se usa el permiso de memoria del agente principal y la configuración
de recuperación semántica del proveedor que respondió. Cada cuenta y cada
conversación tienen su propio ámbito. El historial del chat sigue en PostgreSQL.
La cola de recuerdos se revisa cada cinco segundos y escribe en la colección
`artemis_selected_memories` de Chroma. El perfil se recupera por ámbito y
los demás recuerdos por similitud, con prioridad por importancia y antigüedad.
El administrador puede consultar los registros en Cerebro. La selección se
aplica a mensajes nuevos y no reprocesa el historial.

Docker monta `memory-data` en `/data/memory`, escribible por UID 10001 incluso
con el sistema raíz de solo lectura. No eliminar ese volumen para conservar
las memorias. Para copias consistentes, detener el escritor antes de copiarlo.
Usar un único proceso API por volumen; no compartirlo entre réplicas.

La imagen descarga el modelo durante la construcción y lo guarda en
`/opt/models/all-MiniLM-L6-v2`; la inferencia funciona sin red. La construcción
inicial requiere acceso a Hugging Face y espacio para PyTorch y el modelo.
Fuera de Docker: `ARTEMIS_MEMORY_DIR`, `ARTEMIS_EMBEDDING_MODEL_PATH` y
`ARTEMIS_EMBEDDINGS_OFFLINE=true` permiten configurar disco y modelo local.
Sin ruta local, la primera operación descarga el modelo; las importaciones e
inicialización son diferidas y no bloquean el arranque de la API.
Los datos se almacenan en claro: aplicar los permisos y copias del host.

Propuesta pendiente para el modelo mini
---------------------------------------

Cuando se evalúe el modelo mini previsto para otra tarea de Artemis, probar
si también puede resumir periódicamente cada conversación y extraer decisiones,
preferencias y avances para la memoria episódica. Mantener el aislamiento por
cuenta, canal y chat, respetar las solicitudes de privacidad y verificar cada
dato contra el mensaje original antes de guardarlo.

Evaluar por separado la recuperación en español con consultas parafraseadas.
Si el modelo mini admite embeddings multilingües, comparar su precisión, latencia
y consumo de memoria con MiniLM en una colección de prueba antes de decidir
si conviene reutilizarlo para la búsqueda vectorial.
