import { useEffect, useState, type DragEvent, type ReactNode } from "react";
import { ConversationBridgeSettings } from "./ConversationBridgeSettings";
import { ConversationBridgeConfiguration } from "./ConversationBridgeConfiguration";
import { Icon, List, PageHeader } from "./ui";
import "./agent-skill-network.css";
type Props = { apiFetch: (path: string, init?: RequestInit) => Promise<Response> };
export type AgentChannel = "whatsapp" | "telegram";
type WhatsAppChannelStatus = {
  configured: boolean;
  agent_name: string | null;
  running: boolean;
  last_error: string | null;
};

type SkillNode = { id: string; content: ReactNode };

function SkillNetwork({ agentName, nodes }: { agentName: string; nodes: SkillNode[] }) {
  const split = Math.ceil(nodes.length / 2);
  const group = (items: SkillNode[], side: "left" | "right") => <ul className={`skill-network-branches ${side}`}>
    {items.map(({ id, content }) => <li key={id}>{content}</li>)}
  </ul>;
  return <div className="skill-network" role="group" aria-label={`Habilidades de ${agentName}`}>
    <div className="skill-network-hub">
      <Icon name="agents" size={26}/>
      <strong>{agentName}</strong>
    </div>
    {group(nodes.slice(0, split), "left")}
    {nodes.length > split && group(nodes.slice(split), "right")}
  </div>;
}

export function AgentSkillsEditor({ apiFetch, endpoint, available, agentName }: Props & {
  endpoint: string;
  available?: string[];
  agentName: string;
}) {
  const [availableSkills, setAvailableSkills] = useState<string[]>([]);
  const [boundSkills, setBoundSkills] = useState<string[]>([]);
  const [savedSkills, setSavedSkills] = useState<string[]>([]);
  const [skillSaveStatus, setSkillSaveStatus] = useState<string | null>(null);
  const [savingSkills, setSavingSkills] = useState(false);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(endpoint, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error("load");
      const body = await response.json() as { capabilities: string[]; available_capabilities?: string[] };
      if (controller.signal.aborted) return;
      setBoundSkills(body.capabilities);
      setSavedSkills(body.capabilities);
      setAvailableSkills(body.available_capabilities ?? []);
      setLoaded(true);
    }).catch(() => {
      if (!controller.signal.aborted) setSkillSaveStatus("No se pudieron cargar las habilidades.");
    });
    return () => controller.abort();
  }, [apiFetch, endpoint]);
  const catalog = available ?? availableSkills;
  const locked = new Set(["assistant.status", "substack.editorial"]);
  const saveSkills = () => {
    if (!loaded) return;
    setSavingSkills(true); setSkillSaveStatus(null);
    void apiFetch(endpoint, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ capabilities: boundSkills.filter(skill => !locked.has(skill)) }),
    }).then(async response => {
      if (!response.ok) { setSkillSaveStatus("No se pudieron guardar las habilidades. Inténtalo de nuevo."); return; }
      const body = await response.json() as { capabilities: string[] };
      setBoundSkills(body.capabilities); setSavedSkills(body.capabilities); setSkillSaveStatus("Habilidades asignadas guardadas.");
    }).catch(() => setSkillSaveStatus("No se pudieron guardar las habilidades. Inténtalo de nuevo.")).finally(() => setSavingSkills(false));
  };
  const toggleSkill = (capability: string) => {
    setBoundSkills(previous => previous.includes(capability) ? previous.filter(item => item !== capability) : [...previous, capability]);
    setSkillSaveStatus("Hay cambios sin guardar.");
  };
  const moveSkill = (event: DragEvent, target: "bound" | "available") => {
    event.preventDefault();
    if (!loaded || savingSkills) return;
    const capability = event.dataTransfer.getData("text/plain");
    if (!catalog.includes(capability) || locked.has(capability)) return;
    setBoundSkills(target === "bound" ? [...new Set([...boundSkills, capability])] : boundSkills.filter(item => item !== capability));
    setSkillSaveStatus("Hay cambios sin guardar.");
  };
  const skillLabel = (skill: string) => ({
    "monitor.url": "Monitor de URL · Caídas y palabras clave",
    "reminders.schedule": "Tareas programadas · Avisos y acciones",
    "curiosity.api": "Integrar APIs · Curiosidad",
    "memory.records": "Buscar y editar recuerdos · Chroma",
    "tmdb.catalog": "Películas y series · TMDB",
    "google.workspace": "Calendar, Drive y Docs · Google Workspace",
    "seerr.media": "Películas y series · Seerr",
    "github.repositories": "Repositorios y actividad · GitHub",
    "karakeep.bookmarks": "Buscar y guardar enlaces · Karakeep",
    "rtorrent.downloads": "Consultar y controlar torrents · rTorrent",
    "usenet.downloads": "Buscar y gestionar descargas · Usenet",
    "antigravity.assistant": "Desarrollo y tareas del proyecto · AGY",
    "codex.assistant": "Asistencia y herramientas · Codex",
    "browser.read": "Navegador · Playwright",
    "substack.editorial": "Notes, comentarios y respuestas · Substack",
    "usgs.earthquakes": "Temblores y actividad sísmica · USGS",
  }[skill] ?? skill);
  const skillsChanged = boundSkills.length !== savedSkills.length || boundSkills.some(skill => !savedSkills.includes(skill));
  if (!loaded) return <p role={skillSaveStatus ? "alert" : "status"}>
    {skillSaveStatus ?? "Cargando habilidades…"}
  </p>;
  return <section className="panel skill-binding">
    <div>
      <h3>Habilidades del agente</h3>
      <p>Pulsa una habilidad o arrástrala entre el mapa y las disponibles. Guarda los cambios para aplicarlos en los canales del agente.</p>
    </div>
    <div className="skill-network-editor">
      <div className="skill-network-assigned" onDragOver={event => event.preventDefault()} onDrop={event => moveSkill(event, "bound")}>
        <strong>Asignadas al agente</strong>
        <SkillNetwork agentName={agentName} nodes={[
          { id: "assistant.status", content: <button disabled>Conversación natural</button> },
          ...(boundSkills.includes("substack.editorial") ? [{
            id: "substack.editorial",
            content: <button disabled>{skillLabel("substack.editorial")}</button>,
          }] : []),
          ...boundSkills.filter(skill => !locked.has(skill)).map(skill => ({
            id: skill,
            content: <button disabled={savingSkills} draggable onClick={() => toggleSkill(skill)}
              onDragStart={event => event.dataTransfer.setData("text/plain", skill)}>{skillLabel(skill)}</button>,
          })),
        ]}/>
      </div>
      <div className="binding-lane skill-network-available" onDragOver={event => event.preventDefault()} onDrop={event => moveSkill(event, "available")}>
        <strong>Habilidades disponibles</strong>
        {catalog.filter(skill => !boundSkills.includes(skill)).map(skill =>
          <button disabled={!loaded || savingSkills} draggable key={skill} onClick={() => toggleSkill(skill)}
            onDragStart={event => event.dataTransfer.setData("text/plain", skill)}>{skillLabel(skill)}</button>)}
      </div>
    </div>
    <div className="binding-save">
      <span role="status">{skillSaveStatus ?? (skillsChanged ? "Hay cambios sin guardar." : "Todas las asignaciones están guardadas.")}</span>
      <button className="primary" onClick={saveSkills} disabled={!loaded || !skillsChanged || savingSkills}>
        {savingSkills ? "Guardando…" : "Guardar habilidades asignadas"}
      </button>
    </div>
  </section>;
}

function ChannelAgent({ apiFetch, channel, bridgeRevision }: Props & { channel: AgentChannel; bridgeRevision: number }) {
  const channelLabel = channel === "telegram" ? "Telegram" : "WhatsApp";
  const [whatsapp, setWhatsApp] = useState<WhatsAppChannelStatus | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(`/api/v1/channels/${channel}`, { signal: controller.signal })
      .then(response => response.ok ? response.json() as Promise<WhatsAppChannelStatus> : null)
      .then(status => { if (!controller.signal.aborted) setWhatsApp(status); })
      .catch(() => { if (!controller.signal.aborted) setWhatsApp(null); });
    return () => controller.abort();
  }, [apiFetch, channel]);

  const rows = [["Asistente general", "Conversa y utiliza las habilidades asignadas según lo que necesites.", "Activo · sistema"]];
  if (whatsapp?.configured) {
    rows.push([
      `Agente de ${channelLabel} · ${whatsapp.agent_name ?? "sin nombre"}`,
      whatsapp.last_error ?? "Conversación conectada con tus habilidades y herramientas.",
      whatsapp.running ? `Activo · ${channelLabel}` : "Configurado · iniciando",
    ]);
  }
  return <section className="agent-profile" aria-label={`Agente de ${channelLabel}`}>
    <h2>{channelLabel}</h2>
    <List rows={rows}/>
    {whatsapp?.configured && <>
      {whatsapp.agent_name && <AgentSkillsEditor apiFetch={apiFetch} agentName={whatsapp.agent_name}
        endpoint={`/api/v1/agents/${channel}/${encodeURIComponent(whatsapp.agent_name)}/skills`}/>}
      <section className="panel skill-binding">
        <ConversationBridgeConfiguration key={`${whatsapp.agent_name}:${bridgeRevision}`} apiFetch={apiFetch} channel={channel}/>
      </section>
    </>}
  </section>;
}

export function Agents({ apiFetch, channel, onChannelChange }: Props & {
  channel: AgentChannel;
  onChannelChange: (channel: AgentChannel) => void;
}) {
  const [bridgeRevision, setBridgeRevision] = useState(0);
  return <div className="home-dashboard agents-dashboard">
    <PageHeader title="Agentes" description="Gestiona las habilidades de tus agentes de WhatsApp y Telegram."/>
    <section className="home-card managed-agent-workspace" aria-label="Canales disponibles">
      <div className="agent-switch" role="group" aria-label="Canal del agente">
        <button type="button" aria-pressed={channel === "whatsapp"} onClick={() => onChannelChange("whatsapp")}>WhatsApp</button>
        <button type="button" aria-pressed={channel === "telegram"} onClick={() => onChannelChange("telegram")}>Telegram</button>
      </div>
    </section>
    <div hidden={channel !== "whatsapp"}><ChannelAgent apiFetch={apiFetch} channel="whatsapp" bridgeRevision={bridgeRevision}/></div>
    <div hidden={channel !== "telegram"}><ChannelAgent apiFetch={apiFetch} channel="telegram" bridgeRevision={bridgeRevision}/></div>
    <ConversationBridgeSettings apiFetch={apiFetch}
      onSaved={() => setBridgeRevision(revision => revision + 1)}/>
  </div>;
}
