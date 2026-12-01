import { useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "./api";
import { ContextMetricCharts } from "./ContextMetricCharts";
import { DashboardMetrics } from "./Dashboard";
import { Icon, PageHeader, StatusTag } from "./ui";
import "./context-builder.css";

type Policy = { priority: number; minimum: number; maximum: number; enabled: boolean; compression: string; recovery: string };
type Value = string | number | boolean | null;
type Settings = Record<string, Value | Record<string, Policy>> & { components: Record<string, Policy> };
type Revision = { revision: number; updated_at: string };
type Configuration = { config: Partial<Settings>; defaults: Settings; revisions: Revision[];
  providers: Record<string, string>; agents: Record<string, string>; internal_auth_configured: boolean; bridge_enabled: boolean };
type Section = { name: string; source: string; tokens: number; reason: string; priority: number };
type Preview = { sections: Section[]; estimated_tokens: number; input_budget: number; baseline_tokens: number;
  capabilities: string[]; prompt: string; runtime_enabled: boolean; persona_revision: string };
type Metric = { provider: string; channel: string; bot: string; conversation: string; created_at: string;
  values: { estimated_tokens?: number | null; baseline_tokens?: number | null; context_ms: number; latency_ms: number;
    fallback: boolean; cache_hit: boolean; summary_generated: boolean; memory_candidates: number;
    status: string; estimated_cost?: number; sections: { name: string; tokens: number }[];
    usage?: { input_tokens: number; output_tokens: number; cached_input_tokens?: number } } };
type SettingField = [key: string, label: string, options?: string[]];

const base = "/api/v1/context-builder";
const general: SettingField[] = [
  ["enabled", "Activar Context Builder"], ["mode", "Optimización", ["conservador", "equilibrado", "agresivo", "personalizado"]],
  ["budget", "Presupuesto total"], ["response_reserve", "Reserva de respuesta"],
  ["tool_reserve", "Reserva de herramientas"], ["safety_margin", "Margen de seguridad"],
  ["fallback", "Fallback", ["legacy", "basic"]], ["metrics", "Guardar métricas"], ["cache", "Caché local"],
  ["adaptive_calibration", "Calibrar con mediciones reales"], ["bytes_per_token", "Bytes por token estimado"], ["input_price_per_million", "Tarifa de entrada por millón"],
  ["output_price_per_million", "Tarifa de salida por millón"],
];
const history: SettingField[] = [
  ["recent_turns", "Turnos recientes"], ["summarize_after", "Umbral de resumen"],
  ["summary_size", "Tamaño máximo del resumen"], ["semantic_memory", "Recuperación semántica"],
  ["max_memories", "Máximo de recuerdos"], ["memory_threshold", "Umbral de relevancia"],
  ["memory_recency", "Peso de la recencia"], ["deduplicate", "Deduplicar recuerdos"],
];
const tools: SettingField[] = [
  ["dynamic_tools", "Selección dinámica"], ["include_dependencies", "Incluir dependencias autorizadas"], ["max_tools", "Máximo de candidatas"],
  ["tool_threshold", "Coincidencias mínimas"], ["full_catalog_fallback", "Ampliar al catálogo autorizado"],
];
const persona: SettingField[] = [["persona_policy", "Política de inclusión",
  ["ADAPTIVE", "CORE_ONLY", "CORE_PLUS_RELEVANT_EXTENDED", "FULL_PERSONA"]]];
const names: Record<string, string> = { core: "PERSONA Core", extended: "PERSONA Extended", history: "Historial",
  summary: "Resumen", memory: "Memoria", tools: "Herramientas", operations: "Operaciones", additional: "Contexto adicional" };
const decisions: Record<string, string> = {
  protected: "Protegido", included: "Incluido", partially_included: "Inclusión parcial",
  not_relevant_disabled_or_budget: "Omitido",
};
const sourceLabels: Record<string, string> = {
  agent_persona_or_channel: "PERSONA del agente o canal", authorized_turn: "Turno autorizado",
  agent_persona: "PERSONA del agente", bridge_turns: "Historial del puente",
  bridge_context_summaries: "Resúmenes del puente", agent_memory: "Memoria del agente",
  authorized_catalog: "Catálogo autorizado", turn: "Turno actual",
};
const format = new Intl.NumberFormat("es", { maximumFractionDigits: 1 });
const views = [
  { id: "simulate", label: "Simulador", icon: "bolt" },
  { id: "settings", label: "Configuración", icon: "settings" },
  { id: "metrics", label: "Métricas", icon: "clock" },
] as const;

async function request<T>(path: string, data?: unknown, method = "POST"): Promise<T> {
  const response = await apiFetch(base + path, data === undefined ? undefined : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const value = await response.json();
  if (!response.ok) throw new Error(typeof value.detail === "string" ? value.detail : "No se pudo completar la solicitud.");
  return value as T;
}

function ConfigFields({ fields, defaults, value, update, inherited }: {
  fields: SettingField[]; defaults: Settings; value: Partial<Settings>;
  update: (key: string, value?: Value) => void; inherited: boolean;
}) {
  return <div className="context-fields">{fields.map(([key, label, options]) => {
    const existing = value[key] as Value | undefined;
    const current = existing === undefined ? defaults[key] as Value : existing;
    return <div key={key}>
      <label>{label}{options ? <select value={String(current)} onChange={event => update(key, event.target.value)}>
        {options.map(option => <option key={option}>{option}</option>)}</select>
        : typeof current === "boolean" ? <input type="checkbox" checked={current} onChange={event => update(key, event.target.checked)}/>
          : <input type="number" step="any" value={typeof current === "number" ? current : ""}
            onChange={event => update(key, event.target.value === "" ? null : Number(event.target.value))}/>}</label>
      {inherited && (existing === undefined
        ? <button type="button" onClick={() => update(key, current)}>Heredado · personalizar</button>
        : <button type="button" onClick={() => update(key)}>Restaurar herencia</button>)}
    </div>;
  })}</div>;
}

function Metrics({ rows }: { rows: Metric[] }) {
  const [group, setGroup] = useState("día");
  const [chartGroup, setChartGroup] = useState("");
  const groupKey = (row: Metric) => group === "proveedor" ? row.provider
    : group === "agente" ? `${row.channel} · ${row.bot}`
    : group === "conversación" ? row.conversation : row.created_at.slice(0, 10);
  const groups = new Map<string, { attempts: number; estimated: number; baseline: number; actual: number;
    comparable: number; output: number; measured: number; cached: number; cost: number; overallMs: number; contextMs: number;
    fallbacks: number; failures: number; summaries: number; memories: number; localHits: number }>();
  for (const row of rows) {
    const key = groupKey(row);
    const point = groups.get(key) ?? { attempts: 0, estimated: 0, baseline: 0, comparable: 0, actual: 0, output: 0, measured: 0,
      cached: 0, cost: 0, overallMs: 0, contextMs: 0, fallbacks: 0, failures: 0, summaries: 0,
      memories: 0, localHits: 0 };
    const sample = row.values;
    point.attempts++;
    point.estimated += sample.estimated_tokens ?? 0;
    if (sample.baseline_tokens != null && sample.estimated_tokens != null) {
      point.baseline += sample.baseline_tokens;
      point.comparable += sample.estimated_tokens;
    }
    if (sample.usage) {
      point.measured++;
      point.actual += sample.usage.input_tokens;
      point.output += sample.usage.output_tokens;
      point.cached += sample.usage.cached_input_tokens ?? 0;
    }
    point.cost += sample.estimated_cost ?? 0;
    point.overallMs += sample.latency_ms;
    point.contextMs += sample.context_ms;
    point.fallbacks += Number(sample.fallback);
    point.failures += Number(sample.status !== "ok");
    point.summaries += Number(sample.summary_generated);
    point.memories += sample.memory_candidates;
    point.localHits += Number(sample.cache_hit);
    groups.set(key, point);
  }
  const peak = Math.max(1, ...[...groups.values()].map(point => Math.max(point.estimated, point.actual)));
  const selectedGroup = groups.has(chartGroup) ? chartGroup : "";
  const samples = rows.filter(row => !selectedGroup || groupKey(row) === selectedGroup);
  const measured = samples.filter(row => row.values.usage).length;
  return <section className="panel context-metrics"><h2>Métricas de producción</h2><div className="context-metric-filters">
    <label>Agrupar por <select value={group} onChange={event => { setGroup(event.target.value); setChartGroup(""); }}>
    {["día", "proveedor", "agente", "conversación"].map(item => <option key={item}>{item}</option>)}</select></label>
    {groups.size > 0 && <label>Mostrar <select value={selectedGroup} onChange={event => setChartGroup(event.target.value)}>
      <option value="">Todos los grupos</option>
      {[...groups.keys()].map(key => <option key={key}>{key}</option>)}
    </select></label>}
    </div>
    {groups.size > 0 ? <>
      <DashboardMetrics label="Resumen de métricas" metrics={[
        { icon: "bolt", label: "Intentos registrados", value: format.format(samples.length) },
        { icon: "check", label: "Con medición del proveedor", value: format.format(measured) },
        { icon: "clock", label: "Tiempo medio de armado", value: `${format.format(samples.reduce((total, row) => total + row.values.context_ms, 0) / samples.length)} ms` },
      ]}/>
      <ContextMetricCharts samples={samples.map(row => row.values)} names={names}/>
    </>
      : <p>Todavía no hay muestras.</p>}
    {[...groups.entries()].filter(([key]) => !selectedGroup || key === selectedGroup).map(([key, point]) => <article className="context-sample" key={key}>
      <h3>{key}</h3>
      <label>Entrada estimada · {point.estimated}<meter max={peak} value={point.estimated}/></label>
      {point.measured > 0 && <label>Entrada reportada · {point.actual}<meter max={peak} value={point.actual}/></label>}
      <p>{point.attempts} intentos · {point.measured} con medición real · Salida reportada {point.output} · Caché del proveedor {point.cached} · Caché local {point.localHits}</p>
      {point.baseline > 0 && <p>Ahorro estimado {(100 * (1 - point.comparable / point.baseline)).toFixed(1)}% · Base estimada {point.baseline}</p>}
      <p>Contexto {(point.contextMs / point.attempts).toFixed(1)} ms por intento · Total {(point.overallMs / point.attempts).toFixed(1)} ms por intento · {point.fallbacks} fallbacks · {point.failures} fallos</p>
      <p>{point.summaries} resúmenes · {point.memories} recuerdos candidatos{point.cost > 0 ? ` · Coste estimado ${point.cost.toFixed(6)}` : ""}</p>
    </article>)}
  </section>;
}

function SimulationResult({ preview, pending }: { preview: Preview | null; pending: boolean }) {
  return <section className="panel context-result" aria-labelledby="context-result-title" aria-busy={pending}>
    <header className="home-card-heading">
      <h2 id="context-result-title">Resultado de la simulación</h2>
      <span className="home-icon"><Icon name="skills"/></span>
    </header>
    {pending ? <p className="context-result-empty" role="status">Armando el contexto de prueba…</p>
      : !preview ? <p className="context-result-empty">Simula un mensaje para ver qué se incluiría y cómo se reparte el presupuesto.</p>
      : <>
        <div className="context-result-meta">
          <StatusTag tone={preview.runtime_enabled ? "good" : "neutral"}>
            {preview.runtime_enabled ? "Optimización activa en el puente" : "Optimización desactivada en el puente"}
          </StatusTag>
          <small>Revisión de PERSONA {preview.persona_revision}</small>
        </div>
        <dl className="context-budget">
          <div><dt>Entrada estimada</dt><dd>{format.format(preview.estimated_tokens)} tokens</dd></div>
          <div><dt>Presupuesto de entrada</dt><dd>{format.format(preview.input_budget)} tokens</dd></div>
          <div><dt>Disponible tras el armado</dt><dd>{format.format(Math.max(0, preview.input_budget - preview.estimated_tokens))} tokens</dd></div>
        </dl>
        <progress className="context-budget-progress" aria-label="Uso del presupuesto de entrada"
          value={Math.min(preview.estimated_tokens, preview.input_budget)} max={Math.max(1, preview.input_budget)}/>
        <ContextMetricCharts samples={[preview]} names={names}/>
        <div className="context-result-details">
          <h3>Decisiones por componente</h3>
          <ul className="context-components">
            {preview.sections.map(section => <li key={section.name}>
              <div>
                <strong>{names[section.name] ?? section.name}</strong>
                <small>{sourceLabels[section.source] ?? section.source.replaceAll("_", " ")} · Prioridad {section.priority}</small>
              </div>
              <span>{format.format(section.tokens)} tokens</span>
              <StatusTag tone={section.reason === "included" || section.reason === "protected" ? "good" : "neutral"}>
                {decisions[section.reason] ?? section.reason.replaceAll("_", " ")}
              </StatusTag>
            </li>)}
          </ul>
          {preview.sections.some(section => section.reason === "not_relevant_disabled_or_budget") &&
            <small>El simulador informa un motivo conjunto para las omisiones: relevancia, reglas de inclusión o presupuesto.</small>}
        </div>
        <details className="context-result-details">
          <summary>Capacidades candidatas · {preview.capabilities.length}</summary>
          {preview.capabilities.length ? <ul className="context-capabilities">
            {preview.capabilities.map(capability => <li key={capability}><code>{capability}</code></li>)}
          </ul> : <p>No se seleccionaron capacidades.</p>}
        </details>
        <details className="context-result-details">
          <summary>Ver el contexto completo de la simulación</summary>
          <pre>{preview.prompt}</pre>
        </details>
      </>}
  </section>;
}

export function ContextBuilder() {
  const [view, setView] = useState<typeof views[number]["id"]>("simulate");
  const [scope, setScope] = useState("global");
  const [loadedScope, setLoadedScope] = useState("");
  const [config, setConfig] = useState<Configuration | null>(null);
  const [settings, setSettings] = useState<Partial<Settings>>({});
  const [channelChoice, setChannel] = useState("whatsapp");
  const [providerChoice, setProvider] = useState("codex");
  const [conversations, setConversations] = useState<{ conversation: string }[]>([]);
  const [conversation, setConversation] = useState("");
  const [message, setMessage] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [simulating, setSimulating] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [metrics, setMetrics] = useState<Metric[] | null>(null);
  const [metricsError, setMetricsError] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const query = `?scope=${encodeURIComponent(scope)}`;
  const channel = config?.agents[channelChoice] ? channelChoice : Object.keys(config?.agents ?? {})[0] ?? "";
  const provider = config?.providers[providerChoice] ? providerChoice : Object.keys(config?.providers ?? {})[0] ?? "";
  const hasConfiguration = config !== null;
  const run = async (action: () => Promise<void>) => {
    setError(""); setNotice("");
    try { await action(); }
    catch (failure) { setError((failure as Error).message); }
  };
  const load = async (query: string) => {
    const next = await request<Configuration>("/settings" + query);
    setConfig(next); setSettings(next.config); setLoadedScope(query);
  };
  useEffect(() => {
    let active = true;
    void request<Configuration>("/settings" + query).then(next => {
      if (active) { setConfig(next); setSettings(next.config); setLoadedScope(query); }
    }).catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [query]);
  useEffect(() => {
    if (!config?.agents[channel]) return;
    let active = true;
    void request<{ conversation: string }[]>("/conversations/" + channel).then(list => {
      if (active) setConversations(list);
    }).catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [channel, config?.agents[channel]]);
  useEffect(() => {
    if (!hasConfiguration) return;
    let active = true;
    const refresh = () => void request<Metric[]>("/metrics")
      .then(rows => { if (active) { setMetrics(rows); setMetricsError(""); } })
      .catch(failure => { if (active) setMetricsError(failure.message); });
    refresh();
    const timer = window.setInterval(refresh, 15_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [hasConfiguration]);

  const update = (key: string, value?: Value) => setSettings(previous => {
    const next = { ...previous };
    if (value === undefined) delete next[key]; else next[key] = value;
    return next;
  });
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (loadedScope !== query || savingSettings || simulating) return;
    setSavingSettings(true);
    void run(async () => {
      await request("/settings" + query, settings, "PUT");
      await load(query);
      setPreview(null);
      setNotice("Configuración guardada.");
    }).finally(() => setSavingSettings(false));
  };
  function simulate(event: FormEvent) {
    event.preventDefault();
    if (simulating || savingSettings || !config?.internal_auth_configured || !channel || !provider || !message.trim()) return;
    setPreview(null);
    setSimulating(true);
    void run(async () => {
      setPreview(await request<Preview>("/simulate", { channel, provider, message, conversation: conversation || null }));
    }).finally(() => setSimulating(false));
  }
  return <div className="context-dashboard home-dashboard">
    <PageHeader title="Context Builder" description="Inspecciona cómo Artemis arma el contexto de un mensaje antes de enviarlo al proveedor.">
      {config && <StatusTag tone={config.internal_auth_configured ? "good" : "warn"}>
        {config.internal_auth_configured ? "Autenticación del puente configurada" : "Autenticación del puente pendiente"}
      </StatusTag>}
    </PageHeader>
    {error && <p className="context-feedback" role="alert">{error}</p>}
    {notice && <p className="context-feedback" role="status">{notice}</p>}
    {!config && !error && <p role="status">Cargando Context Builder…</p>}
    {config && <>
      <div className="context-navigation" role="group" aria-label="Vistas de Context Builder">
        {views.map(item => <button type="button" key={item.id} aria-pressed={view === item.id}
          aria-controls={`context-${item.id}`} onClick={() => setView(item.id)}>
          <Icon name={item.icon} size={18}/>{item.label}
        </button>)}
      </div>
      <div id="context-settings" hidden={view !== "settings"}>
        <form className="panel context-panel" onSubmit={save}>
          <header className="home-card-heading">
            <div><h2>Políticas de armado</h2><p>Define las reglas globales o personalízalas por agente y proveedor.</p></div>
            <span className="home-icon"><Icon name="settings"/></span>
          </header>
          <label className="context-scope">Ámbito <select value={scope} disabled={savingSettings} onChange={event => setScope(event.target.value)}>
            <option value="global">Global</option>
            {Object.entries(config.agents).map(([key, bot]) => <option key={key} value={`agent:${key}:${bot}`}>{key} · {bot}</option>)}
            {Object.entries(config.providers).map(([key, label]) => <option key={key} value={`provider:${key}`}>{label}</option>)}
          </select></label>
          <fieldset className="context-policy-groups" disabled={loadedScope !== query || savingSettings || simulating}>
            {[{ fields: general, label: "General" }, { fields: persona, label: "PERSONA" },
              { fields: history, label: "Historial y memoria" }, { fields: tools, label: "Herramientas" }].map(({ fields, label }) =>
              <details key={label} open={label === "General"}><summary>{label}</summary>
                <ConfigFields fields={fields} defaults={config.defaults} value={settings} update={update} inherited={scope !== "global"}/>
              </details>)}
            <details><summary>Prioridades y presupuestos por componente</summary><div className="context-table" tabIndex={0} role="region" aria-label="Presupuestos por componente"><table>
              <thead><tr>{["Componente", "Prioridad", "Mínimo", "Máximo", "Activación", "Compresión", "Recuperación", "Ámbito"].map(item => <th key={item}>{item}</th>)}</tr></thead>
              <tbody>{Object.entries(config.defaults.components).map(([key, defaults]) => {
                const item = { ...defaults, ...settings.components?.[key] };
                const mandatory = key === "core" || key === "operations";
                const edit = <K extends keyof Policy>(field: K, value: Policy[K]) =>
                  setSettings(previous => ({ ...previous, components: { ...previous.components, [key]: { ...item, [field]: value } } }));
                return <tr key={key}><th scope="row">{names[key]}{mandatory && <small>Protegido</small>}</th>
                  {(["priority", "minimum", "maximum"] as const).map(field => <td key={field}><input aria-label={`${names[key]} ${field}`}
                    type="number" min={0} value={item[field]} disabled={mandatory && (key === "operations" || field !== "maximum")}
                    onChange={event => edit(field, Number(event.target.value))}/></td>)}
                  <td><input aria-label={`${names[key]} activo`} type="checkbox" checked={item.enabled} disabled={mandatory}
                    onChange={event => edit("enabled", event.target.checked)}/></td>
                  <td><select aria-label={`${names[key]} compresión`} value={item.compression} disabled={mandatory}
                    onChange={event => edit("compression", event.target.value)}><option value="select">Seleccionar</option><option value="omit">Omitir</option></select></td>
                  <td><select aria-label={`${names[key]} recuperación`} value={item.recovery} disabled={mandatory}
                    onChange={event => edit("recovery", event.target.value)}><option value="relevant">Relevante</option><option value="always">Siempre</option><option value="never">Nunca</option></select></td>
                  <td>{settings.components?.[key] ? <button type="button" onClick={() => setSettings(previous => {
                    const components = { ...previous.components }; delete components[key];
                    return { ...previous, components };
                  })}>Heredar</button> : "Heredado"}</td>
                </tr>;
              })}</tbody>
            </table></div></details>
            <details><summary>Revisiones de configuración</summary>
              {config.revisions.length === 0 && <p>No hay revisiones para este ámbito.</p>}
              {config.revisions.map(item => <p className="context-revision" key={item.revision}>
              <span>#{item.revision} · {new Date(item.updated_at).toLocaleString()}</span><button type="button" onClick={() => {
                setSavingSettings(true);
                void run(async () => {
                  await request("/settings/restore" + query, { revision: item.revision });
                  await load(query);
                  setPreview(null);
                  setNotice("Revisión restaurada.");
                }).finally(() => setSavingSettings(false));
              }}>Restaurar</button></p>)}
            </details>
          </fieldset>
          <button className="primary" disabled={loadedScope !== query || savingSettings || simulating}>{savingSettings ? "Guardando…" : "Guardar configuración"}</button>
        </form>
      </div>
      <div id="context-simulate" className="context-simulation" hidden={view !== "simulate"}>
        <form className="panel context-panel context-composer" onSubmit={simulate}>
          <header className="home-card-heading"><h2>Mensaje de prueba</h2><span className="home-icon"><Icon name="channels"/></span></header>
          <p>La simulación usa las políticas guardadas del agente y del proveedor.</p>
          {!config.internal_auth_configured && <p role="status">Configura ARTEMIS_CONTEXT_TOKEN para habilitar la simulación.</p>}
          <fieldset className="context-simulation-fields" disabled={simulating}>
            <label>Agente <select value={channel} onChange={event => {
              setPreview(null); setConversations([]); setConversation(""); setChannel(event.target.value);
            }}>
              {!config.agents[channel] && <option value={channel}>Selecciona un agente</option>}
              {Object.entries(config.agents).map(([key, label]) => <option key={key} value={key}>{key} · {label}</option>)}
            </select></label>
            <label>Proveedor <select value={provider} onChange={event => { setProvider(event.target.value); setPreview(null); }}>
              {!provider && <option value="">Sin proveedores registrados</option>}
              {Object.entries(config.providers).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
            <label>Conversación <select value={conversation} onChange={event => { setConversation(event.target.value); setPreview(null); }}>
              <option value="">Nueva conversación</option>
              {conversations.map(item => <option key={item.conversation}>{item.conversation}</option>)}</select></label>
            <label>Mensaje de prueba <textarea rows={5} required maxLength={10000} value={message}
              onChange={event => { setMessage(event.target.value); setPreview(null); }}/></label>
          </fieldset>
          <button className="primary" disabled={simulating || savingSettings || !config.internal_auth_configured || !channel || !provider || !message.trim()}>
            <Icon name="bolt" size={17}/>{simulating ? "Simulando…" : "Simular contexto"}
          </button>
        </form>
        <SimulationResult preview={preview} pending={simulating}/>
      </div>
      <div id="context-metrics" hidden={view !== "metrics"}>
        {config.bridge_enabled === false && <p role="status">El puente conversacional está desactivado.</p>}
        {metricsError && <p role="alert">{metricsError}</p>}
        {metrics ? <Metrics rows={metrics}/> : !metricsError && <p role="status">Consultando métricas…</p>}
      </div>
    </>}
  </div>;
}
