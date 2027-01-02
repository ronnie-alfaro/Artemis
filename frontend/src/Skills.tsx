import { useEffect, useRef, useState } from "react";
import { AutonomyDirectory } from "./Autonomy";
import { Icon } from "./ui";
import { skillCatalog, terraquake } from "./skill-catalog";

type Props = { apiFetch: (path: string, init?: RequestInit) => Promise<Response> };

const builtIn = [
  { id: "autonomy", name: "Autonomía", icon: "bolt", category: "Revisiones programadas",
    description: "Configurar frecuencia diaria y avisos por WhatsApp o Telegram de tareas pendientes" },
  { id: "introspection", name: "Introspección", icon: "agents", category: "Identidad evolutiva",
    description: "Consultar rasgos, límites, personalidad, historial, propuestas, juicios y correcciones" },
  { id: "conversation", name: "Conversación natural", icon: "agents", category: "Siempre activa",
    description: "Hablar con el agente y responder preguntas" },
] as const;

const isMeta = (id: string) => id === "curiosity" || builtIn.some(item => item.id === id);
const normalize = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

type SkillPresentation = { name: string };
export function Skills({ apiFetch, initialSkill = "seerr" }: Props & { initialSkill?: string }) {
  const [presentations, setPresentations] = useState<Record<string, SkillPresentation>>({});
  useEffect(() => {
    let active = true;
    void apiFetch("/api/v1/skills/presentations").then(async response => {
      if (!response.ok) return;
      const value: Record<string, SkillPresentation> = await response.json();
      if (active) setPresentations(value);
    }).catch(() => undefined);
    return () => { active = false; };
  }, [apiFetch]);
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
  const [regularId, setRegularId] = useState(isMeta(initialSkill) ? "seerr" : initialSkill);
  const [metaId, setMetaId] = useState(isMeta(initialSkill) ? initialSkill : "autonomy");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const mobileToggle = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const picker = list.current;
    const active = picker?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]');
    if (!picker || !active || !picker.clientHeight) return;
    const top = active.getBoundingClientRect().top - picker.getBoundingClientRect().top;
    if (top < 0 || top + active.offsetHeight > picker.clientHeight) {
      picker.scrollTop += top - (picker.clientHeight - active.offsetHeight) / 2;
    }
  }, [selectedId, expanded, query, presentations]);
  const meta = isMeta(selectedId);
  const all = [...builtIn, ...visibleSkills];
  const label = (item: typeof all[number]) => presentations[item.id]?.name ?? item.name;
  const terms = normalize(query.trim()).split(/\s+/);
  const menu = all.filter(item => {
    if (!query.trim()) return isMeta(item.id) === meta;
    const text = normalize([label(item), item.name, item.category, item.description,
      ...("capabilities" in item ? item.capabilities.map(c => c.title + " " + c.description) : []),
    ].join(" "));
    return terms.every(term => text.includes(term));
  }).sort((a, b) => label(a).localeCompare(label(b), "es"));
  const selected = visibleSkills.find(skill => skill.id === selectedId) ?? skillCatalog[0];
  const current = all.find(item => item.id === selectedId) ?? selected;
  const selectedName = label(current);
  function choose(id: string) {
    if (isMeta(id)) setMetaId(id);
    else setRegularId(id);
    setSelectedId(id);
    setQuery("");
    setExpanded(false);
  }
  return <div className="skills-dashboard home-dashboard">
    <header className="skill-header">
      <h1>Habilidades</h1>
      <div className="skill-switch" role="group" aria-label="Tipo de habilidad">
        <button aria-pressed={!meta} onClick={() => choose(regularId)}>
          <Icon name="skills" size={17}/>Habilidades
        </button>
        <button aria-pressed={meta} onClick={() => choose(metaId)}>
          <Icon name="bolt" size={17}/>Meta-habilidades
        </button>
      </div>
    </header>
    <section className="home-card skill-library" aria-label="Catálogo de habilidades">
      <div className="skill-search">
        <Icon name="search" size={18}/>
        <input type="search" aria-label="Buscar habilidades" placeholder="Buscar por nombre o tarea"
          value={query} onChange={event => { setQuery(event.target.value); setExpanded(true); }}
          onKeyDown={event => {
            if (event.key === "Escape") { setQuery(""); setExpanded(false); }
            if (event.key === "Enter" && menu.length && !event.nativeEvent.isComposing) choose(menu[0].id);
          }}/>
      </div>
      <button ref={mobileToggle} className="skill-toggle" aria-expanded={expanded} aria-controls="skill-options"
        onClick={() => setExpanded(!expanded)}>
        {expanded ? "Cerrar lista" : selectedName}<Icon name={expanded ? "close" : "menu"} size={18}/>
      </button>
      <div id="skill-options" className={expanded ? "skill-options open" : "skill-options"}>
        <div className="skill-count" aria-live="polite">
          {query.trim() ? "Resultados" : meta ? "Meta-habilidades" : "Catálogo"} · {menu.length}
        </div>
        <div ref={list} className="skill-picker" role="group" aria-label="Elegir habilidad">
          {menu.map(skill => <button type="button" key={skill.id} aria-pressed={selectedId === skill.id}
            aria-controls="skill-profile" onClick={() => {
              choose(skill.id);
              if (mobileToggle.current?.offsetWidth) mobileToggle.current.focus();
            }}>
            <span className="home-icon"><Icon name={skill.icon} size={19}/></span>
            <span><strong>{label(skill)}</strong><small>{skill.category}</small></span>
            {selectedId === skill.id && <Icon name="check" size={16}/>}
          </button>)}
          {!menu.length && <div className="skill-empty">
            <p>No encontramos esa habilidad.</p>
            <button onClick={() => setQuery("")}>Limpiar búsqueda</button>
          </div>}
        </div>
      </div>
    </section>
    {selectedId === "autonomy" ? <AutonomyDirectory apiFetch={apiFetch}/>
      : selectedId === "introspection" ? <section id="skill-profile" className="home-card skill-profile">
        <h2>Introspección</h2>
        <p>Con Identidad activa, Artemis puede consultar sus rasgos y explicar cómo han cambiado.
          Está integrada y se configura desde PERSONA → Identidad evolutiva.</p>
        <h3>Pregúntale a Artemis</h3>
        <ul className="skill-capability-grid">
          <li><div><h4>Autoconocimiento</h4><p>¿Puedes consultar tu módulo de identidad? ¿Qué rasgos tienes fijos?</p></div></li>
          <li><div><h4>Evolución</h4><p>¿Qué características tuyas han evolucionado más? ¿Qué muestra tu historial de identidad?</p></div></li>
          <li><div><h4>Criterio propio</h4><p>¿Estás conforme con tu personalidad actual? ¿Qué te gustaría cambiar de ti misma y por qué?</p></div></li>
          <li><div><h4>Criterio y aprendizaje</h4><p>¿En qué has cambiado de opinión? ¿Qué corrección tuya ha resistido el paso del tiempo?</p></div></li>
          <li><div><h4>Experiencias</h4><p>¿Qué experiencias han influido en ti? ¿Tienes propuestas pendientes de identidad?</p></div></li>
        </ul>
        <p>La consulta es de solo lectura. Con Memoria habilitada, las reflexiones y propuestas
          proceden de la conversación actual. Los juicios tienen su propio historial. Las sugerencias en el chat
          no modifican la identidad ni aprueban cambios.</p>
      </section>
      : selectedId === "conversation" ? <section id="skill-profile" className="home-card skill-profile">
        <h2>Conversación natural</h2>
        <p>Todos los agentes pueden conversar, responder preguntas y elegir entre sus habilidades asignadas.
          Esta capacidad está siempre activa.</p>
        <p>En la ficha del agente puedes personalizar su forma de hablar y su saludo.</p>
      </section>
      : <section id="skill-profile" className="home-card skill-profile" aria-labelledby="skill-profile-title">
      <div className="skill-feature">
        <div className="skill-feature-copy">
          <span className="home-icon"><Icon name={selected.icon} size={26}/></span>
          <div><small>{selected.category}</small><h2 id="skill-profile-title">{selectedName}</h2><p>{selected.description}</p></div>
        </div>
        <div className="skill-connection" role="group" aria-label="Servicio de la habilidad">
          <span><Icon name="agents" size={18}/>Artemis</span>
          <Icon name="arrow" size={17}/>
          <span><Icon name={selected.icon} size={18}/>{selected.service}</span>
        </div>
      </div>
      <section className="skill-workflow" aria-labelledby="skill-workflow-title">
        <h3 id="skill-workflow-title">{selected.workflow.title}</h3>
        <ol className="skill-workflow-steps">
          {selected.workflow.steps.map((step, index) => <li key={step.title}>
            <span className="skill-number">{index + 1}</span>
            <div><h4>{step.title}</h4><p>{step.description}</p></div>
          </li>)}
        </ol>
      </section>
      <h3>Qué puedes hacer</h3>
      <ul className="skill-capability-grid">
        {selected.capabilities.map(capability => <li key={capability.title}>
          <span className="home-icon"><Icon name={capability.icon} size={18}/></span>
          <div><h4>{capability.title}</h4><p>{capability.description}</p></div>
        </li>)}
      </ul>
      {selected.confirmation && <p className="skill-confirmation"><Icon name="check" size={17}/>{selected.confirmation}</p>}
    </section>}
  </div>;
}
