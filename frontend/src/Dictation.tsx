import { useEffect, useRef, useState } from "react";

type Recognition = {
  lang: string;
  start(): void;
  abort(): void;
  onresult: (event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
  onerror: () => void;
  onend: () => void;
};
type Recognizer = new () => Recognition;

export function Dictation({ append }: { append: (text: string) => void }) {
  const browser = window as Window & { SpeechRecognition?: Recognizer; webkitSpeechRecognition?: Recognizer };
  const Engine = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
  const current = useRef<Recognition | null>(null);
  const [listening, setListening] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => () => {
    const active = current.current;
    current.current = null;
    active?.abort();
  }, []);
  if (!Engine) return null;
  function toggle() {
    if (current.current) { current.current.abort(); return; }
    if (!Engine) return;
    const mic = new Engine();
    current.current = mic;
    mic.lang = navigator.language.startsWith("es") ? navigator.language : "es-ES";
    mic.onresult = event => {
      if (current.current === mic) append(event.results[0][0].transcript);
    };
    mic.onerror = () => { if (current.current === mic) setFailed(true); };
    mic.onend = () => {
      if (current.current === mic) {
        current.current = null;
        setListening(false);
      }
    };
    setFailed(false);
    setListening(true);
    try { mic.start(); } catch { mic.onerror(); mic.onend(); }
  }
  return <>
    {failed && <small role="alert">Dictado no disponible. Revisa el permiso del micrófono.</small>}
    <button type="button" className="icon-button" aria-pressed={listening}
      aria-label={listening ? "Cancelar dictado" : "Dictar mensaje"} title="Dictado del navegador" onClick={toggle}>
      <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        {listening ? <rect x="5" y="5" width="14" height="14" fill="currentColor"/> :
          <><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v4M8 22h8"/></>}
      </svg>
    </button>
  </>;
}
