import { useEffect, useState } from "react";
import { Icon, PageHeader } from "./ui";
import { AntigravityConfiguration } from "./AntigravityConfiguration";
import { CodexConfiguration } from "./CodexConfiguration";
import { UsenetConfiguration } from "./UsenetConfiguration";
import { skillCatalog, terraquake } from "./skill-catalog";

type Props = { apiFetch: (path: string, init?: RequestInit) => Promise<Response> };

type SkillPresentation = { name: string; description: string };
export function Skills({ apiFetch, initialSkill = "seerr" }: Props & { initialSkill?: string }) {
  const [presentations, setPresentations] = useState<Record<string, SkillPresentation>>({});
  const [displayName, setDisplayName] = useState("");
  const [summary, setSummary] = useState("");
  const [presentationStatus, setPresentationStatus] = useState("");
  useEffect(() => { void apiFetch("/api/v1/skills/presentations").then(async response => {
    if (response.ok) setPresentations(await response.json());
  }).catch(() => setPresentationStatus("No se pudo cargar la presentación.")); }, [apiFetch]);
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
  const visibleSkills = terraquakeAssigned ? [...skillCatalog, terraquake] : skillCatalog;
  const [selectedId, setSelectedId] = useState(initialSkill);
  const selected = visibleSkills.find(skill => skill.id === selectedId) ?? skillCatalog[0];
  const selectedName = presentations[selected.id]?.name ?? selected.name;
  useEffect(() => {
    setDisplayName(presentations[selectedId]?.name ?? selected.name);
    setSummary(presentations[selectedId]?.description ?? selected.description);
  }, [selectedId, selected.name, selected.description, presentations]);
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
  const connectedSettings = ["seerr", "karakeep", "github", "usenet", "codex", "antigravity", "tmdb"].includes(selected.id);

  return <div className="skills-dashboard home-dashboard">
    <PageHeader title="Habilidades" description="Explora lo que Artemis puede hacer con las habilidades asignadas a tus agentes."/>
    <section className="home-card" aria-labelledby="skill-library-title">
      <div className="home-card-heading"><h2 id="skill-library-title">Catálogo de habilidades</h2></div>
      <div className="skill-picker" role="group" aria-label="Elegir habilidad">
        {visibleSkills.map(skill => <button type="button" key={skill.id} aria-pressed={selected.id === skill.id}
          aria-controls="skill-profile" onClick={() => {
            setPresentationStatus("");
            setSelectedId(skill.id);
          }}>
          <span className="home-icon"><Icon name={skill.icon} size={19}/></span>
          <span><strong>{presentations[skill.id]?.name ?? skill.name}</strong><small>{skill.category}</small></span>
        </button>)}
      </div>
    </section>
    <section id="skill-profile" className="home-card skill-profile" aria-labelledby="skill-profile-title">
      <div className="skill-feature">
        <div className="skill-feature-copy">
          <span className="home-icon"><Icon name={selected.icon} size={26}/></span>
          <div><h2 id="skill-profile-title">{selectedName}</h2><p>{selected.description}</p></div>
        </div>
        <div className="skill-connection" role="group" aria-label="Servicio de la habilidad">
          <span><Icon name="agents" size={18}/>Artemis</span>
          <Icon name="arrow" size={17}/>
          <span><Icon name={selected.icon} size={18}/>{selected.service}</span>
        </div>
      </div>
      <h3>Qué puedes hacer</h3>
      <ul className="skill-capability-grid">
        {selected.capabilities.map(capability => <li key={capability.title}>
          <span className="home-icon"><Icon name={capability.icon} size={18}/></span>
          <div><h4>{capability.title}</h4><p>{capability.description}</p></div>
        </li>)}
      </ul>
      {selected.confirmation && <p className="skill-confirmation"><Icon name="check" size={17}/>{selected.confirmation}</p>}
    </section>
    <section className="home-card skill-admin" key={selected.id} aria-labelledby="skill-admin-title">
      <h2 id="skill-admin-title">Ajustes de la habilidad</h2>
      {connectedSettings && <details>
        <summary>{["codex", "antigravity"].includes(selected.id) ? "Conexión y actividad reciente" : "Conexión al servicio"}</summary>
        <ConnectionSettings apiFetch={apiFetch} skillId={selected.id}/>
      </details>}
      <details>
        <summary>Presentación en la ayuda</summary>
        <div className="skill-presentation">
          <label>Nombre<input aria-label="Nombre de la habilidad" maxLength={80} value={displayName} onChange={event => setDisplayName(event.target.value)}/></label>
          <label>Descripción breve<input aria-label="Descripción breve de la habilidad" maxLength={240} value={summary} onChange={event => setSummary(event.target.value)}/></label>
          <button className="primary" disabled={!displayName.trim() || !summary.trim()} onClick={savePresentation}>Guardar presentación</button>
        </div>
      </details>
      {presentationStatus && <p role="status">{presentationStatus}</p>}
    </section>
  </div>;
}

function ConnectionSettings({ apiFetch, skillId }: Props & { skillId: string }) {
  if (skillId === "antigravity") return <AntigravityConfiguration apiFetch={apiFetch}/>;
  if (skillId === "codex") return <CodexConfiguration apiFetch={apiFetch}/>;
  if (skillId === "usenet") return <UsenetConfiguration apiFetch={apiFetch}/>;
  if (skillId === "tmdb") return <p>La conexión de TMDB se configura desde el servidor.</p>;
  return <ServiceConnection apiFetch={apiFetch} skillId={skillId}/>;
}

type SkillConfiguration = { configured: boolean; base_url: string | null; credential_source: string | null; last_test: string | null };

function ServiceConnection({ apiFetch, skillId }: Props & { skillId: string }) {
  const endpoint = `/api/v1/skills/${skillId}/configuration`;
  const [configuration, setConfiguration] = useState<SkillConfiguration | null>(null);
  const [url, setUrl] = useState("");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(endpoint, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error("configuration");
      const value: SkillConfiguration = await response.json();
      if (!controller.signal.aborted) {
        setConfiguration(value);
        setUrl(value.base_url ?? "");
      }
    }).catch(() => { if (!controller.signal.aborted) setError("No se pudo consultar la conexión."); });
    return () => controller.abort();
  }, [apiFetch, endpoint]);

  async function update(test: boolean) {
    setBusy(true);
    setError("");
    try {
      const response = await apiFetch(test ? endpoint + "/test" : endpoint, test ? { method: "POST" } : {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ base_url: url.trim(), api_key: key.trim() }),
      });
      if (!response.ok) throw new Error("configuration");
      setConfiguration(await response.json());
      if (!test) setKey("");
    } catch {
      setError(test ? "No se pudo probar la conexión." : "No se pudo guardar la conexión.");
    } finally {
      setBusy(false);
    }
  }

  const name = skillId === "seerr" ? "Seerr" : "Karakeep";
  return <div className="skill-presentation">
    {configuration && <p>{configuration.configured
      ? `Configurado desde ${configuration.credential_source === "environment" ? "el servidor" : "este panel"}`
      : "Conexión pendiente de configurar"}</p>}
    {skillId === "github" ? <p>La conexión de GitHub se configura desde el servidor.</p> : <>
      <label>URL de {name}<input value={url} onChange={event => setUrl(event.target.value)}/></label>
      <label>Clave de acceso de {name}<input type="password" autoComplete="new-password" value={key}
        placeholder={configuration?.configured ? "Introduce una clave para sustituir la guardada" : undefined}
        onChange={event => setKey(event.target.value)}/></label>
      <div className="config-actions">
        <button className="primary" disabled={busy || !url.trim() || !key.trim()} onClick={() => void update(false)}>Guardar conexión</button>
        <button disabled={busy} onClick={() => void update(true)}>Probar conexión</button>
      </div>
    </>}
    {configuration?.last_test && <p role="status">{configuration.last_test}</p>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
