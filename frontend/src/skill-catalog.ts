import type { IconName } from "./ui";

type Capability = { title: string; description: string; icon: IconName };
type WorkflowStep = { title: string; description: string };
type Skill = {
  id: string;
  name: string;
  category: string;
  icon: IconName;
  description: string;
  service: string;
  confirmation?: string;
  capabilities: Capability[];
  workflow: { title: string; steps: [WorkflowStep, WorkflowStep, WorkflowStep] };
};

export const skillCatalog: Skill[] = [
  {
    id: "usgs", name: "Sismos USGS", category: "Actividad sísmica", icon: "bolt",
    service: "Catálogo mundial de USGS",
    description: "Consulta temblores recientes o históricos por lugar, fecha y magnitud.",
    workflow: { title: "Revisar los temblores de un lugar", steps: [
      { title: "Eliges un lugar y un periodo", description: "Puedes indicar un país, una ciudad o coordenadas." },
      { title: "Artemis consulta USGS", description: "Filtra y ordena los sismos desde el más reciente." },
      { title: "Exploras los resultados", description: "Consulta el epicentro, el impacto registrado y la ficha oficial." },
    ]},
    capabilities: [
      { title: "Combinar lugar y fecha", description: "Acota la búsqueda por magnitud y fechas en UTC.", icon: "clock" },
      { title: "Explorar por zona", description: "Consulta Costa Rica y su costa, otros países o un radio desde una ciudad o coordenadas.", icon: "search" },
      { title: "Consultar un evento", description: "Revisa intensidad, profundidad, alertas y productos cuando USGS los publica.", icon: "skills" },
    ],
  },
  {
    id: "google", name: "Google Workspace", category: "Productividad", icon: "skills",
    service: "Google Calendar, Drive y Docs",
    description: "Consulta calendarios, busca archivos y trabaja con tus documentos desde WhatsApp.",
    confirmation: "El chat te pedirá confirmación antes de escribir en Google.",
    workflow: { title: "Usar Google Workspace desde WhatsApp", steps: [
      { title: "Asigna la habilidad a tu agente", description: "Activa Google Workspace en Agentes." },
      { title: "Vincula tu cuenta", description: "Escribe «google vincular» en tu chat privado y usa su identificador al autorizar Google desde el servidor." },
      { title: "Pide una consulta o un cambio", description: "Revisa los datos y escribe «confirmo» para aplicar una modificación." },
    ]},
    capabilities: [
      { title: "Calendar", description: "Lista calendarios, consulta eventos y crea o modifica citas.", icon: "clock" },
      { title: "Drive", description: "Busca y renombra archivos, y lee o edita archivos de texto.", icon: "search" },
      { title: "Docs", description: "Lee y crea documentos, añade texto o sustituye una frase.", icon: "skills" },
    ],
  },
  {
    id: "seerr", name: "Seerr", category: "Películas y series", icon: "skills", service: "Tu biblioteca en Seerr",
    description: "Encuentra películas y series para tu biblioteca y sigue el estado de tus solicitudes.",
    confirmation: "Crear una solicitud requiere tu confirmación.",
    workflow: { title: "Pedir una película para tu biblioteca", steps: [
      { title: "Eliges qué ver", description: "Mencionas la película que te interesa." },
      { title: "Artemis busca en Seerr", description: "Encuentra la ficha y comprueba su disponibilidad." },
      { title: "Confirmas la solicitud", description: "Seerr registra el pedido y te permite seguir su estado." },
    ]},
    capabilities: [
      { title: "Buscar títulos", description: "Encuentra coincidencias por nombre y distingue películas, series y años de estreno.", icon: "search" },
      { title: "Ver detalles", description: "Revisa la ficha y comprueba si el título ya está disponible.", icon: "home" },
      { title: "Solicitar título", description: "Añade una película o una serie a las solicitudes de la biblioteca.", icon: "check" },
      { title: "Ver pendientes", description: "Consulta solicitudes pendientes y comprueba el estado de cada una.", icon: "clock" },
    ],
  },
  {
    id: "tmdb", name: "TMDB", category: "Descubrimiento", icon: "search", service: "The Movie Database",
    description: "Explora películas y series para descubrir qué ver y cuándo llega el próximo estreno.",
    workflow: { title: "Encontrar una película para esta noche", steps: [
      { title: "Defines qué te apetece", description: "Compartes un género, un título de referencia o un año." },
      { title: "Artemis explora TMDB", description: "Cruza tus criterios con películas y series del catálogo." },
      { title: "Recibes opciones", description: "Ves títulos y fechas para decidir qué ver." },
    ]},
    capabilities: [
      { title: "Explorar estrenos", description: "Consulta tendencias, próximos estrenos y episodios programados.", icon: "clock" },
      { title: "Encontrar algo para ver", description: "Busca por título, género, año o palabras clave.", icon: "search" },
      { title: "Comparar y descubrir", description: "Compara títulos y encuentra películas o series similares.", icon: "skills" },
    ],
  },
  {
    id: "karakeep", name: "Karakeep", category: "Marcadores", icon: "webhook", service: "Tu biblioteca en Karakeep",
    description: "Encuentra enlaces en tu biblioteca personal y guarda los que quieras volver a consultar.",
    confirmation: "Guardar un enlace requiere tu confirmación.",
    workflow: { title: "Recuperar un artículo guardado", steps: [
      { title: "Recuerdas el tema", description: "Describes de qué trataba el artículo." },
      { title: "Artemis busca en tu biblioteca", description: "Compara el tema con los marcadores guardados." },
      { title: "Abres el enlace", description: "Recibes coincidencias con el título y un extracto." },
    ]},
    capabilities: [
      { title: "Buscar marcadores", description: "Recupera enlaces guardados con sus títulos y extractos.", icon: "search" },
      { title: "Guardar un enlace", description: "Añade un enlace a la biblioteca para tenerlo disponible más adelante.", icon: "check" },
    ],
  },
  {
    id: "usenet", name: "Usenet", category: "Descargas", icon: "arrow", service: "NZBPlanet y NZBGet",
    description: "Encuentra archivos en NZBPlanet y administra su descarga en NZBGet.",
    confirmation: "Los cambios en la cola de descargas requieren tu confirmación.",
    workflow: { title: "Encontrar un archivo y seguir su descarga", steps: [
      { title: "Defines qué buscas", description: "Indicas el nombre del archivo y, si aplica, su categoría." },
      { title: "Artemis consulta NZBPlanet", description: "Compara los resultados por tamaño, categoría y fecha." },
      { title: "Confirmas la descarga", description: "El archivo entra en la cola de NZBGet, donde puedes seguir su progreso." },
    ]},
    capabilities: [
      { title: "Buscar y revisar resultados", description: "Filtra por categoría y revisa tamaño y fecha antes de elegir.", icon: "search" },
      { title: "Enviar a la cola", description: "Agrega el resultado elegido al gestor de descargas.", icon: "arrow" },
      { title: "Seguir el progreso", description: "Consulta la cola, la velocidad, el espacio libre y las descargas recientes.", icon: "clock" },
      { title: "Administrar la cola", description: "Pausa o reanuda las descargas en el gestor.", icon: "settings" },
    ],
  },
  {
    id: "monitor", name: "Monitor de URL", category: "Automatización", icon: "bell", service: "Planificador de Artemis",
    description: "Revisa una URL HTTPS pública cada una o más horas. Avisa si falla o aparece una palabra.",
    workflow: { title: "Vigilar una página", steps: [
      { title: "Indica la URL", description: "Pide revisar https://example.org cada 2 horas." },
      { title: "Añade una palabra opcional", description: "Por ejemplo, busca mantenimiento sin distinguir mayúsculas." },
      { title: "Recibe el aviso", description: "Si hay un problema, Artemis responde en el chat de origen." },
    ]},
    capabilities: [
      { title: "Detectar caídas", description: "Comprueba la conexión y el estado HTTP.", icon: "bell" },
      { title: "Buscar texto", description: "Busca una palabra o frase en el primer MB de la respuesta.", icon: "check" },
      { title: "Gestionar monitores", description: "Lista o cancela las revisiones desde el mismo chat.", icon: "clock" },
    ],
  },
  {
    id: "reminders", name: "Tareas programadas", category: "Automatización", icon: "clock", service: "Planificador de Artemis",
    description: "Programa avisos o acciones para una fecha, un plazo o una condición.",
    workflow: { title: "Preparar un aviso a una hora concreta", steps: [
      { title: "Defines el aviso", description: "Decides qué necesitas recordar y cuándo." },
      { title: "Artemis programa la tarea", description: "Guarda el mensaje y la fecha elegida." },
      { title: "Recibes el recordatorio", description: "El aviso llega a la conversación al cumplirse el horario." },
    ]},
    capabilities: [
      { title: "Programar avisos", description: "Recibe un recordatorio cuando llegue el momento definido.", icon: "bell" },
      { title: "Vincular una acción", description: "Activa una acción autorizada cuando se cumpla una condición compatible.", icon: "bolt" },
      { title: "Revisar tareas", description: "Consulta qué tareas están pendientes y cancela las que ya no necesitas.", icon: "check" },
    ],
  },
  {
    id: "memory", name: "Memoria", category: "Conversación", icon: "brain", service: "Memoria de Artemis",
    description: "Recupera información de una conversación y conserva datos útiles para futuros turnos.",
    confirmation: "Los cambios siguen la preferencia de confirmación de la PERSONA.",
    workflow: { title: "Recuperar una decisión anterior", steps: [
      { title: "Planteas qué quieres recordar", description: "Mencionas el tema o la decisión que necesitas revisar." },
      { title: "Artemis consulta la memoria", description: "Busca coincidencias en los recuerdos de esa conversación." },
      { title: "Recuperas el dato", description: "Ves los recuerdos relacionados con tu búsqueda." },
    ]},
    capabilities: [
      { title: "Buscar recuerdos", description: "Encuentra recuerdos de la conversación que coincidan con el tema.", icon: "search" },
      { title: "Guardar un recuerdo", description: "Conserva una preferencia, un dato o un acuerdo de la conversación.", icon: "brain" },
      { title: "Actualizar un recuerdo", description: "Corrige la información de un recuerdo existente.", icon: "edit" },
    ],
  },
  {
    id: "curiosity", name: "Curiosidad", category: "Integraciones", icon: "webhook", service: "Servicios autorizados",
    description: "Conecta fuentes externas de lectura para ampliar lo que Artemis puede consultar en una conversación.",
    workflow: { title: "Consultar datos de una fuente nueva", steps: [
      { title: "Identificas la fuente", description: "Compartes qué servicio de lectura quieres consultar." },
      { title: "Artemis reconoce las consultas", description: "Registra las operaciones de lectura compatibles con la conversación." },
      { title: "Obtienes información", description: "Puedes consultar esa fuente usando las operaciones registradas." },
    ]},
    capabilities: [
      { title: "Aprender una fuente", description: "Identifica qué consultas de lectura ofrece un servicio compatible.", icon: "brain" },
      { title: "Consultar información", description: "Recupera datos a través de las consultas registradas para la conversación.", icon: "search" },
      { title: "Gestionar fuentes", description: "Revisa y retira las conexiones que están disponibles en el chat.", icon: "settings" },
    ],
  },
  {
    id: "github", name: "GitHub", category: "Repositorios", icon: "tools", service: "GitHub",
    description: "Consulta repositorios y revisa la actividad de tus proyectos.",
    workflow: { title: "Revisar el avance de un proyecto", steps: [
      { title: "Eliges el repositorio", description: "Indicas qué proyecto quieres revisar." },
      { title: "Artemis consulta GitHub", description: "Busca la actividad pertinente en commits o pull requests." },
      { title: "Abres lo importante", description: "Recibes títulos y enlaces para revisar los cambios." },
    ]},
    capabilities: [
      { title: "Explorar repositorios", description: "Encuentra los repositorios accesibles para la integración.", icon: "search" },
      { title: "Revisar cambios", description: "Consulta ramas y commits para seguir el historial del proyecto.", icon: "clock" },
      { title: "Seguir el trabajo", description: "Consulta incidencias y pull requests con sus enlaces.", icon: "check" },
    ],
  },
  {
    id: "codex", name: "Codex", category: "Desarrollo", icon: "tools", service: "Trabajador de Codex",
    description: "Analiza proyectos, responde preguntas sobre código e implementa herramientas para Artemis.",
    workflow: { title: "Entender una parte del código", steps: [
      { title: "Planteas la duda", description: "Indicas el comportamiento o la parte del proyecto que quieres entender." },
      { title: "Codex revisa el proyecto", description: "Busca el código y sigue el flujo relacionado con la pregunta." },
      { title: "Recibes una explicación", description: "El resultado vuelve a la conversación cuando termina la revisión." },
    ]},
    capabilities: [
      { title: "Investigar el proyecto", description: "Revisa el código y responde con el contexto de la tarea.", icon: "search" },
      { title: "Crear herramientas", description: "Implementa cambios de código y ejecuta las comprobaciones pertinentes.", icon: "tools" },
      { title: "Consultar resultados", description: "Revisa las tareas recientes, sus respuestas y los parches disponibles.", icon: "clock" },
    ],
  },
  {
    id: "antigravity", name: "Antigravity", category: "Desarrollo", icon: "bolt", service: "Google Antigravity",
    description: "Delega tareas de análisis y desarrollo en el proyecto y recibe los resultados en la conversación.",
    workflow: { title: "Preparar un cambio en el proyecto", steps: [
      { title: "Describes el cambio", description: "Explicas qué debería hacer el proyecto y cuál es el resultado esperado." },
      { title: "Antigravity trabaja en la tarea", description: "Revisa los archivos, implementa el cambio y ejecuta las comprobaciones pertinentes." },
      { title: "Revisas el resultado", description: "Recibes la respuesta de la tarea y los cambios que se produjeron." },
    ]},
    capabilities: [
      { title: "Analizar el proyecto", description: "Busca archivos y revisa el contexto técnico de una tarea.", icon: "search" },
      { title: "Implementar cambios", description: "Edita archivos y ejecuta las comprobaciones del proyecto.", icon: "edit" },
      { title: "Revisar el resultado", description: "Consulta el progreso y los cambios de las tareas recientes.", icon: "clock" },
    ],
  },
  {
    id: "browser", name: "Playwright", category: "Navegación", icon: "search",
    service: "Navegador de Artemis",
    description: "Lee páginas públicas desde los canales de Artemis.",
    workflow: { title: "Leer una página desde el chat", steps: [
      { title: "Asigna Playwright", description: "Activa la habilidad en Agentes." },
      { title: "Comparte un enlace", description: "Envía una URL pública HTTPS al chat." },
      { title: "Pide lo que necesitas", description: "Artemis puede explicar el texto que encontró." },
    ]},
    capabilities: [
      { title: "Leer una página", description: "Extrae el título y texto visible de la página.", icon: "search" },
    ],
  },
  {
    id: "substack", name: "Substack", category: "Escritura", icon: "edit",
    service: "Notes de Substack",
    description: "Lee Notes, da Me gusta, publica las suyas, comenta Notes de otras cuentas y responde comentarios.",
    confirmation: "Comentar o responder publica con la cuenta de Artemis.",
    workflow: { title: "Comentar una Note desde el chat", steps: [
      { title: "Envías el enlace", description: "Pide un comentario o una respuesta y acompáñalo con la Note." },
      { title: "Artemis lee el hilo", description: "Recupera el texto y los comentarios con su identificador." },
      { title: "Publica tu pedido", description: "Comenta la Note de otra cuenta o responde un comentario del hilo. Si la API lo rechaza, lo intenta el navegador con la sesión iniciada." },
    ]},
    capabilities: [
      { title: "Leer y reaccionar", description: "Lee la Note o el artículo y puede dar Me gusta si el mensaje lo autoriza.", icon: "search" },
      { title: "Comentar una Note", description: "Publica un comentario en la Note de otra cuenta.", icon: "edit" },
      { title: "Responder un comentario", description: "Contesta un comentario del hilo usando el identificador leído.", icon: "check" },
    ],
  },
  {
    id: "rtorrent", name: "rTorrent", category: "Descargas", icon: "arrow", service: "rTorrent y ruTorrent",
    description: "Consulta el progreso y controla torrents individuales.",
    confirmation: "Cada pausa o reanudación requiere confirmación.",
    workflow: { title: "Gestionar un torrent", steps: [
      { title: "Conecta el servicio", description: "Configura XML-RPC con OpenBao y asigna rTorrent en Agentes." },
      { title: "Elige un torrent", description: "Escribe «torrents» y copia el hash completo." },
      { title: "Confirma la orden", description: "Usa «pausa torrent HASH» o «reanuda torrent HASH» y responde «confirmo torrent»." },
    ]},
    capabilities: [
      { title: "Estado y progreso", description: "Filtra por nombre con «torrents ubuntu».", icon: "search" },
      { title: "Pausar o reanudar", description: "Puedes descartar la orden con «cancelar torrent».", icon: "settings" },
    ],
  },
];

export const terraquake: Skill = {
  id: "terraquake", name: "TerraQuake", category: "Actividad sísmica", icon: "bolt", service: "Catálogo de TerraQuake",
  description: "Consulta sismos recientes o históricos y revisa su magnitud, profundidad y ubicación.",
  workflow: { title: "Consultar sismos de un periodo", steps: [
    { title: "Defines las fechas", description: "Eliges el inicio y el final del periodo que quieres consultar." },
    { title: "Artemis consulta TerraQuake", description: "Recupera eventos del catálogo para ese rango." },
    { title: "Ves los sismos encontrados", description: "Puedes revisar magnitud, profundidad, ubicación y hora." },
  ]},
  capabilities: [
    { title: "Consultar sismos recientes", description: "Revisa eventos por periodo o por rango de fechas.", icon: "clock" },
    { title: "Filtrar resultados", description: "Aplica un filtro de magnitud mínima o región italiana por consulta.", icon: "search" },
    { title: "Ver datos del sismo", description: "Consulta el lugar, la magnitud, la profundidad y la hora del evento.", icon: "skills" },
  ],
};
