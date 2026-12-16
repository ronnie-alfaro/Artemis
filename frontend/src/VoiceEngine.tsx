import { Dictation } from "./Dictation";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, dateTime } from "./api";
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
type ChatItem = { id: string; created: string; pending?: boolean; ordinal?: number; mode?: string; text: string; reply?: string; transcript?: string; audio?: string; autoplay?: boolean };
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

type Summary = { id: string; title: string; created: string; preview: string; pending: boolean };
type Page = { items: ChatItem[]; more: boolean };
type Speaker = { onSpeaking: (value: boolean) => void };
const avatar = <img className="chat-avatar" src="/images/arty_final.png" alt=""/>;

async function readChats<T>(path: string, signal: AbortSignal): Promise<T> {
  return (await checked(await apiFetch(base + "/chats" + path, { signal }))).json();
}

export function ChatInbox({ onSpeaking }: Speaker) {
  const [chats, setChats] = useState<Summary[]>([]);
  const [selected, select] = useState<string>();
  const [showList, setShowList] = useState(false);
  const [search, setSearch] = useState("");
  const [error, setError] = useState(false);
  const [revision, reload] = useState(0);
  const watching = chats.some(chat => chat.pending);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function refresh() {
      try {
        const list = await readChats<Summary[]>("", signal);
        if (signal.aborted) return;
        setChats(list);
        setError(false);
        select(previous => previous ?? list[0]?.id ?? crypto.randomUUID());
      } catch { if (!signal.aborted) setError(true); }
    }
    void refresh();
    const timer = watching ? window.setInterval(refresh, 5000) : undefined;
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [revision, watching]);
  function open(id: string) {
    select(id);
    setShowList(false);
    setSearch("");
  }
  const active = chats.find(chat => chat.id === selected);
  const filtered = chats.filter(chat => (chat.title + " " + chat.preview).toLowerCase().includes(search.trim().toLowerCase()));
  return <section className="chat-inbox" data-list={showList} aria-label="Conversación">
    <aside className="chat-threads" aria-label="Conversaciones">
      <div className="chat-heading"><h2>Chats</h2>
        <button className="primary" onClick={() => open(crypto.randomUUID())}>＋ Nuevo chat</button>
      </div>
      <input type="search" aria-label="Buscar chats" placeholder="Buscar chats" value={search} onChange={e => setSearch(e.target.value)}/>
      <div className="chat-scroll">
        {filtered.map(chat => <button className="chat-entry" key={chat.id} aria-current={chat.id === selected}
          onClick={() => open(chat.id)}>
          {avatar}<span><b>{chat.title}</b><small>{chat.pending ? "Escribiendo…" : chat.preview}</small>
          <time dateTime={chat.created}>{dateTime(chat.created)}</time></span>
        </button>)}
        {!filtered.length && <p>{search ? "Sin coincidencias" : selected ? "Aquí se guardarán tus chats." : "Cargando chats…"}</p>}
      </div>
    </aside>
    {error && <button className="chat-retry" onClick={() => reload(n => n + 1)}>No se pudo cargar la lista. Reintentar</button>}
    {selected && <VoiceChat key={selected} conversation={selected} saved={!!active} title={active?.title}
      onList={() => setShowList(true)} onChange={() => reload(n => n + 1)} onSpeaking={onSpeaking}/>}
  </section>;
}

export function VoiceChat({ onSpeaking, conversation, saved, title, onList, onChange }: Speaker & {
  conversation?: string; saved?: boolean; title?: string; onList?: () => void; onChange?: () => void;
}) {
  const [id] = useState(() => conversation ?? crypto.randomUUID());
  const [existing] = useState(saved);
  const [content, setContent] = useState("");
  const [items, setItems] = useState<ChatItem[]>([]);
  const [loading, setLoading] = useState(!!saved);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [sending, setSending] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  const urls = useRef<string[]>([]);
  const playing = useRef<HTMLAudioElement | null>(null);
  const playback = useCallback((audio: HTMLAudioElement, active: boolean) => {
    if (active) {
      const previous = playing.current;
      playing.current = audio;
      if (previous && previous !== audio) previous.pause();
    } else if (playing.current === audio) playing.current = null;
    else return;
    onSpeaking(active);
  }, [onSpeaking]);
  const lifetime = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => {
      controller.abort();
      urls.current.forEach(url => URL.revokeObjectURL(url));
      onSpeaking(false);
    };
  }, [onSpeaking]);

  const change = useRef(onChange);
  useEffect(() => { change.current = onChange; }, [onChange]);
  const last = items.at(-1);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [last]);
  async function history(signal: AbortSignal, before?: number) {
    setLoading(true);
    setError("");
    try {
      const page = await readChats<Page>(`/${id}${before ? "?before=" + before : ""}`, signal);
      if (signal.aborted) return;
      const height = log.current?.scrollHeight ?? 0;
      setItems(previous => before ? [...page.items, ...previous] : page.items);
      setMore(page.more);
      if (before) requestAnimationFrame(() => {
        if (log.current) log.current.scrollTop += log.current.scrollHeight - height;
      });
    } catch { if (!signal.aborted) setError("No se pudieron cargar los mensajes."); }
    finally { if (!signal.aborted) setLoading(false); }
  }
  useEffect(() => {
    if (existing || retry) void history(lifetime.current!.signal);
  }, [existing, retry, id]);

  function update(key: string, patch: Partial<ChatItem>) {
    setItems(previous => previous.map(item => item.id === key ? { ...item, ...patch } : item));
  }
  async function loadAudio(key: string, turn: {text: string; mode: string; autoplay: boolean}, signal: AbortSignal) {
    try {
      const response = await checked(await apiFetch(`${base}/turns/${key}/audio`, { signal, method: "POST" }));
      const audio = URL.createObjectURL(await response.blob());
      if (signal.aborted) { URL.revokeObjectURL(audio); return; }
      urls.current.push(audio);
      if (urls.current.length > 3) {
        const oldest = urls.current.shift()!;
        URL.revokeObjectURL(oldest);
        setItems(previous => previous.map(item => item.audio === oldest
          ? { ...item, audio: undefined, reply: item.reply ?? item.transcript } : item));
      }
      update(key, { audio, autoplay: turn.autoplay, transcript: turn.text, pending: false,
        mode: turn.mode, reply: turn.mode === "both" ? turn.text : undefined });
    } catch {
      if (!signal.aborted) update(key, { pending: false, reply: turn.text, mode: "text" });
    }
  }
  const pending = items.find(item => item.pending)?.id;
  useEffect(() => {
    if (!pending || sending) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;
    async function poll(key: string) {
      try {
        const result = await checked(await apiFetch(`${base}/turns/${key}`, { signal }));
        const turn: Turn = await result.json();
        if (signal.aborted) return;
        if (turn.pending) {
          timer = window.setTimeout(() => void poll(key), 2000);
          return;
        }
        if (turn.mode === "text") update(key, { reply: turn.text, pending: false });
        else await loadAudio(key, turn, signal);
        if (!signal.aborted) change.current?.();
      } catch { if (!signal.aborted) setError("No se pudo consultar la respuesta."); }
    }
    void poll(pending);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [pending, sending, retry]);

  async function send() {
    if (!content.trim() || pending || sending || loading || error) return;
    const text = content.trim();
    const key = crypto.randomUUID();
    setSending(true);
    setContent("");
    setItems(previous => [...previous, { id: key, text, created: new Date().toISOString(), pending: true }]);
    try {
      await checked(await apiFetch(base + "/turns", {
        ...json({ id: key, conversation_id: id, content: text }), method: "POST",
      }));
      change.current?.();
    } catch (reason) {
      setItems(previous => previous.filter(item => item.id !== key));
      setContent(text);
      setError(reason instanceof Error ? reason.message : "No se pudo enviar.");
    } finally { setSending(false); }
  }
  return <div className="chat-room">
    <div className="chat-heading">
      <button className="chat-back" onClick={onList}>‹ Chats</button>
      {avatar}<div><b>Artemis</b><small>{pending ? "Escribiendo…" : title || "Nuevo chat"}</small></div>
    </div>
    <div ref={log} role="log" aria-live="polite" className="chat-log">
      {more && <button disabled={loading} onClick={() => void history(lifetime.current!.signal, items[0].ordinal)}>Mensajes anteriores</button>}
      {loading && <p role="status">Cargando mensajes…</p>}
      {!items.length && !loading && !error && <div className="chat-welcome">{avatar}<h2>¿De qué hablamos?</h2>
        <p>Escribe a Artemis para empezar un chat.</p></div>}
      {items.map(item => <article key={item.id}>
        <div className="chat-mine" aria-label="Tú"><p>{item.text}</p><time dateTime={item.created}>{dateTime(item.created)}</time></div>
        {(item.reply || item.audio || item.pending) && <div className="chat-answer" aria-label="Artemis">
          {avatar}<div>
            {item.pending && <span role="status">Escribiendo…</span>}
            {item.reply && <p>{item.reply}</p>}
            {item.audio && <Playback url={item.audio} autoplay={item.autoplay} onSpeaking={playback}/>}
            {item.audio && !item.reply && <details><summary>Transcripción</summary><p>{item.transcript}</p></details>}
            {!item.audio && item.reply && (item.mode === "voice" || item.mode === "both") &&
              <button onClick={() => void loadAudio(item.id, { text: item.reply!, mode: item.mode!, autoplay: true }, lifetime.current!.signal)}>Escuchar respuesta</button>}
          </div>
        </div>}
      </article>)}
    </div>
    {error && <div role="alert">{error} <button onClick={() => { setError(""); setRetry(n => n + 1); }}>Reintentar</button></div>}
    <form className="chat-compose" onSubmit={event => { event.preventDefault(); void send(); }}>
      <Dictation append={words => setContent(value => [value, words].filter(Boolean).join(" ").slice(0, 20000))}/>
      <textarea aria-label="Mensaje" placeholder="Escribe un mensaje…" rows={1} required maxLength={20000} value={content}
        disabled={sending} onChange={event => setContent(event.target.value)}
        onKeyDown={event => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault(); void send();
          }
        }}/>
      <button type="submit" aria-label="Enviar" className="primary" disabled={!!pending || sending || loading || !!error || !content.trim()}>
        <svg width="21" height="21" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M2 3l20 9-20 9 2-8 11-1-11-1z"/></svg>
      </button>
    </form>
  </div>;
}
