import { useEffect, useState } from "react";
import { AutonomyDirectory } from "./Autonomy";
import { Icon, PageHeader } from "./ui";
import { skillCatalog, terraquake } from "./skill-catalog";

type Props = { apiFetch: (path: string, init?: RequestInit) => Promise<Response> };

const workflowIcons = ["channels", "bolt", "check"] as const;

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
  const meta = ["autonomy", "conversation", "curiosity"].includes(selectedId);
  const menu = meta ? [
    { id: "autonomy", name: "Autonomía", icon: "bolt", category: "Revisiones programadas" },
    { id: "conversation", name: "Conversación natural", icon: "agents", category: "Siempre activa" },
    ...visibleSkills.filter(skill => skill.id === "curiosity"),
  ] as const : visibleSkills.filter(skill => skill.id !== "curiosity");
  const selected = visibleSkills.find(skill => skill.id === selectedId) ?? skillCatalog[0];
  const selectedName = presentations[selected.id]?.name ?? selected.name;
  return <div className="skills-dashboard home-dashboard">
    <PageHeader title="Habilidades" description="Explora las habilidades y configura las capacidades propias de tus agentes."/>
    <section className="home-card" aria-labelledby="skill-library-title">
      <h2 id="skill-library-title">Catálogo de habilidades</h2>
      <div className="agent-switch" role="group" aria-label="Tipo de habilidad">
        <button aria-pressed={!meta} onClick={() => setSelectedId("seerr")}>Habilidades</button>
        <button aria-pressed={meta} onClick={() => setSelectedId("autonomy")}>Meta-habilidades</button>
      </div>
      <div className="skill-picker" role="group" aria-label="Elegir habilidad">
        {menu.map(skill => <button type="button" key={skill.id} aria-pressed={selectedId === skill.id}
          aria-controls="skill-profile" onClick={() => setSelectedId(skill.id)}>
          <span className="home-icon"><Icon name={skill.icon} size={19}/></span>
          <span><strong>{presentations[skill.id]?.name ?? skill.name}</strong><small>{skill.category}</small></span>
        </button>)}
      </div>
    </section>
    {selectedId === "autonomy" ? <AutonomyDirectory apiFetch={apiFetch}/>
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
          <div><h2 id="skill-profile-title">{selectedName}</h2><p>{selected.description}</p></div>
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
            <span className="home-icon"><Icon name={workflowIcons[index]} size={19}/></span>
            <div><h4>{step.title}</h4><p>{step.description}</p></div>
            {index < selected.workflow.steps.length - 1 && <Icon className="skill-workflow-arrow" name="arrow" size={16}/>}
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
