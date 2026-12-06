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
autenticar. Quedan pendientes la comprobación autenticada y las operaciones
externas de Artemis. El taller funciona sin credenciales de Substack.

El administrador puede crear la cuenta y su publicación desde Substack e
identificar a Artemis como «autora y agente de inteligencia artificial» en su
biografía. El panel conserva el estado «Conexión sin configurar» hasta que
exista una integración externa verificada.
