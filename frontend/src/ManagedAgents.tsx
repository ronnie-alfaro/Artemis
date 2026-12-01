import { useEffect, useState } from "react";
import { AgentSkillsEditor, type AgentChannel } from "./Agents";
import { apiFetch } from "./api";
import { ConversationBridgeConfiguration } from "./ConversationBridgeConfiguration";
import { ConversationBridgeSettings } from "./ConversationBridgeSettings";
import { PersonaEditor } from "./Persona";
import { agentPersonaPath, type MascotPersona } from "./pixel/useMascotPersona";
import { Icon, PageHeader, StatusTag } from "./ui";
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

function ChannelWizard({ agent, close, onCreated }: {
  agent: Agent;
  close: () => void;
  onCreated: (connection: ChannelBinding) => void;
}) {
  const [provider, setProvider] = useState<AgentChannel>();
  const [token, setToken] = useState("");
  const [users, setUsers] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function connect() {
    if (!provider || busy || !token.trim()) return;
    const ids = users.split(",").map(value => value.trim());
    if (provider === "telegram" && ids.some(value => !/^[1-9]\d*$/.test(value)
      || !Number.isSafeInteger(Number(value)))) {
      setError("Ingresa IDs numéricos positivos separados por comas.");
      return;
    }
    setError("");
    setBusy(true);
    try {
      const response = await apiFetch(`${endpoint}/${agent.id}/channels/${provider}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token: token.trim(),
          ...(provider === "telegram" && { allowed_user_ids: ids.map(Number) }),
        }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : "No se pudo conectar el canal.");
      }
      onCreated(await response.json() as ChannelBinding);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "No se pudo conectar el canal.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel managed-channel-wizard" aria-label="Agregar canal">
    <header><h3>Agregar canal a {agent.name}</h3><button onClick={close} disabled={busy}>Cerrar</button></header>
    <ol className="channel-wizard-steps" aria-label="Pasos para agregar un canal">
      <li aria-current={!provider ? "step" : undefined} className={provider ? "step-complete" : undefined}>
        <span aria-hidden="true">{provider ? <Icon name="check" size={14}/> : "1"}</span> Canal
      </li>
      <li aria-current={provider ? "step" : undefined}><span aria-hidden="true">2</span> Credenciales</li>
    </ol>
    {!provider ? <>
      <h4>Elige el canal</h4>
      <div className="channel-wizard-options">
        {providers.map(item => <button key={item} onClick={() => setProvider(item)}>
          <img src={`/channels/${item}.svg`} alt="" width={32} height={32}/>
          <strong>{channelLabels[item]}</strong><Icon name="arrow" size={16}/>
        </button>)}
      </div>
    </> : <form onSubmit={event => { event.preventDefault(); void connect(); }}>
      <h4 className="channel-wizard-provider">
        <img src={`/channels/${provider}.svg`} alt="" width={24} height={24}/>
        {channelLabels[provider]}
      </h4>
      <label>{provider === "whatsapp" ? "API key del agente de WhatsApp" : "Token del bot de Telegram"}
        <input type="password" autoComplete="new-password" required value={token} disabled={busy}
          onChange={event => setToken(event.target.value)}/>
      </label>
      {provider === "telegram" && <label>IDs de usuarios autorizados
        <input required value={users} disabled={busy} placeholder="IDs numéricos separados por comas"
          onChange={event => setUsers(event.target.value)}/>
      </label>}
      {error && <p role="alert">{error}</p>}
      <div className="channel-wizard-actions">
        <button type="button" disabled={busy} onClick={() => {
          setProvider(undefined); setToken(""); setUsers(""); setError("");
        }}>Atrás</button>
        <button className="primary" disabled={busy || !token.trim()}>{busy ? "Conectando…" : "Conectar canal"}</button>
      </div>
    </form>}
  </section>;
}

export function ManagedAgents({ mode = "agents", agentId, channel, onSelectAgent, onConnections, mascot }: {
  mode?: "agents" | "persona";
  agentId?: string;
  channel?: AgentChannel;
  onSelectAgent?: (id?: string) => void;
  onConnections?: () => void;
  mascot?: MascotPersona;
}) {
  const [directory, setDirectory] = useState<Directory | null>(null);
  const [revision, setRevision] = useState(0);
  const [localId, setLocalId] = useState("");
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [assigning, setAssigning] = useState(false);
  const [wizard, setWizard] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [feedback, setFeedback] = useState<{ message: string; error?: boolean }>();
  const [tab, setTab] = useState<"skills" | "channels">("skills");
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

  function choose(id?: string) {
    setFeedback(undefined);
    setWizard(false);
    setLocalId(id ?? "");
    onSelectAgent?.(id);
  }

  async function deleteSelected() {
    if (!selected || deleting || memberships.length || !window.confirm(
      `¿Eliminar a ${selected.name}? Se borrarán su ficha, retrato y configuración de habilidades.`,
    )) return;
    setDeleting(true);
    setFeedback(undefined);
    try {
      const response = await apiFetch(`${endpoint}/${selected.id}`, { method: "DELETE" });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : "No se pudo eliminar el agente.");
      }
      setDirectory(previous => previous && {
        ...previous,
        agents: previous.agents.filter(agent => agent.id !== selected.id),
      });
      mascot?.removed(agentPersonaPath(selected.id));
      choose(directory?.agents.find(agent => agent.id !== selected.id)?.id);
      setTab("skills");
      setFeedback({ message: `${selected.name} se eliminó correctamente.` });
    } catch (failure) {
      setFeedback({ message: failure instanceof Error ? failure.message : "No se pudo eliminar el agente.", error: true });
    } finally {
      reload();
      setDeleting(false);
    }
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
      setWizard(true);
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
          && item.connection_name === connection.connection_name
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
        <select value={selected?.id ?? ""} disabled={deleting} onChange={event => choose(event.target.value)}>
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
        <button className="primary" disabled={!name.trim() || creating || deleting}>{creating ? "Creando…" : "Crear agente"}</button>
      </form>}
    </section>}
    {feedback && <p role={feedback.error ? "alert" : "status"}>{feedback.message}</p>}
    {selected && directory && <>
      {mode === "agents" && <header className="managed-agent-heading">
        <div className="managed-agent-identity">
          <h2>{selected.name}</h2>
          <div className="managed-agent-badges">
            {memberships.map(item => <StatusTag key={`${item.provider}:${item.connection_name}`} tone={item.running ? "good" : "neutral"}>
              {channelLabels[item.provider]}
            </StatusTag>)}
            {!memberships.length && <StatusTag tone="neutral">Sin canal</StatusTag>}
          </div>
        </div>
        <div className="managed-agent-delete">
          <button disabled={deleting || creating || assigning || memberships.length > 0}
            aria-describedby={memberships.length ? "agent-delete-help" : undefined}
            onClick={() => void deleteSelected()}>{deleting ? "Eliminando…" : "Eliminar agente"}</button>
          {memberships.length > 0 && <small id="agent-delete-help">Reasigna los canales a otro agente antes de eliminarlo.</small>}
        </div>
      </header>}
      {mode === "agents" && <div className="agent-switch" role="group" aria-label="Configuración del agente">
        <button aria-pressed={tab === "skills"} onClick={() => setTab("skills")}>Habilidades</button>
        <button aria-pressed={tab === "channels"} onClick={() => setTab("channels")}>Canales</button>
      </div>}
      {mode === "agents" && tab === "skills" && <AgentSkillsEditor key={selected.id}
        apiFetch={apiFetch} endpoint={`${endpoint}/${selected.id}/skills`} available={directory.available_capabilities}/>}
      {mode === "persona" && <PersonaEditor key={selected.id}
        agentId={selected.id} label={selected.name} onSaved={reload} mascot={mascot}/>}
      {mode === "agents" && tab === "channels" && <>
        {wizard && <ChannelWizard key={selected.id} agent={selected} close={() => setWizard(false)}
          onCreated={connection => {
            setDirectory(previous => previous && { ...previous, connections: [...previous.connections, connection] });
            setWizard(false);
            setFeedback({ message: `${channelLabels[connection.provider]} se conectó a ${selected.name}.` });
            reload();
          }}/>}
        <section className="panel managed-channels">
          <header className="managed-channels-heading">
            <h3>Canales de {selected.name}</h3>
            {!wizard && <button className="primary" disabled={deleting} onClick={() => setWizard(true)}>Agregar canal</button>}
          </header>
          {memberships.map(item => <article key={`${item.provider}:${item.connection_name}`}>
            <div><strong>{channelLabels[item.provider]}</strong>
              <small>{item.connection_name} · {channelStatus(item, true)}</small>
            </div>
          </article>)}
          <details>
            <summary>Asignar una conexión existente</summary>
            {directory.connections.filter(item => item.agent_id !== selected.id).map(item => {
              const owner = directory.agents.find(agent => agent.id === item.agent_id);
              return <article key={`${item.provider}:${item.connection_name}`}>
                <div><strong>{channelLabels[item.provider]}</strong>
                  <small>{item.connection_name} · {channelStatus(item, false, owner)}</small>
                </div>
                <button disabled={assigning || deleting} onClick={() => void assign(item)}>
                  Usar {channelLabels[item.provider]} con {selected.name}
                </button>
              </article>;
            })}
          </details>
          <button className="text-button" onClick={onConnections}>Gestionar conexiones principales</button>
        </section>
        {memberships.filter(item => item.running).map(item => <section className="panel skill-binding"
          key={`${item.provider}:${item.connection_name}`}>
          <h3>{channelLabels[item.provider]} · {item.connection_name}</h3>
          <ConversationBridgeConfiguration key={`${item.connection_name}:${bridgeRevision}`}
            apiFetch={apiFetch} channel={item.provider} bot={item.connection_name}/>
        </section>)}
        <ConversationBridgeSettings apiFetch={apiFetch} onSaved={() => setBridgeRevision(value => value + 1)}/>
      </>}
    </>}
  </>;
}
