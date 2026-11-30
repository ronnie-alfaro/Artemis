import { AccountSignIn, type AccountIdentity } from "./AccountSignIn";
import { ChannelConfiguration } from "./ChannelConfiguration";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Agents, type AgentChannel } from "./Agents";
import { Persona } from "./Persona";
import { Skills } from "./Skills";
import { ContextBuilder } from "./ContextBuilder";
import { Brain } from "./Brain";
import { Tools } from "./Tools";
import { Overview } from "./Overview";
import { Olympus } from "./Olympus";
import { OlympusTaskViewer } from "./OlympusTaskViewer";
import { ManagedAgents } from "./ManagedAgents";
import { Webhooks } from "./Webhooks";
import { ArtemisMascot } from "./pixel/ArtemisMascot";
import { apiFetch } from "./api";
import { Icon, PageHeader, StatusTag, type IconName } from "./ui";
import "./styles.css";
import "./skills.css";
import "./pixel/theme.css";

type View = "Overview" | "Agents" | "Persona" | "Skills" | "Tools" | "Channels" | "Settings" | "Brain" | "ContextBuilder" | "Olympus" | "OlympusTasks" | "Webhooks";
type ToolId = "notifications" | "webhooks" | "reminders";
type Route = { view: View; tool?: ToolId; channel?: AgentChannel; agentId?: string };
type Preferences = { theme: "dark" | "light"; motion: "full" | "reduced"; density: "comfortable" | "compact" };
type NavigationItem = { id: View; label: string; icon: IconName; path: string; description: string };
const navigation: NavigationItem[] = [
  { id: "Overview", label: "Inicio", icon: "home", path: "inicio", description: "Tus herramientas, de un vistazo" },
  { id: "Agents", label: "Agentes", icon: "agents", path: "agentes", description: "Conversaciones y habilidades asignadas" },
  { id: "Persona", label: "PERSONA", icon: "edit", path: "persona", description: "Personalidad de tus agentes" },
  { id: "Skills", label: "Habilidades", icon: "skills", path: "habilidades", description: "Seerr, Karakeep, Usenet, Codex y Antigravity" },
  { id: "Tools", label: "Herramientas", icon: "tools", path: "herramientas", description: "Notificaciones, webhooks y recordatorios" },
  { id: "Brain", label: "Cerebro", icon: "brain", path: "cerebro", description: "Memoria vectorial, herramientas nativas y minions" },
  { id: "ContextBuilder", label: "Context Builder", icon: "brain", path: "context-builder", description: "Presupuestos y simulación del contexto" },
  { id: "Channels", label: "Canales", icon: "channels", path: "canales", description: "Tus conexiones con WhatsApp y Telegram" },
  { id: "Settings", label: "Ajustes", icon: "settings", path: "ajustes", description: "Haz que este espacio sea tuyo" },
];
const olympusUsers: NavigationItem = {
  id: "Olympus", label: "Usuarios", icon: "agents", path: "usuarios", description: "Directorio y sesiones",
};
const webhooksNavigation: NavigationItem = {
  id: "Webhooks", label: "Webhooks", icon: "webhook", path: "webhooks", description: "Eventos entrantes",
};

const userNavigation = [...navigation, webhooksNavigation].filter(item =>
  ["Overview", "Agents", "Persona", "Channels", "Tools", "Settings", "Webhooks"].includes(item.id),
).map(item => item.id === "Channels" ? { ...item, label: "Conexiones" }
  : item.id === "Tools" ? { ...item, label: "Recordatorios" } : item);
const adminNavigation = [
  olympusUsers,
  { id: "OlympusTasks", label: "Tareas", icon: "tools", path: "tareas", description: "Colas y seguimiento de errores" } satisfies NavigationItem,
  ...navigation.filter(item => ["Skills", "Brain", "ContextBuilder"].includes(item.id)),
];

function isAdminView(route: Route) {
  return adminNavigation.some(item => item.id === route.view);
}

function readRoute(): Route {
  const [path, detail] = window.location.hash.replace(/^#\/?/, "").split("/");
  if (window.location.pathname.replace(/\/$/, "") === "/olympus") {
    if (path === "webhooks") return { view: "Webhooks" };
    if (path === "persona") return { view: "Persona" };
    const section = adminNavigation.find(item => item.path === path);
    return { view: section?.id ?? "Olympus" };
  }
  if (path === "webhooks") return { view: "Webhooks" };
  if (path === "curiosidad") return { view: "Skills" };
  const match = navigation.find(item => item.path === path);
  const view = match?.id ?? "Overview";
  if (view === "Tools" && (detail === "notifications" || detail === "webhooks" || detail === "reminders")) {
    return { view, tool: detail };
  }
  if (view === "Agents" && (detail === "whatsapp" || detail === "telegram")) return { view, channel: detail };
  if (view === "Agents" && detail) return { view, agentId: detail };
  return { view };
}
function readPreferences(): Preferences {
  try {
    const saved = JSON.parse(localStorage.getItem("artemis_preferences") ?? "{}");
    return { theme: saved.themeRevision === 2 && saved.theme === "dark" ? "dark" : "light", motion: saved.motion === "reduced" ? "reduced" : "full", density: saved.density === "compact" ? "compact" : "comfortable" };
  } catch { return { theme: "light", motion: "full", density: "comfortable" }; }
}
function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => { const timer = window.setInterval(() => setNow(new Date()), 1000); return () => window.clearInterval(timer); }, []);
  return <time className="live-clock" dateTime={now.toISOString()}><span>{now.toLocaleDateString("es-ES", { day: "numeric", month: "short" })}</span>{now.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time>;
}
function ChannelCard({ onAgents, provider }: { onAgents: (channel: AgentChannel) => void; provider: AgentChannel }) {
  const label = provider === "telegram" ? "Telegram" : "WhatsApp";
  const [revision, setRevision] = useState(0);
  const [channel, setChannel] = useState<{ configured: boolean; running: boolean; agent_name: string | null; last_error: string | null } | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => { let active = true; void apiFetch(`/api/v1/channels/${provider}`).then(async response => { if (!response.ok) throw new Error("status"); const value = await response.json(); if (active) setChannel(value); }).catch(() => { if (active) setError(true); }); return () => { active = false; }; }, [provider, revision]);

  return <section className="panel channel-card">
    <div className="channel-heading">
      <div className="channel-emblem"><img src={`/channels/${provider}.svg`} alt="" width={48} height={48}/></div>
      <div>
        <h2>{label}</h2>
        <StatusTag tone={channel?.running ? "good" : "neutral"}>
          {error ? "Sin verificar" : !channel ? "Consultando…" : channel.running ? "En marcha" : channel.configured ? "Iniciando" : "Sin configurar"}
        </StatusTag>
      </div>
    </div>
    <div className="channel-copy">
      <p>{provider === "telegram" ? "Conecta tu bot y conversa con las habilidades de Artemis en un chat privado." : "Tu acceso directo a las habilidades, las notificaciones y los recordatorios de Artemis."}</p>
      <div className="channel-facts">
        <div><span>AGENTE</span><strong>{channel?.agent_name ?? "Sin asignar"}</strong></div>
        <div><span>CONVERSACIÓN</span><strong>{channel?.configured ? "Personal" : "Pendiente de configuración"}</strong></div>
      </div>
      {error && <p role="alert">No se pudo comprobar el canal. Inténtalo de nuevo más tarde.</p>}
    </div>
    <div className="channel-actions">
      <ChannelConfiguration provider={provider} onApplied={() => setRevision(value => value + 1)}/>
      <button className="primary" onClick={() => onAgents(provider)}>Configurar agente de {label}<Icon name="arrow" size={16}/></button>
    </div>
  </section>;
}
function Channels({ onAgents }: { onAgents: (channel: AgentChannel) => void }) {
  return <>
    <PageHeader eyebrow="CANALES DE CONVERSACIÓN" title="Canales" description="Gestiona las conexiones de WhatsApp y Telegram."/>
    <div className="channel-grid">
      <ChannelCard provider="whatsapp" onAgents={onAgents}/>
      <ChannelCard provider="telegram" onAgents={onAgents}/>
    </div>
  </>;
}

function Settings({ preferences, onChange }: { preferences: Preferences; onChange: (value: Preferences) => void }) {
  const update = (value: Partial<Preferences>) => onChange({ ...preferences, ...value });
  return <><PageHeader eyebrow="ESTE ESPACIO ES TUYO" title="Ajustes" description="Elige cómo se ve y cómo se mueve tu central de mando."/><div className="settings-grid"><section className="panel"><span className="settings-icon"><Icon name="moon"/></span><h3>Apariencia</h3><p>De madrugada o a plena luz. Elige tu ambiente.</p><div className="preference-options"><button aria-pressed={preferences.theme === "dark"} onClick={() => update({ theme: "dark" })}><Icon name="moon"/>Tema oscuro</button><button aria-pressed={preferences.theme === "light"} onClick={() => update({ theme: "light" })}><Icon name="sun"/>Tema claro</button></div></section><section className="panel"><span className="settings-icon"><Icon name="bolt"/></span><h3>Movimiento</h3><p>Animaciones con personalidad, a tu ritmo. También respetamos las preferencias de tu dispositivo.</p><div className="preference-options"><button aria-pressed={preferences.motion === "full"} onClick={() => update({ motion: "full" })}>Animaciones completas</button><button aria-pressed={preferences.motion === "reduced"} onClick={() => update({ motion: "reduced" })}>Menos movimiento</button></div></section><section className="panel"><span className="settings-icon"><Icon name="home"/></span><h3>Densidad</h3><p>Más aire o más información en el mismo espacio.</p><div className="preference-options"><button aria-pressed={preferences.density === "comfortable"} onClick={() => update({ density: "comfortable" })}>Cómoda</button><button aria-pressed={preferences.density === "compact"} onClick={() => update({ density: "compact" })}>Compacta</button></div></section><section className="panel personal-note"><Icon name="check"/><h3>Tu panel, tus preferencias</h3><p>Estos ajustes se guardan en este navegador. Tus conexiones, mensajes y recordatorios siguen en tu servidor.</p><div className="key-hint"><kbd>Ctrl</kbd><span>+</span><kbd>K</kbd><span>para moverte por Artemis</span></div></section></div></>;
}
function CommandPalette({ close, navigate, menu, legacy }: {
  close: () => void; navigate: (view: View, tool?: ToolId) => void;
  menu: NavigationItem[]; legacy: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const destinations = [...menu.map(item => ({ ...item, view: item.id, tool: undefined })), ...(legacy ? [
    { id: "reminders", label: "Recordatorios", description: "Un mensaje y su disparador", icon: "clock" as IconName, view: "Tools" as View, tool: "reminders" as ToolId },
    { id: "notifications", label: "Notificaciones", description: "Envía un aviso directamente", icon: "bell" as IconName, view: "Tools" as View, tool: "notifications" as ToolId },
    { id: "webhooks", label: "Webhooks", description: "Eventos de tus aplicaciones", icon: "webhook" as IconName, view: "Tools" as View, tool: "webhooks" as ToolId }] : [])];
  const fold = (value: string) => value.toLocaleLowerCase("es").normalize("NFD").replace(/\p{Diacritic}/gu, "");
  const search = fold(query.trim());
  const score = (label: string) => fold(label) === search ? 0 : fold(label).startsWith(search) ? 1 : fold(label).includes(search) ? 2 : 3;
  const results = destinations.filter(item => fold(`${item.label} ${item.description}`).includes(search)).sort((a, b) => score(a.label) - score(b.label));
  useEffect(() => { if (dialog.current?.showModal) dialog.current.showModal(); else dialog.current?.setAttribute("open", ""); input.current?.focus(); }, []);
  const open = (item: typeof results[number]) => { navigate(item.view, item.tool); close(); };
  return <dialog ref={dialog} className="command-palette" aria-label="Buscar en Artemis" onCancel={event => { event.preventDefault(); close(); }} onClick={event => { if (event.target === dialog.current) close(); }}><div className="command-search"><Icon name="search"/><input ref={input} aria-label="Buscar sección o herramienta" placeholder="¿A dónde vamos?" value={query} onChange={event => setQuery(event.target.value)} onKeyDown={event => { if (event.key === "Enter" && results[0]) open(results[0]); }}/><button aria-label="Cerrar búsqueda" onClick={close}><kbd>Esc</kbd></button></div><p className="command-caption">ENCUENTRA TUS HERRAMIENTAS</p><div className="command-results">{results.map(item => <button key={item.id} onClick={() => open(item)}><span><Icon name={item.icon}/></span><div><strong>{item.label}</strong><small>{item.description}</small></div><Icon name="arrow" size={16}/></button>)}{!results.length && <p>No encontré esa sección. Prueba con otro nombre.</p>}</div></dialog>;
}
function SignIn({ onAuthenticated }: { onAuthenticated: () => void }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true); setError("");
    try { const response = await fetch("/api/v1/channels/whatsapp", { headers: { Authorization: `Bearer ${token.trim()}` } }); if (!response.ok) throw new Error("auth"); sessionStorage.setItem("artemis_admin_token", token.trim()); onAuthenticated(); }
    catch { setError("No se pudo iniciar sesión. Comprueba tu clave y la conexión."); }
    finally { setBusy(false); }
  };
  return <main className="sign-in"><div className="login-glow"/><section className="panel"><div className="login-brand"><img src="/images/arty_final.png" alt=""/><span>ARTEMIS</span></div><p className="eyebrow">TUS HERRAMIENTAS, EN UN SOLO LUGAR</p><h1>Bienvenido<br/>a tu panel.</h1><p>Introduce tu clave de acceso para entrar al panel.</p><form onSubmit={event => { event.preventDefault(); void submit(); }}><label>Clave de acceso<input aria-label="Clave de acceso" type="password" required value={token} autoComplete="current-password" onChange={event => setToken(event.target.value)}/></label><button className="primary" disabled={busy || !token.trim()} type="submit">{busy ? "Entrando…" : "Entrar a Artemis"}<Icon name="arrow" size={18}/></button></form>{error && <p role="alert">{error}</p>}</section></main>;
}
export function App() {
  const [route, setRoute] = useState<Route>(readRoute);
  const [preferences, setPreferences] = useState<Preferences>(readPreferences);
  const [authRequired, setAuthRequired] = useState(false);
  const [authChecked, setAuthChecked] = useState(false);
  const [authUnavailable, setAuthUnavailable] = useState(false);
  const [accountLogin, setAccountLogin] = useState(false);
  const [identity, setIdentity] = useState<AccountIdentity | null>(null);
  const [logoutError, setLogoutError] = useState(false);
  const [authenticated, setAuthenticated] = useState(Boolean(sessionStorage.getItem("artemis_admin_token")));
  const [searchOpen, setSearchOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [health, setHealth] = useState<"checking" | "online" | "offline">("checking");
  useEffect(() => {
    void fetch("/api/v1/auth/status").then(async response => {
      if (!response.ok) throw new Error("auth status");
      const status = await response.json();
      setAuthRequired(status.authentication_required);
      setAccountLogin(status.account_login === true);
      setIdentity(status.user ?? null);
      if (status.account_login) sessionStorage.removeItem("artemis_admin_token");
    }).catch(() => setAuthUnavailable(true)).finally(() => setAuthChecked(true));
  }, []);
  useEffect(() => {
    if (!accountLogin) return;
    const expired = () => setIdentity(null);
    window.addEventListener("artemis-session-expired", expired);
    return () => window.removeEventListener("artemis-session-expired", expired);
  }, [accountLogin]);
  const logout = async () => {
    setLogoutError(false);
    try {
      const response = await fetch("/api/v1/auth/logout", { method: "POST" });
      if (!response.ok) throw new Error("logout");
      setIdentity(null);
    } catch {
      setLogoutError(true);
    }
  };
  useEffect(() => { let active = true; const check = async () => { try { const response = await fetch("/api/v1/health"); if (active) setHealth(response.ok ? "online" : "offline"); } catch { if (active) setHealth("offline"); } }; void check(); const timer = window.setInterval(() => { void check(); }, 20000); return () => { active = false; window.clearInterval(timer); }; }, []);
  useEffect(() => { document.documentElement.dataset.theme = preferences.theme; document.documentElement.dataset.motion = preferences.motion; document.documentElement.dataset.density = preferences.density; localStorage.setItem("artemis_preferences", JSON.stringify({ ...preferences, themeRevision: 2 })); }, [preferences]);
  useEffect(() => { const handler = (event: KeyboardEvent) => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); setSearchOpen(value => !value); } if (event.key === "Escape") setSearchOpen(false); }; window.addEventListener("keydown", handler); return () => window.removeEventListener("keydown", handler); }, []);
  useEffect(() => {
    const handler = () => setRoute(readRoute());
    window.addEventListener("hashchange", handler);
    window.addEventListener("popstate", handler);
    return () => {
      window.removeEventListener("hashchange", handler);
      window.removeEventListener("popstate", handler);
    };
  }, []);
  const navigate = (view: View, detail?: string) => {
    const admin = view === "Olympus" || view === "OlympusTasks" || (accountLogin && isAdminView({ view }));
    const section = (admin ? adminNavigation : [...navigation, webhooksNavigation])
      .find(item => item.id === view)!;
    const path = view === "Olympus" ? "" : `#/${section.path}${detail ? `/${encodeURIComponent(detail)}` : ""}`;
    const base = admin ? "/olympus" : "/";
    if (window.location.pathname === base) window.history.replaceState(null, "", base + path);
    else window.history.pushState(null, "", base + path);
    setRoute(readRoute());
    setSearchOpen(false);
  };
  if (!authChecked) return <main className="boot-screen"><img src="/images/arty_final.png" alt="Artemis"/><p>Conectando tus herramientas…</p></main>;
  if (authUnavailable) return <main className="boot-screen"><p>No se pudo comprobar el acceso a Artemis.</p><button onClick={() => window.location.reload()}>Reintentar</button></main>;
  if (accountLogin && !identity) return <AccountSignIn onAuthenticated={setIdentity}/>;
  if (authRequired && !accountLogin && !authenticated) return <SignIn onAuthenticated={() => setAuthenticated(true)}/>;
  const inOlympus = route.view === "Olympus" || route.view === "OlympusTasks" || (accountLogin && isAdminView(route));
  const isAdmin = identity?.role === "admin";
  if (inOlympus && !isAdmin) {
    return <main className="boot-screen"><p>Olympus requiere una sesión de administrador.</p>
      <a href="/">Volver a Artemis</a></main>;
  }
  const mainMenu = accountLogin || isAdmin ? userNavigation : navigation;
  const adminMenu = isAdmin ? adminNavigation : [];
  const menu = [...mainMenu, ...adminMenu];
  const view = accountLogin && route.view === "Tools" && route.tool === "webhooks"
    ? "Webhooks" : route.view;
  const selected = menu.find(item => item.id === view) ?? webhooksNavigation;
  const navButton = (item: NavigationItem) => <button key={item.id} onClick={() => navigate(item.id)}
    className={view === item.id ? "active" : ""} aria-current={view === item.id ? "page" : undefined}
    aria-label={item.label} title={item.label}>
    <Icon name={item.icon}/><span>{item.label}</span>{view === item.id && <i className="nav-beam"/>}
  </button>;
  const pages: Record<View, ReactNode> = {
    Olympus: <Olympus/>,
    OlympusTasks: <OlympusTaskViewer/>,
    Overview: accountLogin ? <><PageHeader eyebrow="MI ESPACIO" title="Inicio"/>
      <div className="settings-grid">{userNavigation.filter(item => item.id !== "Overview").map(item =>
        <button className="panel" key={item.id} onClick={() => navigate(item.id)}><Icon name={item.icon}/>{item.label}</button>,
      )}</div></> : <Overview navigate={navigate}/>,
    Agents: accountLogin ? <ManagedAgents agentId={route.agentId} channel={route.channel}
      onSelectAgent={id => navigate("Agents", id)} onConnections={() => navigate("Channels")}/>
      : <Agents apiFetch={apiFetch} channel={route.channel ?? "whatsapp"} onChannelChange={channel => navigate("Agents", channel)}/>,
    Skills: <Skills apiFetch={apiFetch}/>,
    Webhooks: <Webhooks apiFetch={apiFetch} onOpenNotifications={() => navigate("Tools", "notifications")}/>,
    Tools: <Tools apiFetch={apiFetch} allowWebhooks={!accountLogin}
        activeTool={route.tool ?? (accountLogin ? "reminders" : "notifications")}
        onSelectTool={tool => navigate("Tools", tool)}/>,
    Persona: accountLogin ? <ManagedAgents mode="persona"/> : <Persona/>,
    Brain: <Brain/>,
    ContextBuilder: <ContextBuilder/>,
    Channels: <Channels onAgents={channel => navigate("Agents", channel)}/>, Settings: <Settings preferences={preferences} onChange={setPreferences}/>,
  };
  return <main className={`app-shell ${collapsed ? "sidebar-collapsed" : ""}`}><ArtemisMascot reduced={preferences.motion === "reduced"}/><a href="#contenido" className="skip-link" onClick={event => { event.preventDefault(); document.getElementById("contenido")?.focus(); }}>Ir al contenido</a><aside className="sidebar"><button className="brand" onClick={() => navigate("Overview")} aria-label="Artemis, ir al inicio"><img src="/images/arty_final.png" alt=""/><span>ARTEMIS<small>Mi espacio</small></span><span className="brand-spark">✦</span></button><span className="nav-caption">EXPLORAR</span><nav aria-label="Navegación principal">
    {mainMenu.map(navButton)}
    {adminMenu.length > 0 && <div className="sidebar-admin" role="group" aria-label="Olympus">
      <div className="sidebar-admin-title"><Icon name="settings" size={13}/><span>Olympus</span></div>
      {adminMenu.map(navButton)}
    </div>}
  </nav><div className="sidebar-footer"><span className={`connection-dot ${health}`}/><div><strong>{health === "online" ? "Servidor conectado" : health === "offline" ? "Servidor sin respuesta" : "Comprobando servidor"}</strong><small>Tu servidor, tus reglas.</small></div></div></aside><section className="app-main"><div className="topbar"><div className="topbar-breadcrumb"><button aria-label={collapsed ? "Expandir menú" : "Contraer menú"} className="icon-button collapse-button" onClick={() => setCollapsed(value => !value)}><Icon name="menu" size={19}/></button><span>{inOlympus ? "Olympus" : "Mi espacio"}</span><b>/</b><strong>{selected.label}</strong></div><div className="topbar-actions">{identity && <><span>{identity.username} · {isAdmin ? "Administrador" : "Usuario"}</span><button onClick={() => void logout()}>Cerrar sesión</button>{logoutError && <span role="alert">No se pudo cerrar la sesión.</span>}</>}<button className="search-trigger" aria-label="Buscar en la consola" onClick={() => setSearchOpen(true)}><Icon name="search" size={16}/><span>Buscar algo…</span><kbd>Ctrl K</kbd></button><Clock/><button className="icon-button" aria-label={preferences.theme === "dark" ? "Activar tema claro" : "Activar tema oscuro"} onClick={() => setPreferences(value => ({ ...value, theme: value.theme === "dark" ? "light" : "dark" }))}><Icon name={preferences.theme === "dark" ? "sun" : "moon"} size={19}/></button></div></div><div className="workspace" id="contenido" tabIndex={-1}><div className="view-stage" key={view}>{pages[view]}</div><footer className="workspace-footer"><span>ARTEMIS <b>✦</b> TODO EN UN SOLO LUGAR</span><StatusTag tone={health === "online" ? "good" : "neutral"}>{health === "online" ? "Servidor en línea" : health === "offline" ? "Revisar conexión" : "Comprobando"}</StatusTag></footer></div></section>{searchOpen && <CommandPalette close={() => setSearchOpen(false)} navigate={navigate} menu={menu} legacy={!accountLogin}/>}</main>;
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<App/>);
