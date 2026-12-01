import { useEffect, useState } from "react";
import { apiFetch, dateTime } from "./api";
import { DashboardMetrics } from "./Dashboard";
import { PageHeader, StatusTag } from "./ui";

export type User = {
  id: string; username: string; role: "admin" | "user"; status: "active" | "pending" | "suspended";
  display_name?: string | null; email?: string | null; country?: string | null;
};
type AuditEvent = { actor: string; subject: string; action: string; occurred_at: string };
type Directory = { users: User[]; events: AuditEvent[] };
const endpoint = "/api/v1/olympus/users";
const labels = { active: "Activa", pending: "Pendiente", suspended: "Suspendida" };
const actions: Record<string, string> = {
  created: "Cuenta preparada", pending: "Volvió a pendiente", suspended: "Cuenta suspendida",
  sessions_revoked: "Otras sesiones revocadas",
  registered: "Perfil registrado con invitación",
};

export async function loadDirectory(signal?: AbortSignal): Promise<Directory> {
  const response = await apiFetch(endpoint, { signal });
  if (!response.ok) throw new Error("No se pudo cargar el directorio de usuarios.");
  return response.json();
}

export function Olympus() {
  const [directory, setDirectory] = useState<Directory | null>(null);
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; error: boolean } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void loadDirectory(controller.signal).then(setDirectory).catch(() => {
      if (!controller.signal.aborted) {
        setFeedback({ text: "No se pudo cargar el directorio de usuarios.", error: true });
      }
    });
    return () => controller.abort();
  }, []);

  const mutate = async (path: string, method: "POST" | "PATCH", success: string, body?: object) => {
    setBusy(true);
    setFeedback(null);
    try {
      const response = await apiFetch(path, {
        method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      if (!response.ok) {
        const { detail } = await response.json();
        throw new Error(typeof detail === "string" ? detail : "Comprueba los datos ingresados.");
      }
      if (path === endpoint) setUsername("");
      setFeedback({ text: success, error: false });
      try {
        setDirectory(await loadDirectory());
      } catch {
        setFeedback({ text: `${success} Recarga la página para actualizar el directorio.`, error: false });
      }
    } catch (error) {
      setFeedback({
        text: error instanceof Error ? error.message : "No se pudo completar la operación.",
        error: true,
      });
    } finally {
      setBusy(false);
    }
  };

  return <>
    <PageHeader title="Usuarios" description="Administra las cuentas y sesiones de Artemis." />
    {feedback && <p role={feedback.error ? "alert" : "status"}>{feedback.text}</p>}
    {directory && <DashboardMetrics label="Resumen de cuentas" metrics={[
      { icon: "agents", label: "Cuentas registradas", value: String(directory.users.length) },
      { icon: "check", label: "Cuentas activas", value: String(directory.users.filter(user => user.status === "active").length) },
      { icon: "clock", label: "Cuentas pendientes", value: String(directory.users.filter(user => user.status === "pending").length) },
    ]}/>}
    <section className="panel olympus-panel">
      <h2>Preparar una cuenta</h2>
      <p>Las cuentas pendientes podrán activarse cuando esté listo el aislamiento por usuario.</p>
      <form className="olympus-controls" onSubmit={event => {
        event.preventDefault();
        if (!busy) void mutate(endpoint, "POST", "Cuenta preparada.", { username: username.trim() });
      }}>
        <label>Nombre de usuario
          <input autoComplete="off" minLength={3} maxLength={32} pattern="[a-z][a-z0-9_\\-]{2,31}"
            required value={username} onChange={event => setUsername(event.target.value)} />
        </label>
        <button className="primary" type="submit" disabled={busy || !directory}>Preparar cuenta</button>
      </form>
    </section>
    <section className="panel olympus-panel">
      <h2>Directorio</h2>
      <p>Para cambiar cuentas o revocar sesiones, inicia sesión de nuevo si han pasado más de 10 minutos.</p>
      {directory && <ul className="olympus-users">
        {directory.users.map(user => <li key={user.id}>
          <div><strong>{user.username}</strong>
            <small>{user.display_name ?? (user.role === "admin" ? "Administrador" : "Usuario")}</small>
            {user.email && <small>{user.email}{user.country && ` · ${user.country}`}</small>}
          </div>
          <StatusTag tone={user.status === "active" ? "good" : "neutral"}>{labels[user.status]}</StatusTag>
          {user.role === "admin" ? (
            <button disabled={busy} onClick={() => void mutate(
              "/api/v1/olympus/sessions/revoke-others", "POST", "Otras sesiones revocadas.",
            )}>Revocar otras sesiones</button>
          ) : <button disabled={busy} onClick={() => void mutate(
            `${endpoint}/${user.id}`, "PATCH", "Estado actualizado.",
            { status: user.status === "suspended" ? "pending" : "suspended" },
          )}>{user.status === "suspended" ? "Volver a pendiente" : "Suspender"} {user.username}</button>}
        </li>)}
      </ul>}
    </section>
    {directory && <section className="panel olympus-panel">
      <h2>Actividad administrativa</h2>
      {directory.events.length ? <ul className="olympus-users">
        {directory.events.map((event, index) => <li key={`${event.occurred_at}-${index}`}>
          <div><strong>{actions[event.action] ?? event.action}</strong><small>{event.actor} → {event.subject}</small></div>
          <time dateTime={event.occurred_at}>{dateTime(event.occurred_at)}</time>
        </li>)}
      </ul> : <p>Aún no hay cambios registrados.</p>}
    </section>}
  </>;
}
