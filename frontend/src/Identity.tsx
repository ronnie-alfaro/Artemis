import { useEffect, useState } from "react";
import { Judgments, type JudgmentCounts } from "./Judgments";
import "./identity.css";

type Trait = { value: number; low: number; high: number; sensitivity: number; mode: string };
type Config = { enabled: boolean; initiative: string; daily: number; traits: Record<string, Trait> };
type Experience = {
  source?: "mensaje" | "respuesta" | "ambos";
  id: string; at: string; note: string; evidence: string; kind: string; pending: boolean;
  result: string; action: string; mode: string; review: boolean; scope: string;
};
type Profile = {
  judgments?: JudgmentCounts;
  changes?: Record<string, number>;
  config: Config; initial: Config; seed: Config; portrait: string; version: number;
  pillars: Record<string, string[]>; journal: Experience[];
  history: { version: number; reason: string; at: string }[];
};
type Fetch = (path: string, init?: RequestInit) => Promise<Response>;

const dimensions: Record<string, string> = {
  interés: "Qué me interesa", pregunta: "Qué me pregunto", motivación: "Qué me motiva",
  aspiración: "A qué aspiro", opinión: "Qué pienso", límite: "Qué me cuesta",
  aprendizaje: "Qué he aprendido",
};

function Evidence({ event }: { event: Experience }) {
  const origin = event.source && {
    mensaje: "Mensaje recibido", respuesta: "Respuesta de Artemis", ambos: "Mensaje y respuesta",
  }[event.source];
  return <small>{origin || "Cita del turno"} · «{event.evidence}»</small>;
}

function SelfPortrait({ profile }: { profile: Profile }) {
  const [selected, setSelected] = useState("");
  const scopes = [...new Set(profile.journal.map(e => e.scope))];
  const scope = scopes.includes(selected) ? selected : scopes[0];
  const local = profile.journal.filter(e => e.scope === scope);
  const changes = Object.entries(profile.changes ?? {});
  return <section className="identity-portrait" aria-label="Autopercepción">
    <h3>¿Quién soy?</h3>
    <p>{profile.portrait}</p>
    {changes.length > 0 && <details>
      <summary>Cambios desde el inicio · {changes.length}</summary>
      <small>Comparación con la identidad inicial, incluidas las ediciones manuales.</small>
      <ul>{changes.map(([name, delta]) => <li key={name}>
        {name} · {profile.initial.traits[name].value} → {profile.config.traits[name].value}
        <strong> ({delta > 0 ? "+" : ""}{delta})</strong>
      </li>)}</ul>
    </details>}
    {scope ? <>
      <label>Conversación
        <select value={scope} onChange={e => setSelected(e.target.value)}>
          {scopes.map(key => <option key={key} value={key}>
            {key.split(":")[0]} · {key.slice(-8)}
          </option>)}
        </select>
      </label>
      <small>Última reflexión de cada tema en esta conversación. Abre la cita para revisar su origen.</small>
      <div className="identity-facets">
        {Object.entries(dimensions).map(([kind, title]) => {
          const recent = local.find(e => e.kind === kind);
          return recent && <article key={kind}>
            <strong>{title}</strong>
            <p>{recent.note}</p>
            <details><summary>Ver cita · {new Date(recent.at).toLocaleDateString()}</summary>
              <Evidence event={recent}/>
            </details>
          </article>;
        })}
      </div>
    </> : <small>Aún no hay reflexiones registradas para describir mis experiencias.</small>}
  </section>;
}

export function Identity({ agent, apiFetch }: { agent: string; apiFetch: Fetch }) {
  const url = "/api/v1/agent-directory/" + agent + "/identity";
  const [profile, setProfile] = useState<Profile>();
  const [draft, setDraft] = useState<Config>();
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [category, setCategory] = useState("");
  const [group, setGroup] = useState("Agencia");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(url, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw Error();
      const data = await response.json();
      if (controller.signal.aborted) return;
      if (!data.config) throw Error();
      setProfile(data);
      setDraft(data.config);
      setMessage("");
    }).catch(() => {
      if (!controller.signal.aborted) setMessage("No se pudo abrir la identidad.");
    });
    return () => controller.abort();
  }, [url, apiFetch, reload]);

  async function update(action: string, extra: object) {
    setBusy(true);
    try {
      const response = await apiFetch(url, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version: profile?.version, action, ...extra }),
      });
      const data = await response.json();
      if (!response.ok) {
        setMessage(typeof data.detail === "string" ? data.detail : "Revisa los valores y límites.");
        return;
      }
      setProfile(data);
      setDraft(data.config);
      setMessage("Identidad actualizada.");
    } catch {
      setMessage("No se pudo guardar. Vuelve a intentarlo.");
    } finally {
      setBusy(false);
    }
  }

  const refresh = <button disabled={busy} onClick={() => setReload(reload + 1)}>Recargar</button>;
  if (!profile || !draft) return <p role="status">{message || "Cargando identidad…"} {message && refresh}</p>;
  const dirty = JSON.stringify(profile.config) !== JSON.stringify(draft);
  const invalid = Object.entries(draft.traits).find(([, t]) => t.low > t.high ||
    (t.mode === "limitada" && (t.value < t.low || t.value > t.high)));
  const pending = profile.journal.filter(e => e.pending).length;
  function change(name: string, patch: Partial<Trait>) {
    setDraft(d => d && ({ ...d, traits: { ...d.traits, [name]: { ...d.traits[name], ...patch } } }));
    setMessage("");
  }
  return <section className="identity panel">
    <header>
      <div><span className="eyebrow">PERSONA · VERSIÓN {profile.version}</span>
        <h2>Identidad evolutiva</h2></div>
      <label><input type="checkbox" checked={draft.enabled} disabled={busy}
        onChange={e => setDraft({ ...draft, enabled: e.target.checked })}/> Identidad activa</label>
    </header>
    <SelfPortrait profile={profile}/>
    {profile.judgments && <Judgments counts={profile.judgments} apiFetch={apiFetch}
      url={url + "/judgments"} revision={profile.version} />}
    <div className="identity-controls">
      <label>Iniciativas propias
        <select disabled={busy} value={draft.initiative} onChange={e => setDraft({ ...draft, initiative: e.target.value })}>
          <option value="observar">Solo observar</option>
          <option value="actuar">Actuar con Autonomía</option>
        </select>
      </label>
      <label>Reflexiones al día
        <select disabled={busy} value={draft.daily} onChange={e => setDraft({ ...draft, daily: +e.target.value })}>
          {Array.from({ length: 13 }, (_, n) => <option key={n} value={n}>{n || "Pausadas"}</option>)}
        </select>
      </label>
    </div>
    <small>El aprendizaje requiere el puente conversacional y Memoria. Observar registra decisiones sin adelantar envíos. Actuar utiliza el destino y la cuota de Autonomía en Habilidades.</small>
    <div className="identity-pillars">
      {Object.entries(profile.pillars).map(([title, names]) => {
        const score = Math.round(names.reduce((sum, k) => sum + draft.traits[k].value, 0) / names.length);
        return <button key={title} aria-pressed={title === group} onClick={() => setGroup(title)}>
          <strong>{title}</strong><b>{score}</b><progress value={score} max={100}/>
        </button>;
      })}
    </div>
    <small>Fija conserva el valor. Evolutiva permite cambios entre 0 y 100. Limitada aplica tu rango. Supervisada espera tu aprobación. El paso define cuántos puntos cambia cada vez.</small>
    <fieldset disabled={busy}>
      {profile.pillars[group].map(name => {
        const trait = draft.traits[name];
        return <div className="identity-trait" key={name}>
          <div><strong>{name}</strong><small>Inicial {profile.initial.traits[name].value}</small></div>
          <label className="identity-slider">
            <input type="range" min={0} max={100} aria-label={name} value={trait.value}
              onChange={e => change(name, { value: +e.target.value })}/><b>{trait.value}</b>
          </label>
          <select aria-label={"Modo de " + name} value={trait.mode} onChange={e => change(name, { mode: e.target.value })}>
            {["fija", "evolutiva", "limitada", "supervisada"].map(mode =>
              <option key={mode} value={mode}>{mode[0].toUpperCase() + mode.slice(1)}</option>)}
          </select>
          <div className="identity-limits">
            {trait.mode === "limitada" && <>
              <label>Mín.<input type="number" min={0} max={100} aria-label={"Mínimo de " + name} value={trait.low} onChange={e => change(name, { low: +e.target.value })}/></label>
              <label>Máx.<input type="number" min={0} max={100} aria-label={"Máximo de " + name} value={trait.high} onChange={e => change(name, { high: +e.target.value })}/></label>
            </>}
            {trait.mode !== "fija" && <label>Paso<select value={trait.sensitivity} aria-label={"Paso de " + name}
              onChange={e => change(name, { sensitivity: +e.target.value })}>
              {[1, 2, 3, 4, 5].map(n => <option key={n}>{n}</option>)}</select></label>}
          </div>
        </div>;
      })}
    </fieldset>
    {invalid && <p role="alert">Ajusta el rango de {invalid[0]} para incluir su valor.</p>}
    {dirty && pending > 0 && <p role="alert">Guardar reemplazará las propuestas pendientes.</p>}
    <footer>
      <button disabled={busy} onClick={() => setDraft({ ...draft, traits: profile.seed.traits })}>Recalcular rasgos desde PERSONA</button>
      {refresh}
      <button className="primary" disabled={busy || !dirty || !!invalid} onClick={() => update("save", { config: draft })}>Guardar identidad</button>
      <span role="status">{message || (dirty ? "Cambios sin guardar" : "")}</span>
    </footer>
    <details open={pending > 0}>
      <summary>Experiencias y decisiones · {profile.journal.length} · {pending} pendientes</summary>
      {!profile.journal.length && <p>Las reflexiones aparecerán aquí cuando haya evidencia suficiente.</p>}
      {profile.journal.length > 0 && <label>Mostrar <select value={category} onChange={e => setCategory(e.target.value)}>
        <option value="">Todas las experiencias</option>
        {[...new Set(profile.journal.map(e => e.kind))].map(kind => <option key={kind}>{kind}</option>)}
      </select></label>}
      {profile.journal.filter(e => !category || e.kind === category).map(e => <article key={e.id}>
        <small>{new Date(e.at).toLocaleString()} · {e.scope.split(":")[0]} · {e.kind}</small>
        <p>{e.note}</p><Evidence event={e}/>
        <p>{e.result} · {e.action} {e.review && "· " + e.mode}</p>
        {e.pending && <div>
          <button disabled={busy || dirty} onClick={() => update("approve", { event: e.id })}>Aprobar</button>
          <button disabled={busy || dirty} onClick={() => update("reject", { event: e.id })}>Descartar</button>
        </div>}
      </article>)}
    </details>
    <details><summary>Historial de configuración · {profile.history.length}</summary>
      <small>Restaurar recupera rasgos y controles. Las experiencias se conservan y las propuestas pendientes se cierran.</small>
      {profile.history.map(h => <article key={h.version}>
        <p>Versión {h.version} · {new Date(h.at).toLocaleString()} · Cambio posterior · {h.reason}</p>
        <button disabled={busy || dirty} onClick={() => update("restore", { target: h.version })}>Restaurar versión {h.version}</button>
      </article>)}
    </details>
  </section>;
}
