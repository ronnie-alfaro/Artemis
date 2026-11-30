import { useEffect, useState } from "react";
import { AgentSkillsEditor, type AgentChannel } from "./Agents";
import { apiFetch } from "./api";
import { ConversationBridgeConfiguration } from "./ConversationBridgeConfiguration";
import { ConversationBridgeSettings } from "./ConversationBridgeSettings";
import { PersonaEditor } from "./Persona";
import { PageHeader, StatusTag } from "./ui";
import "./managed-agents.css";

type Agent = { id: string; name: string };
type ChannelBinding = {
  provider: AgentChannel; connection_name: string; agent_id: string;
  enabled: boolean; running: boolean;
};
type Directory = { agents: Agent[]; connections: ChannelBinding[]; available_capabilities: string[] };
const endpoint = "/api/v1/agent-directory";
const channelLabels = { whatsapp: "WhatsApp", telegram: "Telegram" };
const providers: AgentChannel[] = ["whatsapp", "telegram"];

function channelStatus(connection: ChannelBinding | undefined, bound: boolean, owner?: Agent) {
  if (!connection) return "Sin conexión configurada";
  if (!bound) return `Asignado a ${owner?.name ?? "otro agente"}`;
  if (!connection.enabled) return "Desactivado";
  return connection.running ? "Activo" : "Iniciando";
}

export function ManagedAgents({ mode = "agents", agentId, channel, onSelectAgent, onConnections }: {
  mode?: "agents" | "persona";
  agentId?: string;
  channel?: AgentChannel;
  onSelectAgent?: (id: string) => void;
  onConnections?: () => void;
}) {
  const [directory, setDirectory] = useState<Directory | null>(null);
  const [revision, setRevision] = useState(0);
  const [localId, setLocalId] = useState("");
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [assigning, setAssigning] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [feedback, setFeedback] = useState<{ message: string; error?: boolean }>();
  const [tab, setTab] = useState<"skills" | "persona" | "channels">("skills");
  const [bridgeRevision, setBridgeRevision] = useState(0);
  const reload = () => setRevision(value => value + 1);

  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(endpoint, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error("load");
      const next: Directory = await response.json();
      if (!controller.signal.aborted) {
        setDirectory(next);
        setLoadError(false);
      }
    }).catch(() => {
      if (!controller.signal.aborted) setLoadError(true);
    });
    return () => controller.abort();
  }, [revision]);

  const channelAgent = directory?.connections.find(connection => connection.provider === channel)?.agent_id;
  const selected = directory?.agents.find(agent => agent.id === (agentId ?? channelAgent ?? localId))
    ?? directory?.agents[0];
  const memberships = directory?.connections.filter(connection => connection.agent_id === selected?.id) ?? [];

  function choose(id: string) {
    setFeedback(undefined);
    setLocalId(id);
    onSelectAgent?.(id);
  }

  async function create() {
    if (!name.trim() || creating) return;
    setCreating(true);
    setFeedback(undefined);
    try {
      const response = await apiFetch(endpoint, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim() }),
      });
      if (!response.ok) throw new Error("create");
      const agent: Agent = await response.json();
      setDirectory(previous => previous && { ...previous, agents: [...previous.agents, agent] });
      choose(agent.id);
      setTab("channels");
      setName("");
      setFeedback({ message: `${agent.name} se creó correctamente.` });
      reload();
    } catch {
      setFeedback({ message: "No se pudo crear el agente.", error: true });
    } finally {
      setCreating(false);
    }
  }

  async function assign(connection: ChannelBinding) {
    if (!selected || assigning) return;
    setAssigning(true);
    setFeedback(undefined);
    try {
      const response = await apiFetch(
        `${endpoint}/${selected.id}/channels/${connection.provider}`, {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ connection_name: connection.connection_name }),
        },
      );
      if (!response.ok) throw new Error("assign");
      setDirectory(previous => previous && {
        ...previous,
        connections: previous.connections.map(item => item.provider === connection.provider
          ? { ...item, agent_id: selected.id } : item),
      });
      setFeedback({ message: `${channelLabels[connection.provider]} ahora usa ${selected.name}.` });
    } catch {
      setFeedback({ message: "No se pudo asignar el canal. Comprueba que la conexión siga disponible.", error: true });
    } finally {
      reload();
      setAssigning(false);
    }
  }

  return <>
    <PageHeader eyebrow={mode === "agents" ? "IDENTIDADES Y CONVERSACIONES" : "FICHA DE PERSONAJE"}
      title={mode === "agents" ? "Agentes" : "PERSONA"}/>
    {!directory && !loadError && <p role="status">Cargando agentes…</p>}
    {loadError && <p role="alert">No se pudo cargar el directorio de agentes. <button onClick={reload}>Reintentar</button></p>}
    {directory && <section className="panel managed-agent-controls">
      <label>Agente
        <select value={selected?.id ?? ""} onChange={event => choose(event.target.value)}>
          {!selected && <option value="">Todavía no hay agentes</option>}
          {directory.agents.map(agent => {
            const channels = directory.connections.filter(item => item.agent_id === agent.id)
              .map(item => channelLabels[item.provider]).join(", ");
            return <option key={agent.id} value={agent.id}>
              {agent.name}{channels ? ` · ${channels}` : " · Sin canal"}
            </option>;
          })}
        </select>
      </label>
      {mode === "agents" && <form onSubmit={event => { event.preventDefault(); void create(); }}>
        <label>Nombre del nuevo agente
          <input required maxLength={64} value={name} onChange={event => setName(event.target.value)}/>
        </label>
        <button className="primary" disabled={!name.trim() || creating}>{creating ? "Creando…" : "Crear agente"}</button>
      </form>}
    </section>}
    {feedback && <p role={feedback.error ? "alert" : "status"}>{feedback.message}</p>}
    {selected && directory && <>
      {mode === "agents" && <header className="managed-agent-heading">
        <h2>{selected.name}</h2>
        {memberships.map(item => <StatusTag key={item.provider} tone={item.running ? "good" : "neutral"}>
          {channelLabels[item.provider]}
        </StatusTag>)}
        {!memberships.length && <StatusTag tone="neutral">Sin canal</StatusTag>}
      </header>}
      {mode === "agents" && <div className="agent-switch" role="group" aria-label="Configuración del agente">
        <button aria-pressed={tab === "skills"} onClick={() => setTab("skills")}>Habilidades</button>
        <button aria-pressed={tab === "persona"} onClick={() => setTab("persona")}>PERSONA</button>
        <button aria-pressed={tab === "channels"} onClick={() => setTab("channels")}>Canales</button>
      </div>}
      {mode === "agents" && tab === "skills" && <AgentSkillsEditor key={selected.id}
        apiFetch={apiFetch} endpoint={`${endpoint}/${selected.id}/skills`} available={directory.available_capabilities}/>}
      {(mode === "persona" || tab === "persona") && <PersonaEditor key={selected.id}
        agentId={selected.id} label={selected.name} onSaved={reload}/>}
      {mode === "agents" && tab === "channels" && <>
        <section className="panel managed-channels">
          <h3>Canales de {selected.name}</h3>
          {providers.map(provider => {
            const connection = directory.connections.find(item => item.provider === provider);
            const bound = connection?.agent_id === selected.id;
            const owner = directory.agents.find(agent => agent.id === connection?.agent_id);
            return <article key={provider}>
              <div><strong>{channelLabels[provider]}</strong>
                <small>{connection && `${connection.connection_name} · `}{channelStatus(connection, bound, owner)}</small>
              </div>
              {connection && !bound && <button disabled={assigning} onClick={() => void assign(connection)}>
                Usar {channelLabels[provider]} con {selected.name}
              </button>}
              {!connection && <button onClick={onConnections}>Configurar {channelLabels[provider]}</button>}
            </article>;
          })}
          <button className="text-button" onClick={onConnections}>Gestionar conexiones</button>
        </section>
        {memberships.filter(item => item.running).map(item => <section className="panel skill-binding" key={item.provider}>
          <h3>{channelLabels[item.provider]}</h3>
          <ConversationBridgeConfiguration key={`${item.connection_name}:${bridgeRevision}`}
            apiFetch={apiFetch} channel={item.provider}/>
        </section>)}
        <ConversationBridgeSettings apiFetch={apiFetch} onSaved={() => setBridgeRevision(value => value + 1)}/>
      </>}
    </>}
  </>;
}
