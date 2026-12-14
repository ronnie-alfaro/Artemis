import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";
import "./voice-engine.css";

const base = "/api/v1/speech";
const numericOptions = [
  ["length_scale", "Escala de velocidad", 0.5, 2, 0.01],
  ["noise_scale", "Noise scale", 0, 1.5, 0.001],
  ["noise_w", "Noise width", 0, 1.5, 0.01],
  ["sentence_silence", "Pausa entre frases (s)", 0, 2, 0.05],
  ["volume", "Volumen", 0.05, 2, 0.05],
  ["pitch", "Tono (semitonos)", -6, 6, 0.5],
  ["max_chars", "Límite de caracteres", 100, 8000, 1],
  ["timeout_seconds", "Tiempo máximo (s)", 5, 120, 1],
] as const;
const toggles = [
  ["enabled", "Activar Piper"], ["web", "Respuestas en web"],
  ["whatsapp", "Respuestas en WhatsApp"], ["autoplay", "Reproducción automática en web"],
] as const;
type Options = Record<typeof numericOptions[number][0], number>
  & Record<typeof toggles[number][0], boolean>
  & { voice: string; response_mode: "on_request" | "always" };
type Status = { options: Options; voices: string[]; configured: boolean; ffmpeg: boolean };
type Turn = { pending: true } | {
  pending: false; text: string; mode: "text" | "voice" | "both"; autoplay: boolean;
};
type ChatItem = { id: string; text: string; reply?: string; transcript?: string; audio?: string; autoplay?: boolean };
const json = (value: unknown): RequestInit => ({
  headers: { "Content-Type": "application/json" }, body: JSON.stringify(value),
});

async function checked(response: Response) {
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === "string" ? data.detail : "Artemis no pudo completar la operación.");
  }
  return response;
}

function Playback({ url, autoplay, onSpeaking }: {
  url: string; autoplay?: boolean; onSpeaking?: (audio: HTMLAudioElement, value: boolean) => void;
}) {
  const ref = useRef<HTMLAudioElement>(null);
  const stop = () => { if (ref.current) onSpeaking?.(ref.current, false); };
  useEffect(() => {
    const audio = ref.current;
    return () => { if (audio) onSpeaking?.(audio, false); };
  }, [onSpeaking, url]);
  return <div className="voice-player">
    <audio ref={ref} src={url} controls autoPlay={autoplay} preload="metadata" aria-label="Respuesta de voz de Artemis"
      onPlaying={event => onSpeaking?.(event.currentTarget, true)} onPause={stop} onEnded={stop} onError={stop}
      onWaiting={stop} onEmptied={stop} onSeeking={stop}/>
    <div className="voice-player-actions">
      <button type="button" onClick={() => {
        if (ref.current) {
          ref.current.currentTime = 0;
          void ref.current.play().catch(stop);
        }
      }}>Reproducir de nuevo</button>
      <label>Volumen <input type="range" min={0} max={1} step={0.05} defaultValue={1}
        onChange={event => { if (ref.current) ref.current.volume = event.target.valueAsNumber; }}/></label>
      <a href={url} download="artemis.wav">Descargar audio</a>
    </div>
  </div>;
}

export function VoiceEngine() {
  const [status, setStatus] = useState<Status>();
  const [options, setOptions] = useState<Options>();
  const [sample, setSample] = useState("Hola, soy Artemis. Esta es mi voz.");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    let active = true;
    apiFetch(`${base}/status`).then(checked).then(response => response.json())
      .then(value => { if (active) { setStatus(value); setOptions(value.options); } })
      .catch(() => { if (active) setNotice("No pude consultar el motor de voz."); });
    return () => { active = false; };
  }, []);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);

  async function save(test: boolean) {
    setBusy(true);
    setNotice("");
    try {
      const response = await checked(await apiFetch(`${base}/configuration`, { ...json(options), method: "PUT" }));
      const value: Status = await response.json();
      setStatus(value);
      setOptions(value.options);
      if (test) {
        const audio = await checked(await apiFetch(`${base}/synthesize`, {
          ...json({ text: sample, format: "wav" }), method: "POST",
        }));
        setUrl(URL.createObjectURL(await audio.blob()));
      }
      setNotice("Configuración guardada.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "No pude guardar la voz.");
    } finally { setBusy(false); }
  }

  return <section className="panel voice-panel">
    <h1>Voice Engine</h1>
    {status && <p>Piper · {status.configured ? "Modelo local disponible" : "Modelo sin instalar"}
      {" · "}{status.ffmpeg ? "FFmpeg disponible" : "FFmpeg sin instalar"}</p>}
    {options && <form onSubmit={event => {
      event.preventDefault();
      void save((event.nativeEvent as SubmitEvent).submitter?.id === "test-artemis-voice");
    }}>
      <div className="voice-fields">
        <label>Modelo<select value={options.voice} onChange={event => setOptions({ ...options, voice: event.target.value })}>
          {[...new Set([options.voice, ...status!.voices])].map(voice => <option key={voice}>{voice}</option>)}
        </select></label>
        <label>Modo de respuesta<select value={options.response_mode} onChange={event =>
          setOptions({ ...options, response_mode: event.target.value === "always" ? "always" : "on_request" })}>
          <option value="on_request">Cuando se solicite</option><option value="always">Siempre</option>
        </select></label>
        {numericOptions.map(([key, label, min, max, step]) => <label key={key}>{label}
          <input required type="number" min={min} max={max} step={step} value={Number.isNaN(options[key]) ? "" : options[key]}
            onChange={event => setOptions({ ...options, [key]: event.target.valueAsNumber })}/>
        </label>)}
        {toggles.map(([key, label]) => <label key={key} className="voice-toggle">
          <input type="checkbox" checked={options[key]} onChange={event => setOptions({ ...options, [key]: event.target.checked })}/>{label}
        </label>)}
      </div>
      <label>Texto de prueba<textarea value={sample} maxLength={options.max_chars}
        onChange={event => setSample(event.target.value)}/></label>
      <div className="voice-player-actions">
        <button type="submit" className="primary" disabled={busy}>Guardar</button>
        <button type="submit" id="test-artemis-voice" disabled={busy || !sample.trim() || !options.enabled}>Guardar y probar voz</button>
      </div>
    </form>}
    {notice && <p role="status">{notice}</p>}
    {url && <Playback url={url}/>}
  </section>;
}

export function VoiceChat({ onSpeaking }: { onSpeaking: (value: boolean) => void }) {
  const [conversation] = useState(() => crypto.randomUUID());
  const [content, setContent] = useState("");
  const [items, setItems] = useState<ChatItem[]>([]);
  const [busy, setBusy] = useState(false);
  const urls = useRef<string[]>([]);
  const playing = useRef<HTMLAudioElement | null>(null);
  const playback = useCallback((audio: HTMLAudioElement, active: boolean) => {
    if (active) {
      const previous = playing.current;
      playing.current = audio;
      if (previous && previous !== audio) previous.pause();
    } else if (playing.current === audio) {
      playing.current = null;
    } else return;
    onSpeaking(active);
  }, [onSpeaking]);
  const current = useRef<AbortController | null>(null);
  useEffect(() => () => {
    current.current?.abort();
    urls.current.forEach(url => URL.revokeObjectURL(url));
    onSpeaking(false);
  }, [onSpeaking]);

  async function send() {
    if (!content.trim() || busy) return;
    const text = content.trim();
    const id = crypto.randomUUID();
    const controller = new AbortController();
    const { signal } = controller;
    current.current = controller;
    setBusy(true);
    setContent("");
    setItems(previous => [...previous, { id, text }]);
    const update = (message: Partial<ChatItem>) => setItems(previous =>
      previous.map(item => item.id === id ? { ...item, ...message } : item));
    try {
      await checked(await apiFetch(`${base}/turns`, {
        ...json({ id, conversation_id: conversation, content: text }), signal, method: "POST",
      }));
      for (let attempt = 0; attempt < 240 && !signal.aborted; attempt++) {
        const result = await checked(await apiFetch(`${base}/turns/${id}`, { signal }));
        const turn: Turn = await result.json();
        if (turn.pending) {
          await new Promise(resolve => window.setTimeout(resolve, 2000));
          continue;
        }
        if (turn.mode === "text") { update({ reply: turn.text }); return; }
        try {
          const response = await checked(await apiFetch(`${base}/turns/${id}/audio`, { signal, method: "POST" }));
          const audio = URL.createObjectURL(await response.blob());
          if (signal.aborted) { URL.revokeObjectURL(audio); return; }
          urls.current.push(audio);
          if (urls.current.length > 3) {
            const oldest = urls.current.shift();
            if (oldest) {
              URL.revokeObjectURL(oldest);
              setItems(previous => previous.map(item => item.audio === oldest
                ? { ...item, audio: undefined, reply: item.reply ?? item.transcript } : item));
            }
          }
          update({ audio, autoplay: turn.autoplay, transcript: turn.text, reply: turn.mode === "both" ? turn.text : undefined });
        } catch {
          if (!signal.aborted) update({ reply: `No pude preparar el audio. Te lo dejo por escrito.\n\n${turn.text}` });
        }
        return;
      }
      if (!signal.aborted) update({ reply: "La conversación sigue pendiente. No pude obtener la respuesta a tiempo." });
    } catch (error) {
      if (!signal.aborted) update({ reply: error instanceof Error ? error.message : "La respuesta no está disponible." });
    } finally { if (!signal.aborted) setBusy(false); }
  }

  return <section className="panel voice-panel">
    <h1>Conversación con Artemis</h1>
    <div role="log" aria-live="polite" className="voice-conversation">
      {items.map(item => <article key={item.id}>
        <p><strong>Tú</strong>{" "}{item.text}</p>
        {item.reply && <p><strong>Artemis</strong>{" "}{item.reply}</p>}
        {item.audio && <Playback url={item.audio} autoplay={item.autoplay} onSpeaking={playback}/>}
        {item.audio && !item.reply && <details><summary>Transcripción</summary><p>{item.transcript}</p></details>}
      </article>)}
      {busy && <p role="status">Artemis está respondiendo…</p>}
    </div>
    <form onSubmit={event => { event.preventDefault(); void send(); }}>
      <label>Mensaje<textarea required maxLength={20000} value={content} onChange={event => setContent(event.target.value)}/></label>
      <button type="submit" className="primary" disabled={busy || !content.trim()}>Enviar</button>
    </form>
  </section>;
}
