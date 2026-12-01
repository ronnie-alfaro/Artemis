import { useEffect, useRef, useState, type FormEvent } from "react";
import { countries } from "./signup-countries";
import { Icon } from "./ui";
import "./signup.css";

const endpoint = "/api/v1/auth/signup";

async function detectCountry(signal: AbortSignal): Promise<string> {
  const hint = await fetch(endpoint + "/country", { signal })
    .then(response => response.ok ? response.json() : null)
    .catch(() => null);
  if (countries.some(item => item.code === hint?.country)) return hint.country;
  if (signal.aborted) return "";
  const fallback = await fetch("https://api.country.is/", { signal, credentials: "omit", referrerPolicy: "no-referrer" });
  if (!fallback.ok) return "";
  const { country } = await fallback.json();
  return countries.some(item => item.code === country) ? country : "";
}

export function AccountSignup() {
  const [name, setName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [country, setCountry] = useState("");
  const [invitation, setInvitation] = useState("");
  const [locating, setLocating] = useState(true);
  const [busy, setBusy] = useState(false);
  const [complete, setComplete] = useState(false);
  const [error, setError] = useState("");
  const countryEdited = useRef(false);
  const confirmation = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4500);
    let active = true;
    void detectCountry(controller.signal).then(code => {
      if (active && !countryEdited.current) setCountry(code);
    }).catch(() => undefined).finally(() => {
      window.clearTimeout(timeout);
      if (active) setLocating(false);
    });
    return () => { active = false; window.clearTimeout(timeout); controller.abort(); };
  }, []);

  useEffect(() => {
    if (complete) confirmation.current?.focus();
  }, [complete]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(endpoint, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ display_name: name.trim(), username, email: email.trim(), country,
          invitation: invitation.trim().toUpperCase() }),
      });
      if (!response.ok) {
        const body = response.status === 403 || response.status === 409 || response.status === 422
          ? await response.json().catch(() => null) : null;
        throw new Error(typeof body?.detail === "string" ? body.detail : "No se pudo completar el registro.");
      }
      setInvitation("");
      setComplete(true);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "No se pudo conectar con Artemis.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="signup-screen">
    <section className="signup-art" aria-label="Palacio de Zeus en el Olimpo">
      <div className="signup-world"><Icon name="bolt" size={20}/><span>OLIMPO</span></div>
    </section>
    <section className="signup-panel" aria-labelledby="signup-title">
      <a className="signup-back" href="/">← Volver al inicio de sesión</a>
      {complete ? <div className="signup-complete">
        <span className="signup-emblem"><Icon name="check" size={30}/></span>
        <h1 id="signup-title" ref={confirmation} tabIndex={-1}>Personaje creado</h1>
        <p>{name.trim()}, tu perfil <strong>{username}</strong> quedó pendiente de activación.</p>
        <a className="signup-action" href="/">Volver al inicio de sesión</a>
      </div> : <>
        <header className="signup-heading">
          <span className="signup-emblem"><Icon name="agents" size={28}/></span>
          <div><h1 id="signup-title">Crea tu personaje</h1><p>Registra tu perfil para solicitar acceso a Artemis.</p></div>
        </header>
        <form onSubmit={event => void submit(event)}>
          <div className="signup-fields">
            <label>Nombre completo<input autoComplete="name" required maxLength={80} value={name}
              onChange={event => setName(event.target.value)}/></label>
            <div>
              <label>Nombre de usuario<input autoComplete="username" autoCapitalize="none" required minLength={3}
                maxLength={32} pattern="[a-z][a-z0-9_\-]{2,31}" value={username}
                aria-describedby="signup-username-hint" onChange={event => setUsername(event.target.value.toLowerCase())}/>
              </label>
              <small id="signup-username-hint">Empieza con una letra. Usa de 3 a 32 caracteres.</small>
            </div>
            <label>Correo electrónico<input type="email" autoComplete="email" required maxLength={254} value={email}
              onChange={event => setEmail(event.target.value)}/></label>
            <label>País<select autoComplete="country" required value={country} onChange={event => {
              countryEdited.current = true;
              setCountry(event.target.value);
            }}>
              <option value="">{locating ? "Detectando por IP…" : "Selecciona tu país"}</option>
              {countries.map(item => <option key={item.code} value={item.code}>{item.name}</option>)}
            </select></label>
          </div>
          <label className="signup-invitation"><span><Icon name="bolt" size={17}/> Código de invitación</span>
            <input type="password" required autoComplete="off" spellCheck={false} maxLength={80} value={invitation}
              onChange={event => setInvitation(event.target.value)}/>
          </label>
          {error && <p className="signup-error" role="alert">{error}</p>}
          <button className="signup-action" disabled={busy || !name.trim() || !invitation.trim()}>
            {busy ? "Registrando…" : "Crear personaje"}<Icon name="arrow" size={19}/>
          </button>
        </form>
      </>}
    </section>
  </main>;
}
