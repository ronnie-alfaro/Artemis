import type { IconName } from "./ui";

type Capability = { title: string; description: string; icon: IconName };
type Skill = {
  id: string;
  name: string;
  category: string;
  icon: IconName;
  description: string;
  service: string;
  confirmation?: string;
  capabilities: Capability[];
};

export const skillCatalog: Skill[] = [
  {
    id: "seerr", name: "Seerr", category: "Películas y series", icon: "skills", service: "Tu biblioteca en Seerr",
    description: "Encuentra películas y series para tu biblioteca y sigue el estado de tus solicitudes.",
    confirmation: "Crear una solicitud requiere tu confirmación.",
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
    capabilities: [
      { title: "Buscar marcadores", description: "Recupera enlaces guardados con sus títulos y extractos.", icon: "search" },
      { title: "Guardar un enlace", description: "Añade un enlace a la biblioteca para tenerlo disponible más adelante.", icon: "check" },
    ],
  },
  {
    id: "usenet", name: "Usenet", category: "Descargas", icon: "arrow", service: "NZBPlanet y NZBGet",
    description: "Encuentra archivos en NZBPlanet y administra su descarga en NZBGet.",
    confirmation: "Los cambios en la cola de descargas requieren tu confirmación.",
    capabilities: [
      { title: "Buscar y revisar resultados", description: "Filtra por categoría y revisa tamaño y fecha antes de elegir.", icon: "search" },
      { title: "Enviar a la cola", description: "Agrega el resultado elegido al gestor de descargas.", icon: "arrow" },
      { title: "Seguir el progreso", description: "Consulta la cola, la velocidad, el espacio libre y las descargas recientes.", icon: "clock" },
      { title: "Administrar la cola", description: "Pausa o reanuda las descargas en el gestor.", icon: "settings" },
    ],
  },
  {
    id: "reminders", name: "Tareas programadas", category: "Automatización", icon: "clock", service: "Planificador de Artemis",
    description: "Programa avisos o acciones para una fecha, un plazo o una condición.",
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
    capabilities: [
      { title: "Buscar recuerdos", description: "Encuentra recuerdos de la conversación que coincidan con el tema.", icon: "search" },
      { title: "Guardar un recuerdo", description: "Conserva una preferencia, un dato o un acuerdo de la conversación.", icon: "brain" },
      { title: "Actualizar un recuerdo", description: "Corrige la información de un recuerdo existente.", icon: "edit" },
    ],
  },
  {
    id: "curiosity", name: "Curiosidad", category: "Integraciones", icon: "webhook", service: "Servicios autorizados",
    description: "Conecta fuentes externas de lectura para ampliar lo que Artemis puede consultar en una conversación.",
    capabilities: [
      { title: "Aprender una fuente", description: "Identifica qué consultas de lectura ofrece un servicio compatible.", icon: "brain" },
      { title: "Consultar información", description: "Recupera datos a través de las consultas registradas para la conversación.", icon: "search" },
      { title: "Gestionar fuentes", description: "Revisa y retira las conexiones que están disponibles en el chat.", icon: "settings" },
    ],
  },
  {
    id: "github", name: "GitHub", category: "Repositorios", icon: "tools", service: "GitHub",
    description: "Consulta repositorios y revisa la actividad de tus proyectos.",
    capabilities: [
      { title: "Explorar repositorios", description: "Encuentra los repositorios accesibles para la integración.", icon: "search" },
      { title: "Revisar cambios", description: "Consulta ramas y commits para seguir el historial del proyecto.", icon: "clock" },
      { title: "Seguir el trabajo", description: "Consulta incidencias y pull requests con sus enlaces.", icon: "check" },
    ],
  },
  {
    id: "codex", name: "Codex", category: "Desarrollo", icon: "tools", service: "Trabajador de Codex",
    description: "Analiza proyectos, responde preguntas sobre código e implementa herramientas para Artemis.",
    capabilities: [
      { title: "Investigar el proyecto", description: "Revisa el código y responde con el contexto de la tarea.", icon: "search" },
      { title: "Crear herramientas", description: "Implementa cambios de código y ejecuta las comprobaciones pertinentes.", icon: "tools" },
      { title: "Consultar resultados", description: "Revisa las tareas recientes, sus respuestas y los parches disponibles.", icon: "clock" },
    ],
  },
  {
    id: "antigravity", name: "Antigravity", category: "Desarrollo", icon: "bolt", service: "Google Antigravity",
    description: "Delega tareas de análisis y desarrollo en el proyecto y recibe los resultados en la conversación.",
    capabilities: [
      { title: "Analizar el proyecto", description: "Busca archivos y revisa el contexto técnico de una tarea.", icon: "search" },
      { title: "Implementar cambios", description: "Edita archivos y ejecuta las comprobaciones del proyecto.", icon: "edit" },
      { title: "Revisar el resultado", description: "Consulta el progreso y los cambios de las tareas recientes.", icon: "clock" },
    ],
  },
];

export const terraquake: Skill = {
  id: "terraquake", name: "TerraQuake", category: "Actividad sísmica", icon: "bolt", service: "Catálogo de TerraQuake",
  description: "Consulta sismos recientes o históricos y revisa su magnitud, profundidad y ubicación.",
  capabilities: [
    { title: "Consultar sismos recientes", description: "Revisa eventos por periodo o por rango de fechas.", icon: "clock" },
    { title: "Filtrar resultados", description: "Aplica un filtro de magnitud mínima o región italiana por consulta.", icon: "search" },
    { title: "Ver datos del sismo", description: "Consulta el lugar, la magnitud, la profundidad y la hora del evento.", icon: "skills" },
  ],
};
