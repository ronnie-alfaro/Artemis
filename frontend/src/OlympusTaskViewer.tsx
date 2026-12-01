import { useEffect, useState } from "react";
import { apiFetch, dateTime } from "./api";
import { DashboardMetrics } from "./Dashboard";
import { loadDirectory, type User } from "./Olympus";
import { PageHeader, StatusTag } from "./ui";
import "./olympus-tasks.css";

const sources = {
  codex: "Codex", antigravity: "Antigravity", conversation: "Conversación", reminders: "Tareas programadas",
} as const;
const categories = { error: "Con error", pending: "Pendientes", completed: "Completadas" } as const;
const states: Record<string, string> = {
  queued: "En cola", running: "En ejecución", waiting_skill: "Esperando habilidad",
  active: "Programada", paused: "Pausada", firing: "Enviando aviso", cancelled: "Cancelada",
  completed: "Completada", failed: "Falló", model: "En cola del modelo", skill: "En cola de habilidad",
  executing: "En ejecución", done: "Finalizada",
};
const tones = { error: "warn", pending: "neutral", completed: "good" } as const;
type Source = keyof typeof sources;
type Category = keyof typeof categories;
type Task = {
  id: string; source: Source; category: Category; state: string; request: string;
  channel: string | null; agent: string | null; created_at: string;
};
type Snapshot = {
  groups: { source: Source; totals: Partial<Record<Category, number>>; tasks: Task[] }[];
  incomplete: Source[]; limit: number;
};
type Detail = Task & {
  conversation_id?: string; updated_at?: string; next_check_at?: string; provider?: string;
  delivered?: boolean; result?: string; error?: string; log_reference?: string; mode?: string;
  trigger?: { kind: string; at?: string; tool_name?: string; job_id?: string; skill?: string };
  action?: { capability: string; command: string };
  attempts?: { provider: string; status: string; latency_ms?: string; created_at: string }[];
};

function taskState(task: Task) {
  if (task.state === "done" && task.category === "error") return "Falló";
  return states[task.state] ?? task.state;
}

async function load<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await apiFetch(path, { signal });
  if (!response.ok) throw new Error("No se pudo cargar la información.");
  return response.json();
}

function TaskInspector({ task }: { task: Detail }) {
  const [copyFeedback, setCopyFeedback] = useState("");
  const fields = [
    ["ID de tarea", task.id], ["Estado", taskState(task)], ["Canal", task.channel],
    ["Bot", task.agent], ["ID de conversación", task.conversation_id], ["Modo", task.mode],
    ["Creada", dateTime(task.created_at)],
    ["Última actualización", task.updated_at && dateTime(task.updated_at)],
    ["Próxima revisión", task.next_check_at && dateTime(task.next_check_at)],
    ["Proveedor", task.provider],
    ["Entrega al chat", task.delivered === undefined ? null : task.delivered ? "Enviada" : "Sin registrar"],
    ["Registro del trabajador", task.log_reference],
  ];
  const trigger = task.trigger;
  const triggerLabel = trigger?.at ? dateTime(trigger.at) : trigger?.job_id
    ? `${trigger.skill ?? ""} · ${trigger.job_id}` : trigger?.tool_name;
  const copyId = async () => {
    try {
      await navigator.clipboard.writeText(task.id);
      setCopyFeedback("ID copiado.");
    } catch {
      setCopyFeedback("Selecciona el ID para copiarlo.");
    }
  };
  return <>
    <header className="task-inspector-header">
      <div><h2>{sources[task.source]}</h2><StatusTag tone={tones[task.category]}>
        {categories[task.category]}
      </StatusTag></div>
      <button onClick={() => void copyId()}>Copiar ID</button>
    </header>
    {copyFeedback && <p role="status">{copyFeedback}</p>}
    <dl className="task-facts">
      {fields.filter(([, value]) => value).map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      {triggerLabel && <div><dt>Disparador</dt><dd>{triggerLabel}</dd></div>}
    </dl>
    {task.request && <><h3>Petición</h3><pre>{task.request}</pre></>}
    {task.action && <><h3>Acción · {task.action.capability}</h3><pre>{task.action.command}</pre></>}
    {task.error && <><h3>Error registrado</h3><pre className="task-error">{task.error}</pre></>}
    {task.result && <><h3>{task.category === "error" && !task.error ? "Respuesta del fallo" : "Resultado"}</h3>
      <pre className={task.category === "error" ? "task-error" : undefined}>{task.result}</pre></>}
    {task.category === "error" && !task.result && !task.error && <p className="hint">La tarea no guardó un mensaje de error.</p>}
    {task.log_reference && <p className="hint">
      Usa el ID completo para localizar el registro en el host del trabajador. Revisa el estado antes de repetir una tarea que pudo modificar archivos.
    </p>}
    {!!task.attempts?.length && <><h3>Intentos del proveedor</h3><ul className="task-attempts">
      {task.attempts.map((attempt, index) => <li key={index}>
        <strong>{attempt.provider}</strong><code>{attempt.status}</code>
        {attempt.latency_ms && <small>{attempt.latency_ms} ms</small>}
        <small>{dateTime(attempt.created_at)}</small>
      </li>)}
    </ul></>}
  </>;
}

export function OlympusTaskViewer() {
  const [users, setUsers] = useState<User[]>([]);
  const [userId, setUserId] = useState("");
  const [directoryError, setDirectoryError] = useState(false);
  const [draft, setDraft] = useState("");
  const [prefix, setPrefix] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [queueError, setQueueError] = useState(false);
  const [selected, setSelected] = useState<Task | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [detailError, setDetailError] = useState(false);
  const endpoint = `/api/v1/olympus/users/${userId}/tasks`;

  useEffect(() => {
    const controller = new AbortController();
    void loadDirectory(controller.signal).then(value => {
      if (!controller.signal.aborted) setUsers(value.users);
    }).catch(() => {
      if (!controller.signal.aborted) setDirectoryError(true);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!userId) return;
    const controller = new AbortController();
    void load<Snapshot>(`${endpoint}?prefix=${encodeURIComponent(prefix)}`, controller.signal).then(value => {
      if (!controller.signal.aborted) setSnapshot(value);
    }).catch(() => {
      if (!controller.signal.aborted) setQueueError(true);
    });
    return () => controller.abort();
  }, [endpoint, prefix, refresh, userId]);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    void load<Detail>(`${endpoint}/${selected.source}/${selected.id}`, controller.signal).then(value => {
      if (!controller.signal.aborted) setDetail(value);
    }).catch(() => {
      if (!controller.signal.aborted) setDetailError(true);
    });
    return () => controller.abort();
  }, [endpoint, selected, refresh]);

  const clearSelection = () => {
    setSelected(null);
    setDetail(null);
    setDetailError(false);
  };
  const reload = () => {
    setQueueError(false);
    setDetailError(false);
    setRefresh(value => value + 1);
  };
  const hasTasks = snapshot?.groups.some(group => group.tasks.length > 0);

  return <>
    <PageHeader title="Tareas" description="Consulta las colas y el detalle de las tareas por usuario." />
    <section className="panel task-controls" aria-label="Filtros de tareas">
      <label>Usuario
        <select value={userId} disabled={!users.length} onChange={event => {
          setUserId(event.target.value);
          setDraft("");
          setPrefix("");
          setSnapshot(null);
          setQueueError(false);
          clearSelection();
        }}>
          <option value="">{directoryError ? "Directorio no disponible" : "Selecciona un usuario"}</option>
          {users.map(user => <option key={user.id} value={user.id}>{user.username}</option>)}
        </select>
      </label>
      {userId && <>
        <form onSubmit={event => {
          event.preventDefault();
          if (draft.trim() !== prefix) {
            setPrefix(draft.trim());
            setSnapshot(null);
            clearSelection();
          }
          reload();
        }}>
          <label>ID o prefijo
            <input value={draft} onChange={event => setDraft(event.target.value)}
              placeholder="3750f7e1" pattern="[0-9A-Fa-f\-]*" maxLength={36} />
          </label>
          <button type="submit">Buscar</button>
        </form>
        <button onClick={reload}>Actualizar</button>
      </>}
    </section>
    {directoryError && <p role="alert">No se pudo cargar el directorio de usuarios.</p>}
    {!userId && !directoryError && <p className="hint">Selecciona un usuario para ver sus agentes y sus colas.</p>}
    {userId && !snapshot && !queueError && <p role="status">Cargando tareas…</p>}
    {queueError && <p role="alert">No se pudo cargar la cola. Usa «Actualizar» para reintentar.</p>}
    {snapshot && !hasTasks && <p className="hint">{prefix
      ? "No se encontraron tareas con ese ID." : "Este usuario no tiene tareas registradas."}</p>}
    {!!snapshot?.incomplete.length && <p role="alert">
      Algunos registros de {snapshot.incomplete.map(source => sources[source]).join(", ")} no se pudieron leer.
    </p>}
    {snapshot && hasTasks && <DashboardMetrics label="Resumen de tareas" metrics={[
      { icon: "clock", label: "Tareas pendientes", value: String(snapshot.groups.reduce((total, group) => total + (group.totals.pending ?? 0), 0)) },
      { icon: "check", label: "Tareas completadas", value: String(snapshot.groups.reduce((total, group) => total + (group.totals.completed ?? 0), 0)) },
      { icon: "bell", label: "Tareas con error", value: String(snapshot.groups.reduce((total, group) => total + (group.totals.error ?? 0), 0)) },
    ]}/>}
    {snapshot && hasTasks && <div className="task-layout">
      <section className="panel task-tree" aria-label="Agentes y colas">
        {snapshot.groups.map(group => <details key={group.source} open={group.tasks.length > 0}>
          <summary><strong>{sources[group.source]}</strong>
            <small>{Object.values(group.totals).reduce((sum, count) => sum + count, 0)}</small>
          </summary>
          <div className="task-branches">
            {(Object.keys(categories) as Category[]).map(category => {
              const tasks = group.tasks.filter(task => task.category === category);
              const count = group.totals[category] ?? 0;
              return <details key={category} open={category === "error" && count > 0}>
                <summary><StatusTag tone={tones[category]}>{categories[category]}</StatusTag><small>{count}</small></summary>
                {tasks.length ? <ul>{tasks.map(task => <li key={task.id}>
                  <button aria-pressed={selected?.id === task.id && selected.source === task.source}
                    onClick={() => {
                      if (selected === task) return;
                      setDetail(null);
                      setDetailError(false);
                      setSelected(task);
                    }}>
                    <span>{task.request || "Tarea sin descripción"}</span>
                    <small><code>{task.id.slice(0, 8)}</code> · {taskState(task)} · {dateTime(task.created_at)}</small>
                  </button>
                </li>)}</ul> : <p className="hint">Sin tareas en este estado.</p>}
                {count > tasks.length && <p className="hint">Se muestran las {snapshot.limit} más recientes. Busca por ID para ver otra.</p>}
              </details>;
            })}
          </div>
        </details>)}
      </section>
      <section className="panel task-inspector" aria-label="Detalle de tarea">
        {!selected && <p className="hint">Abre una rama y selecciona una tarea para revisar su detalle.</p>}
        {selected && !detail && !detailError && <p role="status">Cargando detalle…</p>}
        {detailError && <p role="alert">No se pudo cargar el detalle. Usa «Actualizar» para reintentar.</p>}
        {detail && <TaskInspector key={`${detail.source}/${detail.id}`} task={detail} />}
      </section>
    </div>}
  </>;
}
