import { useEffect, useState } from "react";
import { PageHeader as Header } from "./ui";
import { AntigravityConfiguration } from "./AntigravityConfiguration";
import { CodexConfiguration } from "./CodexConfiguration";
import { UsenetConfiguration } from "./UsenetConfiguration";
type Props = { apiFetch: (path: string, init?: RequestInit) => Promise<Response> };
type SkillCapability = { name: string; method: string; endpoint: string; risk: "READ" | "WRITE"; description: string; inputs: string; output: string };
type SkillDetail = { id: string; name: string; status: string; description: string; help: string; auth: string; availability: string; capabilities: SkillCapability[] };
type SkillConfiguration = { configured: boolean; base_url: string | null; credential_source: string | null; last_test: string | null };
const terraquake: SkillDetail = {
  id: "terraquake",
  name: "TerraQuake",
  status: "Actividad sísmica",
  description: "Consulta sismos y sus datos desde el chat.",
  help: "Pregunta «¿Cuáles son los últimos 3 sismos?» o usa «ayuda TerraQuake». Puedes filtrar por periodo, rango de fechas, magnitud mínima o región italiana. Usa un filtro por consulta.",
  auth: "Catálogo público · sin clave de API",
  availability: "Disponible en los agentes que tienen la habilidad asignada",
  capabilities: [
    { name: "Consultar sismos", method: "GET", endpoint: "TerraQuake", risk: "READ", description: "Consulta el catálogo público de sismos.", inputs: "filtro opcional · número de resultados", output: "lugar · magnitud · profundidad · fecha · ID" },
  ],
};

const skills: SkillDetail[] = [
  {
    id: "reminders",
    name: "Tareas programadas",
    status: "Planificador",
    description: "Envía un aviso o ejecuta una acción al llegar una fecha o cumplirse una condición.",
    help: "Di «En 10 minutos avísame de la reunión» o «Cuando termine el trabajo de Antigravity, avísame». Para revisar lo que espera el bot, di «Muéstrame mis tareas programadas».",
    auth: "Chat de origen · habilidades asignadas al bot",
    availability: "WhatsApp y Telegram",
    capabilities: [
      { name: "Programar una tarea", method: "CHAT", endpoint: "WhatsApp y Telegram", risk: "WRITE", description: "Guarda el disparador y el aviso o acción que se ejecutará.", inputs: "fecha, plazo o condición · acción o aviso", output: "ID de la tarea" },
      { name: "Listar tareas", method: "CHAT", endpoint: "WhatsApp y Telegram", risk: "READ", description: "Lista las tareas de la conversación.", inputs: "ninguno", output: "IDs y estados" },
      { name: "Cancelar tarea", method: "CHAT", endpoint: "WhatsApp y Telegram", risk: "WRITE", description: "Cancela una tarea pendiente de la conversación.", inputs: "ID de la tarea", output: "estado" },
    ],
  },
  { id: "github", name: "GitHub", status: "Repositorios y actividad", description: "Consulta tus repositorios, commits, ramas, issues y pull requests.", help: "Escribe ‘utiliza github’ y después ‘repos’, ‘commits dueño/repo’, ‘ramas dueño/repo’, ‘issues dueño/repo’ o ‘prs dueño/repo’. Añade ‘página 2’ para continuar.", auth: "GITHUB_TOKEN del entorno del servicio", availability: "Consultas de lectura · 10 registros por página", capabilities: [
    { name: "Consultar GitHub", method: "GET", endpoint: "https://api.github.com", risk: "READ", description: "Lista repositorios y actividad sin modificar datos.", inputs: "operación · dueño/repo · página", output: "títulos y enlaces" },
  ] },
  { id: "antigravity", name: "Antigravity", status: "Asistente con escritura", description: "Busca, revisa y modifica el proyecto real con Google Antigravity.", help: "Escribe ‘utiliza antigravity’ y describe la tarea. Puede ejecutar comandos y editar archivos sin confirmación adicional. Usa ‘estado’, ‘resultado <ID>’ y ‘salir’.", auth: "Sesión local autenticada de agy", availability: "En segundo plano · escritura y ejecución de comandos", capabilities: [
    { name: "Ejecutar tarea", method: "CHAT", endpoint: "WhatsApp", risk: "WRITE", description: "Busca, revisa, ejecuta comandos y modifica archivos del proyecto real.", inputs: "petición", output: "resultado por WhatsApp" },
  ] },
  { id: "codex", name: "Codex", status: "Asistente y desarrollo", description: "Conversa con Codex y pide nuevas herramientas para Artemis desde WhatsApp.", help: "Escribe ‘utiliza codex’, haz una pregunta o pide ‘crear herramienta <descripción>’. Recibirás la respuesta cuando termine. Usa ‘estado’ y ‘resultado <ID>’ para consultar tus peticiones. Puede ejecutar comandos y modificar archivos reales sin confirmación adicional.", auth: "Sesión local de Codex", availability: "Procesamiento en segundo plano · contexto por conversación", capabilities: [
    { name: "Ejecutar tarea con Codex", method: "CHAT", endpoint: "WhatsApp", risk: "WRITE", description: "Responde preguntas en español usando el contexto reciente de la conversación.", inputs: "pregunta", output: "respuesta por WhatsApp" },
    { name: "Crear herramienta", method: "CHAT", endpoint: "WhatsApp", risk: "WRITE", description: "Implementa código y pruebas directamente en el proyecto real.", inputs: "descripción de la herramienta", output: "resultado y cambios aplicados" },
  ] },
  { id: "tmdb", name: "TMDB", status: "Catálogo de solo lectura", description: "Tendencias, estrenos, próximos episodios, comparaciones y recomendaciones de películas y series.", help: "Escribe ‘utiliza tmdb’, o pregunta ‘qué películas de horror vienen’, ‘próximo capítulo de Severance’ o ‘similares a Alien’. Para guardar un título, usa la watchlist de Seerr con su tipo e ID de TMDB.", auth: "TMDB_RAT o TMDB_API · variables del servidor", availability: "Disponible para asignar cuando hay credenciales", capabilities: [
    { name: "Consultar catálogo", method: "GET", endpoint: "https://api.themoviedb.org/3", risk: "READ", description: "Busca por título, género o palabra clave y consulta estrenos, recomendaciones y episodios.", inputs: "título · género · año · región · palabra clave", output: "títulos · fechas · notas · enlaces a pósters" },
  ] },
  { id: "seerr", name: "Seerr", status: "API, películas y series", description: "Consulta pendientes y estados, solicita títulos y accede a la API de Seerr con confirmación de cambios.", help: "WhatsApp: activa con ‘utiliza seerr’. Escribe ‘busca <título>’ o ‘quiero pedir <título>’. Recibirás opciones; responde con su número y luego ‘confirmo’ para crear la solicitud. Consulta ‘ver títulos pendientes’ o ‘estado solicitud 42’. Para otros endpoints: ‘seerr api GET /api/v1/request/count’ o ‘seerr api POST /api/v1/request/42/approve’. Puedes añadir un cuerpo JSON; los cambios requieren ‘confirmo’.", auth: "Clave de API · almacenada de forma cifrada", availability: "Servicio externo · comprueba su conexión desde aquí", capabilities: [
    { name: "Buscar títulos", method: "GET", endpoint: "/api/v1/search", risk: "READ", description: "Encuentra películas y series antes de preparar una solicitud.", inputs: "búsqueda", output: "título · año · tipo · ID de TMDB" },
    { name: "Ver detalles", method: "GET", endpoint: "/api/v1/movie|tv/{tmdb_id}", risk: "READ", description: "Consulta los detalles del título antes de solicitarlo.", inputs: "tipo · ID de TMDB", output: "ficha del título" },
    { name: "Solicitar título", method: "POST", endpoint: "/api/v1/request", risk: "WRITE", description: "Solicita el título elegido después de tu confirmación en el chat.", inputs: "título · solicitante · perfil · temporadas", output: "ID de solicitud · estado" },
    { name: "Ver pendientes", method: "GET", endpoint: "/api/v1/request?filter=unavailable", risk: "READ", description: "Lista solicitudes pendientes de aprobación o disponibilidad, con paginación.", inputs: "página", output: "título · estado · ID" },
    { name: "API de Seerr", method: "GET / POST / PUT / PATCH / DELETE", endpoint: "/api/v1/*", risk: "WRITE", description: "Acceso a endpoints JSON con los permisos de la clave configurada. Las mutaciones requieren confirmación.", inputs: "método · ruta · JSON opcional", output: "respuesta JSON con credenciales ocultas" },
    { name: "Consultar solicitud", method: "GET", endpoint: "/api/v1/request/{request_id}", risk: "READ", description: "Consulta el estado de una solicitud existente.", inputs: "request_id", output: "estado de la solicitud" },
  ] },
  { id: "karakeep", name: "Karakeep", status: "Marcadores y enlaces", description: "Busca marcadores guardados en Karakeep y recupera sus enlaces por WhatsApp. Guardar enlaces requiere confirmación.", help: "WhatsApp: activa con ‘utiliza karakeep’ y di ‘busca docker’. También puedes escribir ‘busca docker en mis marcadores’ o ‘busca en karakeep recetas’ para recibir hasta 5 resultados con enlaces. Para guardar, escribe ‘guarda https://ejemplo.com’ y después ‘confirmo’.", auth: "Clave de API · almacenada de forma cifrada", availability: "Tu biblioteca personal de enlaces", capabilities: [
    { name: "Buscar marcadores", method: "GET", endpoint: "/api/v1/bookmarks/search", risk: "READ", description: "Busca marcadores existentes y devuelve títulos, enlaces y extractos por WhatsApp.", inputs: "búsqueda", output: "hasta 5 marcadores · título · URL · extracto" },
    { name: "Comprobar conexión", method: "GET", endpoint: "/api/v1/lists", risk: "READ", description: "Comprueba el acceso a tu biblioteca sin modificarla.", inputs: "ninguno", output: "resultado de conexión" },
    { name: "Guardar enlace", method: "POST", endpoint: "/api/v1/bookmarks", risk: "WRITE", description: "Guarda el enlace después de tu confirmación en el chat.", inputs: "URL · título opcional", output: "ID del marcador · URL" },
  ] },
  { id: "usenet", name: "Usenet", status: "Buscador y gestor de descargas", description: "Busca títulos con NZBPlanet y gestiona descargas con NZBGet. Las operaciones que cambian la cola requieren confirmación.", help: "Activa con ‘utiliza usenet’. Escribe ‘busca Rocky en movies’ para ver hasta 10 opciones, ‘detalles 2’ para ampliar y ‘baja el 2’ para elegir. Confirma con ‘confirmo’. Consulta ‘qué está bajando’, ‘estado de descarga’ o ‘historial de descargas’. También puedes decir ‘pausa las descargas’, ‘reanuda las descargas’ o ‘cancelar’ para rechazar una operación pendiente.", auth: "clave de API del buscador y usuario/contraseña del gestor · cifrados", availability: "Disponible para asignar después de configurar las dos conexiones", capabilities: [
    { name: "Buscar", method: "GET", endpoint: "Buscador", risk: "READ", description: "Busca hasta 10 títulos con filtro por categoría.", inputs: "título · categoría opcional", output: "opciones numeradas · tamaño · categoría" },
    { name: "Ver detalles", method: "GET", endpoint: "Buscador", risk: "READ", description: "Amplía una opción de la última búsqueda.", inputs: "número del resultado", output: "título · tamaño · categoría · fecha" },
    { name: "Bajar", method: "POST", endpoint: "Gestor de descargas", risk: "WRITE", description: "Transfiere la opción seleccionada al gestor tras confirmarla.", inputs: "resultado seleccionado", output: "ID de descarga" },
    { name: "Qué está bajando", method: "POST", endpoint: "Gestor de descargas", risk: "READ", description: "Lista la cola y el progreso de cada descarga.", inputs: "ninguno", output: "título · estado · porcentaje · pendiente" },
    { name: "Estado de descarga", method: "POST", endpoint: "Gestor de descargas", risk: "READ", description: "Consulta el estado general.", inputs: "ninguno", output: "velocidad · espacio libre · pendiente · pausa" },
    { name: "Historial", method: "POST", endpoint: "Gestor de descargas", risk: "READ", description: "Muestra las últimas 10 descargas y su resultado.", inputs: "ninguno", output: "título · ID · resultado" },
    { name: "Pausar", method: "POST", endpoint: "Gestor de descargas", risk: "WRITE", description: "Pausa todas las descargas después de confirmar.", inputs: "confirmación", output: "resultado" },
    { name: "Reanudar", method: "POST", endpoint: "Gestor de descargas", risk: "WRITE", description: "Reanuda todas las descargas después de confirmar.", inputs: "confirmación", output: "resultado" },
  ] },
];
type SkillPresentation = { name: string; description: string };
export function Skills({ apiFetch }: Props) {
  const [presentations, setPresentations] = useState<Record<string, SkillPresentation>>({});
  const [displayName, setDisplayName] = useState("");
  const [summary, setSummary] = useState("");
  const [presentationStatus, setPresentationStatus] = useState("");
  useEffect(() => { void apiFetch("/api/v1/skills/presentations").then(async response => {
    if (response.ok) setPresentations(await response.json());
  }).catch(() => setPresentationStatus("No se pudo cargar la presentación.")); }, []);
  const [terraquakeAssigned, setTerraquakeAssigned] = useState(false);
  useEffect(() => {
    let active = true;
    for (const channel of ["whatsapp", "telegram"]) {
      void (async () => {
        const status = await apiFetch(`/api/v1/channels/${channel}`);
        if (!status.ok) return;
        const { configured, agent_name } = await status.json() as { configured: boolean; agent_name: string | null };
        if (!active || !configured || !agent_name) return;
        const binding = await apiFetch(`/api/v1/agents/${channel}/${encodeURIComponent(agent_name)}/skills`);
        if (!binding.ok) return;
        const { capabilities } = await binding.json() as { capabilities: string[] };
        if (active && capabilities.includes("terraquake.earthquakes")) setTerraquakeAssigned(true);
      })().catch(() => undefined);
    }
    return () => { active = false; };
  }, [apiFetch]);
  const visibleSkills = terraquakeAssigned ? [...skills, terraquake] : skills;
  const [selectedId, setSelectedId] = useState("seerr");
  const [configuration, setConfiguration] = useState<SkillConfiguration | null>(null);
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const selected = visibleSkills.find(skill => skill.id === selectedId) ?? skills[0];
  useEffect(() => {
    setDisplayName(presentations[selectedId]?.name ?? selected.name);
    setSummary(presentations[selectedId]?.description ?? "");
  }, [selectedId, presentations]);
  const savePresentation = async () => {
    try {
      const response = await apiFetch(`/api/v1/skills/${selectedId}/presentation`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: displayName, description: summary }),
      });
      if (!response.ok) { setPresentationStatus("No se pudo guardar. Revisa los campos y la conexión."); return; }
      const value = await response.json() as SkillPresentation;
      setPresentations(previous => ({ ...previous, [selectedId]: value }));
      setPresentationStatus("Presentación guardada.");
    } catch { setPresentationStatus("No se pudo guardar la presentación."); }
  };
  const loadConfiguration = (skillId = selectedId) => void apiFetch(`/api/v1/skills/${skillId}/configuration`).then(async response => {
    if (!response.ok) return;
    const body = await response.json() as SkillConfiguration;
    setConfiguration(body); setBaseUrl(body.base_url ?? "");
  }).catch(() => undefined);
  const needsConnection = selectedId !== terraquake.id && selectedId !== "reminders";
  useEffect(() => { setConfiguration(null); setBaseUrl(""); setApiKey(""); if (needsConnection) loadConfiguration(selectedId); }, [selectedId]);
  const saveConfiguration = () => {
    if (!baseUrl.trim() || !apiKey.trim()) return;
    void apiFetch(`/api/v1/skills/${selected.id}/configuration`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ base_url: baseUrl.trim(), api_key: apiKey.trim() }) })
      .then(async response => { if (response.ok) { setConfiguration(await response.json() as SkillConfiguration); setApiKey(""); } });
  };
  const testConnection = () => void apiFetch(`/api/v1/skills/${selected.id}/configuration/test`, { method: "POST" }).then(async response => { if (response.ok) setConfiguration(await response.json() as SkillConfiguration); });
  const skillName = selected.id === "seerr" ? "Seerr" : "Karakeep";
  const urlPlaceholder = selected.id === "seerr" ? "http://seerr:5055" : "http://karakeep:3000";
  return <><Header title="Habilidades" description="Configura las integraciones y consulta las operaciones disponibles."/>
    <section className="panel skill-inspector" aria-labelledby="meta-skills">
      <h2 id="meta-skills">Meta Habilidades</h2>
      <h3>Curiosidad</h3>
      <p>Artemis aprende a consultar una API de lectura desde WhatsApp cuando Curiosidad está asignada al agente.</p>
      <p>Escribe <code>Aprende esta API URL_OPENAPI_JSON</code>. Artemis te indica qué consultas están disponibles en esa conversación.</p>
    </section><section className="skill-canvas"><div className="flowbar"><strong>Elige una habilidad</strong><span>Conexiones personales</span></div><div className="skill-nodes">{visibleSkills.map(skill => <button key={skill.id} onClick={() => setSelectedId(skill.id)} aria-pressed={selected.id === skill.id} className={selected.id === skill.id ? "skill-node selected" : "skill-node"}><strong>{presentations[skill.id]?.name ?? skill.name}</strong><small>{skill.capabilities.length} operaciones · {skill.status}</small></button>)}</div><div className="skill-inspector"><label>HABILIDAD SELECCIONADA</label><div className="skill-head"><div><h3>{presentations[selected.id]?.name ?? selected.name}</h3><p>{selected.description}</p></div><em>{selected.status}</em></div>{selected.id === "github" ? <section className="skill-config"><strong>Conexión GitHub</strong><p>{configuration?.configured ? "GITHUB_TOKEN configurado en el servicio." : "Falta GITHUB_TOKEN en el entorno del servicio."}</p></section> : selected.id === "antigravity" ? <AntigravityConfiguration apiFetch={apiFetch}/> : selected.id === "codex" ? <CodexConfiguration apiFetch={apiFetch}/> : selected.id === "usenet" ? <UsenetConfiguration apiFetch={apiFetch}/> : !needsConnection ? null : <section className="skill-config"><div><strong>Conexión al servicio</strong><span>{configuration?.configured ? `Configurado desde ${configuration.credential_source === "environment" ? "el entorno" : "este panel"}` : "Sin configurar"}</span></div><label>URL DE {skillName.toUpperCase()}<input aria-label={`URL de ${skillName}`} value={baseUrl} placeholder={urlPlaceholder} onChange={event => setBaseUrl(event.target.value)} /></label><label>CLAVE DE API<input aria-label={`${skillName} clave de API`} type="password" value={apiKey} placeholder={configuration?.configured ? "Guardada; escribe otra solo para sustituirla" : `Introduce la clave de API de ${skillName}`} onChange={event => setApiKey(event.target.value)} /></label><div className="config-actions"><button className="primary" onClick={saveConfiguration}>Guardar conexión</button><button onClick={testConnection}>Probar conexión</button></div>{configuration?.last_test && <p role="status">{configuration.last_test}</p>}</section>}<section className="skill-config"><div><strong>Presentación en la ayuda</strong><span>Nombre y descripción del listado general</span></div><label>Nombre<input aria-label="Nombre de la habilidad" maxLength={80} value={displayName} onChange={event => setDisplayName(event.target.value)} /></label><label>Descripción breve<input aria-label="Descripción breve de la habilidad" maxLength={240} value={summary} onChange={event => setSummary(event.target.value)} /></label><button className="primary" disabled={!displayName.trim() || !summary.trim()} onClick={savePresentation}>Guardar presentación</button><p role="status">{presentationStatus}</p></section><section className="skill-config"><strong>Herramientas compartidas</strong><p>Notificaciones · envío de avisos al destino configurado en Herramientas.</p></section><section className="skill-config"><div><strong>Cómo usarla</strong><span>Disponible con ayuda HABILIDAD</span></div><p>{selected.help}</p></section><div className="skill-meta"><span>ACCESO · {selected.auth}</span><span>{selected.availability}</span></div><details className="capability-contracts"><summary>Ver operaciones disponibles <span>{selected.capabilities.length}</span></summary><div className="capabilities">{selected.capabilities.map(capability => <article key={capability.name}><div className="capability-title"><strong>{capability.name}</strong><code>{capability.method} {capability.endpoint}</code><em className={capability.risk === "WRITE" ? "write" : "read"}>{capability.risk === "WRITE" ? "Modifica datos" : "Consulta"}</em></div><p>{capability.description}</p><dl><div><dt>ENTRADA</dt><dd>{capability.inputs}</dd></div><div><dt>RESULTADO</dt><dd>{capability.output}</dd></div></dl></article>)}</div></details></div></section><p className="hint">Las consultas se ejecutan directamente. Codex y Antigravity ejecutan las tareas solicitadas con permisos de escritura; las demás habilidades conservan sus confirmaciones.</p></>;
}
