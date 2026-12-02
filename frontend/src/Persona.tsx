import { useEffect, useRef, useState, type FormEvent } from "react";
import type { AgentChannel } from "./Agents";
import { apiFetch } from "./api";
import { motionProfiles, personaMotion } from "./pixel/persona-motion";
import { agentPersonaPath, type MascotPersona } from "./pixel/useMascotPersona";
import { Icon, PageHeader } from "./ui";
import "./persona.css";

const DESCRIPTION_LIMIT = 8000;
const NAME_LIMIT = 64;
const MAX_PORTRAIT_BYTES = 5 * 1024 * 1024;
type Profile = {
  agent_name: string;
  persona: string;
  display_name: string | null;
  confirm_memory_changes: boolean;
};

async function portraitSource(response: Response): Promise<string> {
  const image = new Blob([await response.arrayBuffer()], { type: "image/webp" });
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = reject;
    reader.readAsDataURL(image);
  });
}

function PersonaPortrait({ path, name }: { path: string; name: string }) {
  const fileInput = useRef<HTMLInputElement>(null);
  const [image, setImage] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [status, setStatus] = useState("");
  const isArtemis = name.toLowerCase() === "artemis";

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await apiFetch(path, { signal: controller.signal });
        if (response.status === 404) return;
        if (!response.ok) throw new Error("load");
        const source = await portraitSource(response);
        if (!controller.signal.aborted) setImage(source);
      } catch {
        if (!controller.signal.aborted) setStatus("No se pudo cargar el retrato.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    })();
    return () => controller.abort();
  }, [path]);

  async function upload(file: File) {
    if (file.size > MAX_PORTRAIT_BYTES) {
      setStatus("La imagen debe pesar como máximo 5 MB.");
      return;
    }
    setUploading(true);
    setStatus("");
    try {
      const response = await apiFetch(path, { method: "PUT", body: file });
      if (response.status === 422) {
        const error = await response.json() as { detail: string };
        setStatus(error.detail);
        return;
      }
      if (!response.ok) throw new Error("upload");
      setImage(await portraitSource(response));
      setStatus("Retrato actualizado.");
    } catch {
      setStatus("No se pudo subir el retrato.");
    } finally {
      setUploading(false);
    }
  }

  return <div className="persona-portrait-editor">
    <figure className="persona-portrait">
      {image ? <img src={image} alt={name ? `Retrato de ${name}` : "Retrato del personaje"}/>
        : isArtemis ? <img src="/images/arty_full_nes.png" width={1024} height={1536}
          alt="Retrato de Artemis en pixel art"/> : <div className="persona-portrait-empty">
          <Icon name="agents" size={36}/>
          <span>Sin retrato</span>
        </div>}
    </figure>
    <input ref={fileInput} type="file" aria-label="Archivo de retrato" hidden
      accept="image/png,image/jpeg,image/webp" onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) void upload(file);
      }}/>
    <button type="button" disabled={loading || uploading} onClick={() => fileInput.current?.click()}>
      {uploading ? "Subiendo…" : image || isArtemis ? "Cambiar imagen" : "Subir imagen"}
    </button>
    <p className="persona-portrait-status" role="status">{status}</p>
  </div>;
}

export function PersonaEditor({ channel, label, agentId, onSaved, mascot }: {
  channel?: AgentChannel;
  label: string;
  agentId?: string;
  onSaved?: () => void;
  mascot?: MascotPersona;
}) {
  const [profile, setProfile] = useState<Profile>();
  const [draft, setDraft] = useState({ name: "", description: "", confirmMemory: true });
  const [status, setStatus] = useState("");
  const [saving, setSaving] = useState(false);
  const path = agentId ? agentPersonaPath(agentId) : `/api/v1/persona/${channel}`;
  const writePath = agentId ? path : `${path}/${encodeURIComponent(profile?.agent_name ?? "")}`;

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await apiFetch(path, { signal: controller.signal });
        if (response.status === 404) {
          setStatus("Agente sin configurar.");
          return;
        }
        if (!response.ok) throw new Error("load");
        const value: Profile = await response.json();
        if (!controller.signal.aborted) {
          setProfile(value);
          setDraft({ name: value.display_name ?? "", description: value.persona,
            confirmMemory: value.confirm_memory_changes ?? true });
        }
      } catch {
        if (!controller.signal.aborted) setStatus("No se pudo cargar la PERSONA.");
      }
    })();
    return () => controller.abort();
  }, [path]);

  const name = draft.name.trim();
  const description = draft.description.trim();
  const valid = Boolean(description && (name || !profile?.display_name));
  const changed = name !== (profile?.display_name ?? "") || description !== profile?.persona
    || draft.confirmMemory !== (profile?.confirm_memory_changes ?? true);


  async function save(event: FormEvent) {
    event.preventDefault();
    if (!profile || !valid || !changed || saving) return;
    setSaving(true);
    setStatus("");
    try {
      const response = await apiFetch(writePath, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ display_name: name || undefined, persona: description,
          confirm_memory_changes: draft.confirmMemory }),
      });
      if (!response.ok) throw new Error("save");
      const value: Profile = await response.json();
      setProfile(value);
      onSaved?.();
      mascot?.saved(path, value.persona);
      setDraft({ name: value.display_name ?? "", description: value.persona,
            confirmMemory: value.confirm_memory_changes ?? true });
      setStatus("PERSONA guardada. Se aplicará al próximo mensaje.");
    } catch {
      setStatus("No se pudo guardar la PERSONA.");
    } finally {
      setSaving(false);
    }
  }

  if (!profile) return <p role="status">{status || "Cargando…"}</p>;
  const animation = motionProfiles[personaMotion(profile.persona)];

  return <section className="persona-sheet" aria-label={`Ficha de ${profile.display_name ?? label}`}>
    <form onSubmit={save}>
      <div className="persona-name">
        <label htmlFor="persona-name">Nombre</label>
        <input id="persona-name" maxLength={NAME_LIMIT} value={draft.name} disabled={saving}
          required={Boolean(profile.display_name)} onChange={event => {
            setDraft({ ...draft, name: event.target.value }); setStatus("");
          }}/>
      </div>
      <div className="persona-layout">
        <PersonaPortrait key={profile.agent_name}
          path={`${writePath}/portrait`}
          name={profile.display_name ?? ""}/>
        <div className="persona-description">
          <label htmlFor="persona-description">Descripción del personaje</label>
          <textarea id="persona-description" value={draft.description} required
            maxLength={DESCRIPTION_LIMIT} disabled={saving}
            onChange={event => {
              setDraft({ ...draft, description: event.target.value }); setStatus("");
            }}/>
          <span className="persona-count">{draft.description.length.toLocaleString("es-ES")} / {DESCRIPTION_LIMIT.toLocaleString("es-ES")}</span>
        </div>
        <aside className="persona-details">
          <h2>Identidad</h2>
          <dl>
            {!agentId && <><dt>Canal</dt><dd>{label}</dd></>}
            <dt>Agente</dt><dd>{agentId ? label : profile.agent_name}</dd>
          </dl>
          {mascot && <>
            <h2>Animación</h2>
            <dl><dt>Estilo</dt><dd>{animation.label}</dd><dt>Gestos</dt><dd>{animation.gesture}</dd></dl>
            {mascot.path === path ? <p>PERSONA activa en la animación.</p>
              : <button type="button" disabled={saving} onClick={() => mascot.select(path, profile.persona)}>
                Usar en la animación
              </button>}
          </>}
        </aside>
      </div>
      <div className="persona-confirmations">
        <label>
          <input type="checkbox" role="switch" checked={draft.confirmMemory} disabled={saving}
            onChange={event => {
              setDraft({ ...draft, confirmMemory: event.target.checked }); setStatus("");
            }}/>
          <span>Pedir confirmación para cambios manuales de memoria</span>
          <span className="persona-switch-track" aria-hidden="true"/>
        </label>
      </div>
      <footer className="persona-actions">
        <p role="status">{status}</p>
        <button className="primary" disabled={saving || !valid || !changed}>
          <Icon name="check" size={16}/>
          {saving ? "Guardando…" : "Guardar PERSONA"}
        </button>
      </footer>
    </form>
  </section>;
}

export function Persona({ mascot }: { mascot?: MascotPersona }) {
  const [channel, setChannel] = useState<AgentChannel>("whatsapp");
  return <>
    <PageHeader title="PERSONA" description="Edita la identidad, el retrato y la personalidad de cada agente."/>
    <div className="agent-switch" role="group" aria-label="Canal del agente">
      <button type="button" aria-pressed={channel === "whatsapp"} onClick={() => setChannel("whatsapp")}>WhatsApp</button>
      <button type="button" aria-pressed={channel === "telegram"} onClick={() => setChannel("telegram")}>Telegram</button>
    </div>
    <PersonaEditor key={channel} channel={channel} label={channel === "whatsapp" ? "WhatsApp" : "Telegram"} mascot={mascot}/>
  </>;
}
