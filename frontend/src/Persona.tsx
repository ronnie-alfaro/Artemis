import { useEffect, useState, type FormEvent } from "react";
import type { AgentChannel } from "./Agents";
import { apiFetch } from "./api";
import { PageHeader } from "./ui";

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

  return <section className="panel skill-binding">
    <h2>{label}{profile && ` · ${profile.agent_name}`}</h2>
    {profile && <form className="persona-editor" onSubmit={save}>
      <label htmlFor={`persona-${channel}`}>PERSONA de {label}</label>
      <textarea id={`persona-${channel}`} value={draft} maxLength={8000} disabled={saving}
        onChange={event => { setDraft(event.target.value); setStatus(""); }}/>
      <div className="binding-save">
        <button className="primary" disabled={saving || !draft.trim() || draft.trim() === profile.persona}>
          {saving ? "Guardando…" : "Guardar PERSONA"}
        </button>
      </div>
    </form>}
    <p role="status">{status || (profile ? "" : "Cargando…")}</p>
  </section>;
}

export function Persona() {
  const [channel, setChannel] = useState<AgentChannel>("whatsapp");
  return <>
    <PageHeader eyebrow="AGENTES" title="PERSONA" description="Edita la personalidad y el comportamiento de cada agente."/>
    <div className="agent-switch" role="group" aria-label="Canal del agente">
      <button type="button" aria-pressed={channel === "whatsapp"} onClick={() => setChannel("whatsapp")}>WhatsApp</button>
      <button type="button" aria-pressed={channel === "telegram"} onClick={() => setChannel("telegram")}>Telegram</button>
    </div>
    <PersonaEditor key={channel} channel={channel} label={channel === "whatsapp" ? "WhatsApp" : "Telegram"}/>
  </>;
}
