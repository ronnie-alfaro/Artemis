import { useEffect, useState, type FormEvent } from "react";
import type { AgentChannel } from "./Agents";
import { apiFetch } from "./api";
import { Icon, PageHeader } from "./ui";
import "./persona.css";

const DESCRIPTION_LIMIT = 8000;

function PersonaEditor({ channel, label }: { channel: string; label: string }) {
  const [profile, setProfile] = useState<{ agent_name: string; persona: string }>();
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await apiFetch(`/api/v1/persona/${channel}`, { signal: controller.signal });
        if (response.status === 404) {
          setStatus("Agente sin configurar.");
          return;
        }
        if (!response.ok) throw new Error("load");
        const value = await response.json();
        if (!controller.signal.aborted) {
          setProfile(value);
          setDraft(value.persona);
        }
      } catch {
        if (!controller.signal.aborted) setStatus("No se pudo cargar la PERSONA.");
      }
    })();
    return () => controller.abort();
  }, [channel]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!profile || !draft.trim() || saving) return;
    setSaving(true);
    setStatus("");
    try {
      const response = await apiFetch(`/api/v1/persona/${channel}/${encodeURIComponent(profile.agent_name)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ persona: draft.trim() }),
      });
      if (!response.ok) throw new Error("save");
      const value = await response.json();
      setProfile(value);
      setDraft(value.persona);
      setStatus("PERSONA guardada. Se aplicará al próximo mensaje.");
    } catch {
      setStatus("No se pudo guardar la PERSONA.");
    } finally {
      setSaving(false);
    }
  }

  return <section className="persona-sheet" aria-labelledby="persona-character">
    <figure className="persona-portrait">
      <img src="/images/arty_full_nes.png" width={1024} height={1536} alt="Retrato de Artemis en pixel art"/>
    </figure>
    <div className="persona-details">
      <header className="persona-identity">
        <h2 id="persona-character">Artemis</h2>
        <dl>
          <div><dt>Canal</dt><dd>{label}</dd></div>
          {profile && <div><dt>Agente</dt><dd>{profile.agent_name}</dd></div>}
        </dl>
      </header>
      {profile && <form className="persona-description" onSubmit={save}>
        <label htmlFor={`persona-${channel}`}>Descripción del personaje</label>
        <p id="persona-description-help">Define cómo habla Artemis, cómo actúa y qué debe tener en cuenta al responder.</p>
        <textarea id={`persona-${channel}`} aria-describedby="persona-description-help"
          value={draft} maxLength={DESCRIPTION_LIMIT} disabled={saving}
          onChange={event => { setDraft(event.target.value); setStatus(""); }}/>
        <div className="persona-actions">
          <span className="persona-count">{draft.length.toLocaleString("es-ES")} / {DESCRIPTION_LIMIT.toLocaleString("es-ES")}</span>
          <button className="primary" disabled={saving || !draft.trim() || draft.trim() === profile.persona}>
            <Icon name="check" size={16}/>
            {saving ? "Guardando…" : "Guardar PERSONA"}
          </button>
        </div>
      </form>}
      <p role="status">{status || (profile ? "" : "Cargando…")}</p>
    </div>
  </section>;
}

export function Persona() {
  const [channel, setChannel] = useState<AgentChannel>("whatsapp");
  return <>
    <PageHeader eyebrow="FICHA DE PERSONAJE" title="PERSONA"/>
    <div className="agent-switch persona-channels" role="group" aria-label="Canal del agente">
      <button type="button" aria-pressed={channel === "whatsapp"} onClick={() => setChannel("whatsapp")}>WhatsApp</button>
      <button type="button" aria-pressed={channel === "telegram"} onClick={() => setChannel("telegram")}>Telegram</button>
    </div>
    <PersonaEditor key={channel} channel={channel} label={channel === "whatsapp" ? "WhatsApp" : "Telegram"}/>
  </>;
}
