import { useEffect, useState } from "react";
import { StatusTag } from "./ui";

type Fetch = (path: string, init?: RequestInit) => Promise<Response>;
const endpoint = "/api/v1/agent-directory";

export function AutonomyDirectory({ apiFetch }: { apiFetch: Fetch }) {
  const [agents, setAgents] = useState<{ id: string; name: string }[]>();
  const [agent, setAgent] = useState("");
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(endpoint, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw Error();
      const data = await response.json();
      if (!Array.isArray(data.agents)) throw Error();
      setAgents(data.agents);
      setAgent(data.agents[0]?.id ?? "");
    }).catch(() => {
      if (!controller.signal.aborted) setError(true);
    });
    return () => controller.abort();
  }, [apiFetch]);

  return <div id="skill-profile" className="skill-profile">
    <section className="home-card managed-agent-controls">
      <h2>Configuración por agente</h2>
      {error ? <p role="alert">No se pudo abrir el directorio. Verifica tu acceso como propietario.</p>
        : !agents ? <p>Cargando agentes…</p> : !agents.length ? <p>Crea un agente para configurar Autonomía.</p>
        : <label>Agente<select value={agent} onChange={event => setAgent(event.target.value)}>
          {agents.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>}
    </section>
    {agent && <Autonomy key={agent} agent={agent} apiFetch={apiFetch}/>}
  </div>;
}

type ReviewSettings = {
  daily: number;
  conversation?: string;
  due?: string;
  status?: string;
  reviews?: { at: string; status: string; tool?: string; preview?: string }[];
  targets: { conversation: string; label: string }[];
};

export function Autonomy({ agent, apiFetch }: { agent: string; apiFetch: Fetch }) {
  const url = endpoint + "/" + agent + "/autonomy";
  const [settings, setSettings] = useState<ReviewSettings>();
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(url, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw Error();
      const data = await response.json();
      if (Array.isArray(data.targets)) setSettings(data);
      else throw Error();
    }).catch(() => {
      if (!controller.signal.aborted) setNotice("No se pudo cargar Autonomía.");
    });
    return () => controller.abort();
  }, [apiFetch, url]);

  async function save() {
    if (!settings) return;
    setBusy(true);
    try {
      const response = await apiFetch(url, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ daily: settings.daily, conversation: settings.conversation || null }),
      });
      const data = await response.json();
      if (!response.ok) {
        setNotice(typeof data.detail === "string" ? data.detail : "Revisa los datos.");
        return;
      }
      setSettings(data);
      setNotice("Configuración guardada.");
    } catch {
      setNotice("No se pudo guardar.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="home-card managed-agent-controls" aria-label="Autonomía">
    <div className="home-card-heading"><h2>Autonomía</h2><StatusTag tone="neutral">Meta-habilidad</StatusTag></div>
    <p>Retoma proyectos y propone mejoras aunque no haya mensajes nuevos. Si no hay pendientes,
      busca una idea nueva basada en trabajos anteriores. Revisa hasta 60
      intercambios de los últimos 30 días y los recuerdos autorizados. Puede consultar una API
      de lectura o un enlace de documentación o Wikipedia del chat si tiene permiso.
      Sin mensajes nuevos, envía como máximo un avance cada 24 horas.</p>
    {settings && <form onSubmit={event => { event.preventDefault(); void save(); }}>
      <label>Revisiones al día
        <select disabled={busy} value={settings.daily} onChange={event => {
          setSettings({ ...settings, daily: Number(event.target.value), due: undefined });
          setNotice("");
        }}>
          <option value={0}>Desactivada</option>
          {Array.from({ length: 24 }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}
        </select>
      </label>
      <label>Canal y destinatario
        <select disabled={busy || !settings.daily} required value={settings.conversation ?? ""}
          onChange={event => {
            setSettings({ ...settings, conversation: event.target.value, due: undefined, reviews: [] });
            setNotice("");
          }}>
          <option value="">{settings.targets.length ? "Selecciona un chat" : "Sin chats activos"}</option>
          {settings.targets.map(t => <option key={t.conversation} value={t.conversation}>{t.label}</option>)}
        </select>
      </label>
      <button className="primary" disabled={busy}>Guardar autonomía</button>
    </form>}
    {settings?.due && <small>{settings.status} · Próxima revisión {new Date(settings.due).toLocaleString()}</small>}
    {!!settings?.reviews?.length && <section aria-label="Historial de autonomía">
      <h3>Últimas revisiones</h3>
      <ol>{settings.reviews.map(review => <li key={review.at}>
        <time dateTime={review.at}>{new Date(review.at).toLocaleString()}</time>
        <div>{review.status}</div>
        {review.tool && <small>Consulta · {review.tool}</small>}
        {review.preview && <p>{review.preview}</p>}
      </li>)}</ol>
    </section>}
    {notice && <p role="status">{notice}</p>}
  </section>;
}
