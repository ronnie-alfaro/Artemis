import { useEffect, useState } from "react";
import { apiFetch, dateTime } from "./api";
import { Icon, StatusTag, type IconName } from "./ui";
import "./overview.css";

type Navigate = (view: "Agents" | "Skills" | "Tools" | "Channels" | "Settings" | "Persona" | "Webhooks", tool?: "notifications" | "reminders") => void;
type Health = "checking" | "online" | "offline";
type Event = { id: string; title: string; message: string; source: string; whatsapp_status: string; received_at: string };
type Reminder = { id: string; message: string; status: string; next_check_at: string | null };
type Job = { id: string; status: string; created_at: number; prompt?: string };
type MemoryNote = { id: string; text: string; metadata: { created_at: number | string; kind?: string } };
type Activity = { id: string; title: string; source: string; status: string; label: string; at: number };
type Snapshot = { activity: Activity[] | null; events: Event[] | null; reminders: Reminder[] | null; services: Record<string, boolean | null> };
const initial: Snapshot = { activity: null, events: null, reminders: null, services: { seerr: null, karakeep: null, usenet: null, codex: null, antigravity: null } };
const eventLabels: Record<string, string> = { sent: "Enviado", pending: "En cola", sending: "Enviando", retry: "Reintentando", not_requested: "Registrado" };
const origins: Record<string, string> = { reminders: "Recordatorios", manual: "Envío directo", seerr: "Seerr" };
const services = ["seerr", "karakeep", "usenet", "codex", "antigravity"];
const workers = ["Codex", "Antigravity"];
const memoryLabels: Record<string, string> = { learning: "Aprendizaje", feedback: "Reconocimiento", requested: "Recuerdo solicitado" };

type DirectorySummary = {
  agents: { id: string; name: string }[];
  connections: { provider: "whatsapp" | "telegram"; enabled: boolean; running: boolean }[];
};
const providers = [
  { id: "whatsapp", name: "WhatsApp" },
  { id: "telegram", name: "Telegram" },
] as const;
const shortcuts = [
  { view: "Persona", icon: "edit", label: "Editar persona", detail: "Identidad y personalidad de los agentes" },
  { view: "Webhooks", icon: "webhook", label: "Abrir webhooks", detail: "Eventos entrantes y entregas" },
  { view: "Settings", icon: "settings", label: "Abrir ajustes", detail: "Tema y preferencias de visualización" },
] as const;

async function fetchOverview<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await apiFetch(path, { signal });
  if (!response.ok) throw new Error("unavailable");
  return response.json();
}

function OverviewHeader({ account, health, navigate }: { account: boolean; health: Health; navigate: Navigate }) {
  return <header className="home-banner">
    <div className="home-banner-copy">
      <div className="home-title">
        {!account && <img src="/images/arty_final.png" alt="Artemis" width={52} height={52}/>}
        <h1>{account ? "Inicio" : "Consola de administración"}</h1>
      </div>
      <p>{account ? "Supervisa tus agentes, conexiones y próximos recordatorios." : "Revisa las integraciones, los avisos y la actividad de Artemis."}</p>
    </div>
    <div className="home-banner-actions">
      <StatusTag tone={health === "online" ? "good" : health === "offline" ? "warn" : "neutral"}>
        {health === "online" ? "Sistema en línea" : health === "offline" ? "Servidor sin respuesta" : "Comprobando servidor"}
      </StatusTag>
      <button className="home-primary" onClick={() => navigate("Agents")}>Gestionar agentes <Icon name="arrow" size={16}/></button>
    </div>
  </header>;
}

type Metric = { icon: IconName; label: string; value: string; note: string; action: () => void };

function OverviewMetrics({ metrics }: { metrics: Metric[] }) {
  return <section className="home-metrics" aria-label="Resumen del sistema">
    {metrics.map(({ icon, label, value, note, action }) => <button className="home-metric" key={label} onClick={action}>
      <span className="home-metric-top"><span className="home-icon"><Icon name={icon}/></span><Icon name="arrow" size={16}/></span>
      <span className="home-metric-label">{label}</span>
      <strong>{value}</strong>
      <small>{note}</small>
    </button>)}
  </section>;
}

function Upcoming({ reminders, loading, navigate }: { reminders: Reminder[] | null; loading: boolean; navigate: Navigate }) {
  const upcoming = (reminders ?? [])
    .filter((item): item is Reminder & { next_check_at: string } => item.status === "active" && !!item.next_check_at)
    .sort((a, b) => Date.parse(a.next_check_at) - Date.parse(b.next_check_at))
    .slice(0, 3);
  return <section className="home-card" aria-labelledby="home-upcoming">
    <div className="home-card-heading"><h2 id="home-upcoming">Próximos recordatorios</h2><span className="home-icon"><Icon name="clock"/></span></div>
    {upcoming.length ? <ul className="home-list">{upcoming.map(item => <li key={item.id}>
      <div className="home-row-copy"><strong>{item.message}</strong><time dateTime={item.next_check_at}>{dateTime(item.next_check_at)}</time></div>
    </li>)}</ul> : <p className="home-empty">{loading ? "Consultando recordatorios…" : reminders === null
      ? "No se pudieron consultar los recordatorios." : "No hay recordatorios próximos."}</p>}
    <button className="home-link" onClick={() => navigate("Tools", "reminders")}>Gestionar recordatorios <Icon name="arrow" size={16}/></button>
  </section>;
}

export function AccountOverview({ health, navigate }: { health: Health; navigate: Navigate }) {
  const [directory, setDirectory] = useState<DirectorySummary | null>(null);
  const [reminders, setReminders] = useState<Reminder[] | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const [directoryResult, reminderResult] = await Promise.allSettled([
        fetchOverview<DirectorySummary>("/api/v1/agent-directory", controller.signal),
        fetchOverview<Reminder[]>("/api/v1/tools/reminders", controller.signal),
      ]);
      if (controller.signal.aborted) return;
      setDirectory(directoryResult.status === "fulfilled" ? directoryResult.value : null);
      setReminders(reminderResult.status === "fulfilled" ? reminderResult.value : null);
      setLoading(false);
    }
    void load();
    const timer = window.setInterval(() => void load(), 30000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, []);
  const unavailable = loading ? "Consultando…" : "Sin datos disponibles";
  const connections = directory?.connections.filter(connection => connection.enabled && connection.running).length;
  return <div className="home-dashboard">
    <OverviewHeader account health={health} navigate={navigate}/>
    <OverviewMetrics metrics={[
      { icon: "agents", label: "Agentes", value: String(directory?.agents.length ?? "—"),
        note: directory ? "En tu directorio" : unavailable, action: () => navigate("Agents") },
      { icon: "channels", label: "Conexiones activas", value: String(connections ?? "—"),
        note: directory ? `De ${directory.connections.length} configuradas` : unavailable, action: () => navigate("Channels") },
      { icon: "clock", label: "Recordatorios activos", value: String(reminders?.filter(item => item.status === "active").length ?? "—"),
        note: reminders ? "En tu agenda" : unavailable, action: () => navigate("Tools", "reminders") },
    ]}/>
    <div className="home-columns">
      <section className="home-card" aria-labelledby="home-connections">
        <div className="home-card-heading"><h2 id="home-connections">Conexiones</h2><span className="home-icon"><Icon name="channels"/></span></div>
        <ul className="home-list">{providers.map(provider => {
          const configured = directory?.connections.filter(connection => connection.provider === provider.id) ?? [];
          const active = configured.filter(connection => connection.enabled && connection.running).length;
          return <li key={provider.id}>
            <img src={`/channels/${provider.id}.svg`} alt="" width={32} height={32}/>
            <div className="home-row-copy"><strong>{provider.name}</strong>{configured.length > 0 && <small>{active} de {configured.length} en marcha</small>}</div>
            <StatusTag tone={active ? "good" : "neutral"}>{!directory ? unavailable : active ? "En línea" : configured.length ? "Sin actividad" : "Sin configurar"}</StatusTag>
          </li>;
        })}</ul>
        <button className="home-link" onClick={() => navigate("Channels")}>Gestionar conexiones <Icon name="arrow" size={16}/></button>
      </section>
      <Upcoming reminders={reminders} loading={loading} navigate={navigate}/>
    </div>
    <section aria-labelledby="home-shortcuts">
      <h2 id="home-shortcuts" className="home-section-title">Accesos rápidos</h2>
      <div className="home-shortcuts">{shortcuts.map(item => <button className="home-shortcut" key={item.view} onClick={() => navigate(item.view)}>
        <span className="home-icon"><Icon name={item.icon}/></span>
        <span className="home-row-copy"><strong>{item.label}</strong><small>{item.detail}</small></span>
        <Icon name="arrow" size={16}/>
      </button>)}</div>
    </section>
  </div>;
}

function recentActivity(events: Event[] | null, memories: MemoryNote[] | null, jobs: (Job[] | null)[]) {
  if (!events && !memories && jobs.every(items => !items)) return null;
  const activity: Activity[] = [];
  for (const event of events ?? []) {
    activity.push({ id: `notice-${event.id}`, title: event.title || event.message.slice(0, 100),
      source: origins[event.source] ?? event.source, at: Date.parse(event.received_at),
      status: event.whatsapp_status, label: eventLabels[event.whatsapp_status] ?? "Registrado" });
  }
  jobs.forEach((items, index) => {
    for (const job of items ?? []) {
      if (job.status !== "completed" && job.status !== "failed") continue;
      const title = job.prompt?.trim().split("\n")[0].slice(0, 100) ||
        (job.status === "completed" ? "Artemis completó una tarea" : "Una tarea de Artemis falló");
      activity.push({ id: `job-${job.id}`, title,
        source: workers[index], at: job.created_at * 1000,
        status: job.status === "completed" ? "sent" : "retry",
        label: job.status === "completed" ? "Completada" : "Fallida" });
    }
  });
  for (const memory of memories ?? []) {
    const { created_at, kind } = memory.metadata;
    const at = typeof created_at === "number" ? created_at * 1000 : Date.parse(created_at);
    activity.push({ id: `memory-${memory.id}`, title: memory.text.slice(0, 120),
      source: "Memoria de Artemis", at, status: "sent", label: memoryLabels[kind ?? ""] ?? "Recuerdo" });
  }
  // Give each source a place in the summary even when one integration sends many events.
  const ordered = activity.filter(item => Number.isFinite(item.at)).sort((a, b) => b.at - a.at);
  const sources = new Set<string>();
  const highlights = ordered.filter(item => {
    if (sources.has(item.source)) return false;
    sources.add(item.source);
    return true;
  }).slice(0, 5);
  return [...highlights, ...ordered.filter(item => !highlights.includes(item)).slice(0, 5 - highlights.length)]
    .sort((a, b) => b.at - a.at);
}

export function Overview({ health, navigate }: { health: Health; navigate: Navigate }) {
  const [snapshot, setSnapshot] = useState<Snapshot>(initial);
  const [refreshing, setRefreshing] = useState(true);
  useEffect(() => {
    let active = true;
    const load = async () => {
      setRefreshing(true);
      const paths = ["/api/v1/tools/notifications/history?limit=50", "/api/v1/tools/reminders", "/api/v1/activity/memories", ...workers.map(worker => `/api/v1/skills/${worker.toLowerCase()}/jobs`), ...services.map(id => `/api/v1/skills/${id}/configuration`)];
      const results = await Promise.allSettled(paths.map(async path => {
        const response = await apiFetch(path);
        if (!response.ok) throw new Error("unavailable");
        return response.json();
      }));
      if (!active) return;
      const data = results.map(result => result.status === "fulfilled" ? result.value : null);
      setSnapshot({
        events: data[0],
        reminders: data[1],
        activity: recentActivity(data[0], data[2], data.slice(3, 3 + workers.length)),
        services: Object.fromEntries(services.map((id, index) => [id, data[3 + workers.length + index]?.configured ?? null])),
      });
      setRefreshing(false);
    };
    void load();
    const timer = window.setInterval(() => { void load(); }, 30000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);
  const configured = Object.values(snapshot.services).filter(value => value === true).length;
  const serviceCount = Object.keys(snapshot.services).length;
  const verified = Object.values(snapshot.services).filter(value => value !== null).length;
  const activeReminders = snapshot.reminders?.filter(item => item.status === "active").length;
  const pending = snapshot.events?.filter(event => ["pending", "sending", "retry"].includes(event.whatsapp_status)).length;
  return <div className="home-dashboard">
    <OverviewHeader account={false} health={health} navigate={navigate}/>
    <OverviewMetrics metrics={[
      { icon: "skills", label: "Habilidades configuradas", value: verified ? `${configured} / ${serviceCount}` : "—",
        note: verified < serviceCount ? "Verificación parcial" : "Integraciones disponibles", action: () => navigate("Skills") },
      { icon: "clock", label: "Recordatorios activos", value: String(activeReminders ?? "—"),
        note: "En la agenda", action: () => navigate("Tools", "reminders") },
      { icon: "bell", label: "Avisos pendientes", value: String(pending ?? "—"),
        note: "Entre las últimas 50 notificaciones", action: () => navigate("Tools", "notifications") },
    ]}/>
    <div className="home-columns">
      <section className="home-card" aria-labelledby="home-activity">
        <div className="home-card-heading"><h2 id="home-activity">Actividad de Artemis</h2><span className="home-icon"><Icon name="bolt"/></span></div>
        {snapshot.activity?.length ? <ul className="home-list">{snapshot.activity.map(item => <li key={item.id}>
          <div className="home-row-copy">
            <strong>{item.title}</strong>
            <small>{item.source} · <time dateTime={new Date(item.at).toISOString()}>{dateTime(new Date(item.at).toISOString())}</time></small>
          </div>
          <StatusTag tone={item.status === "retry" ? "warn" : item.status === "sent" ? "good" : "neutral"}>{item.label}</StatusTag>
        </li>)}</ul> : <p className="home-empty">{snapshot.activity
          ? "No se ha registrado actividad reciente."
          : refreshing ? "Consultando actividad…" : "No se pudo consultar la actividad."}</p>}
        <button className="home-link" onClick={() => navigate("Tools", "notifications")}>Ver avisos <Icon name="arrow" size={16}/></button>
      </section>
      <Upcoming reminders={snapshot.reminders} loading={refreshing} navigate={navigate}/>
    </div>
  </div>;
}
