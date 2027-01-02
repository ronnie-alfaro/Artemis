import { useEffect, useId, useState } from "react";
import "./judgments.css";

export type JudgmentCounts = {
  total: number; disputed: number; corrected: number; consolidated: number; proposals: number;
};
type Entry = {
  id: string; at: string; event: string; position: string; reason: string; confidence: number | null;
  evidence: string; source: "mensaje" | "respuesta" | "ambos"; trait: string; impact: string;
  pending_at_time: boolean;
};
type Review = {
  baseline: string; day: number; at: string; outcome: string; support: number; objections: number;
};
type Thread = {
  id: string; topic: string; scope: string; status: string; events: Entry[]; reviews: Review[];
  due: string | null;
};
type Page = { items: Thread[]; total: number };
type Props = {
  url: string; counts: JudgmentCounts; revision: number;
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>;
};
const states = ["En observación", "Con respaldo", "En revisión", "Inconcluso", "Consolidado", "Retirado", "Propuesta"];
const kinds: Record<string, string> = {
  juicio: "Juicio inicial", corrección: "Corrección", contradicción: "Contradicción",
  respaldo: "Respaldo", retiro: "Retiro", propuesta: "Propuesta de mejora",
};
const source = { respuesta: "Respuesta de Artemis", mensaje: "Mensaje recibido", ambos: "Mensaje y respuesta" };
const date = (value: string) => new Date(value).toLocaleDateString("es", { day: "numeric", month: "short", year: "numeric" });

function Timeline({ thread }: { thread: Thread }) {
  const entries = [...thread.events, ...thread.reviews].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const positions = thread.events.filter(e => e.position);
  const latest = positions[positions.length - 1];
  return <details className="judgment-topic">
    <summary>
      <strong>{thread.topic}</strong> <span className="judgment-state">{thread.status}</span>
      <small>{thread.scope.split(":")[0]} · {thread.scope.slice(-8)} · {date(thread.events[0].at)}
        {thread.due && " · Próxima revisión " + date(thread.due)}</small>
    </summary>
    {positions.length > 1 && <div className="judgment-change">
      <div><small>Antes</small>{positions[positions.length - 2].position}</div>
      <div><small>{thread.status === "Retirado" ? "Última postura retirada" : "Después"}</small>{latest.position}</div>
    </div>}
    <ol className="judgment-timeline">
      {entries.map(item => "day" in item ? <li key={item.baseline + item.day} className="judgment-review">
        <small>{date(item.at)} · Revisión a {item.day} días</small>
        <strong>{item.outcome}</strong>
        <small>{item.support || item.objections
          ? item.support + (item.support === 1 ? " respaldo" : " respaldos") + " · "
            + item.objections + (item.objections === 1 ? " contradicción" : " contradicciones")
          : "Sin evidencia nueva en este periodo."}</small>
      </li> : <li key={item.id}>
        <small>{date(item.at)} · {kinds[item.event]}
          {item.confidence !== null && " · Confianza estimada " + item.confidence + "%"}</small>
        {item.position && <strong>{item.position}</strong>}
        <p>{item.reason}</p>
        {item.trait && <small>{item.trait} · {item.impact}{item.pending_at_time && " · Sujeto a aprobación en ese momento"}</small>}
        <details>
          <summary>Ver evidencia</summary>
          <p>{source[item.source]} · «{item.evidence}»</p>
          <small>Turno {item.id} · {new Date(item.at).toLocaleString("es")}</small>
        </details>
      </li>)}
    </ol>
  </details>;
}

export function Judgments({ counts, url, apiFetch, revision }: Props) {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState("");
  const [kind, setKind] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page>();
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    setError(false);
    setPage(undefined);
    const controller = new AbortController();
    const params = new URLSearchParams({ offset: String(offset), status, kind, search });
    const timer = window.setTimeout(async () => {
      try {
        const response = await apiFetch(url + "?" + params, { signal: controller.signal });
        if (!response.ok) throw Error();
        const result: Page = await response.json();
        if (!controller.signal.aborted) setPage(result);
      } catch {
        if (!controller.signal.aborted) setError(true);
      }
    }, search ? 220 : 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [open, url, apiFetch, revision, offset, status, kind, search, retry]);

  return <section aria-label="Criterio y aprendizaje" className="judgments">
    <header>
      <h3>Criterio y aprendizaje</h3>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        {open ? "Ocultar historial" : "Ver historial de juicios"}
      </button>
    </header>
    <div className="judgment-counts">
      <span><b>{counts.corrected}</b> Con correcciones</span>
      <span><b>{counts.disputed}</b> En revisión</span>
      <span><b>{counts.consolidated}</b> {counts.consolidated === 1 ? "Consolidado" : "Consolidados"}</span>
      <span><b>{counts.proposals}</b> {counts.proposals === 1 ? "Propuesta" : "Propuestas"}</span>
    </div>
    <small>Seguimiento a los 7, 30 y 90 días desde cada postura. Sin evidencia nueva, la revisión queda inconclusa.</small>
    <div id={id} hidden={!open}>
      <div className="judgment-filters">
        <label>Buscar tema<input type="search" maxLength={90} value={search}
          onChange={e => { setSearch(e.target.value); setOffset(0); }} /></label>
        <label>Estado del juicio<select value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}>
          <option value="">Todos los estados</option>
          {states.map(s => <option key={s}>{s}</option>)}
        </select></label>
        <label>Contiene<select value={kind} onChange={e => { setKind(e.target.value); setOffset(0); }}>
          <option value="">Todos los eventos</option>
          {Object.entries(kinds).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select></label>
      </div>
      {error ? <p role="alert">No se pudo abrir el historial. <button onClick={() => setRetry(retry + 1)}>Reintentar</button></p>
        : !page ? <p role="status">Consultando juicios…</p>
        : !page.items.length ? <p>{counts.total ? "Sin resultados para estos filtros." : "Aún no hay juicios registrados. El historial empieza con una reflexión que cite una postura de Artemis."}</p>
        : <>
          {page.items.map(thread => <Timeline key={thread.id} thread={thread}/>)}
          {(offset > 0 || page.total > 10) && <div className="identity-controls">
            <button disabled={!offset} onClick={() => setOffset(offset - 10)}>Anterior</button>
            <span>{offset + 1}–{offset + page.items.length} de {page.total}</span>
            <button disabled={offset + page.items.length >= page.total} onClick={() => setOffset(offset + 10)}>Siguiente</button>
          </div>}
        </>}
      <details className="judgment-guide">
        <summary>Cómo se evalúa una postura</summary>
        <small>La confianza es una estimación de Artemis. Una contradicción deja la postura en revisión.
          Corregirla reinicia el seguimiento y conserva su historia. Para consolidarla se necesitan 90 días,
          dos respaldos separados al menos una semana, uno a partir del día 30, y ninguna contradicción.
          Las propuestas de mejora se registran aparte y no se puntúan.</small>
      </details>
    </div>
  </section>;
}
