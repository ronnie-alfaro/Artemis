import { useState } from "react";

export interface AccountIdentity {
  username: string;
  role: "admin" | "user";
}

export function AccountSignIn({ onAuthenticated }: {
  onAuthenticated: (identity: AccountIdentity) => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: username.trim(), password }),
      });
      if (response.status === 429) {
        setError("Demasiados intentos. Espera unos minutos antes de volver a intentar.");
      } else if (!response.ok) {
        setError("No se pudo iniciar sesión. Comprueba tu usuario y contraseña.");
      } else {
        const { user } = await response.json();
        sessionStorage.removeItem("artemis_admin_token");
        onAuthenticated(user);
      }
    } catch {
      setError("No se pudo conectar con Artemis.");
    } finally {
      setPassword("");
      setBusy(false);
    }
  };

  return (
    <main className="sign-in">
      <section className="panel">
        <div className="login-brand"><img src="/images/arty_final.png" alt="" /><span>ARTEMIS</span></div>
        <h1>Inicia sesión</h1>
        <form onSubmit={event => { event.preventDefault(); if (!busy) void submit(); }}>
          <label>Usuario
            <input autoComplete="username" maxLength={64} required value={username}
              onChange={event => setUsername(event.target.value)} />
          </label>
          <label>Contraseña
            <input type="password" autoComplete="current-password" maxLength={256} required
              value={password} onChange={event => setPassword(event.target.value)} />
          </label>
          <button className="primary" disabled={busy || !username.trim() || !password}>
            {busy ? "Entrando…" : "Entrar a Artemis"}
          </button>
        </form>
        {error && <p role="alert">{error}</p>}
        <a className="signup-entry" href="/signup">Tengo una invitación</a>
      </section>
    </main>
  );
}
