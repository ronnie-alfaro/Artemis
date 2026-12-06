import { useEffect, useState } from "react";
import { apiFetch } from "./api";
import { SubstackDiscussion } from "./SubstackDiscussion";

type Project = {
  project_id: string;
  revision: number;
  saved_at: string;
  title: string;
  state: string;
  premise: string;
  draft?: string;
};

type WorkshopStatus = {
  connection: "configured" | "unconfigured";
  workshop_available: boolean;
  projects: Project[];
};

const connectionMessages: Record<string, string> = {
  wrong_account: "La sesión pertenece a otra cuenta.",
  rejected: "Substack rechazó la sesión.",
  rate_limited: "Substack limitó las solicitudes.",
  unavailable: "Substack no respondió correctamente.",
  invalid: "La sesión o la respuesta de Substack tiene un formato inesperado.",
  unconfigured: "Conexión sin configurar",
};

const states: Record<string, string> = {
  idea: "Idea", drafting: "En escritura", revision: "En revisión",
  ready: "Terminado", abandoned: "Abandonado",
};

export function Substack() {
  const [status, setStatus] = useState<WorkshopStatus>();
  const [projectId, setProjectId] = useState("");
  const [revisions, setRevisions] = useState<Project[]>();
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    setRevisions(undefined);
    const path = projectId ? `/projects/${projectId}` : "";
    void apiFetch(`/api/v1/substack${path}`, { signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error(String(response.status));
        return response.json();
      })
      .then(data => {
        if (controller.signal.aborted) return;
        if (projectId) setRevisions(data);
        else setStatus(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("No se pudo consultar el taller literario.");
      });
    return () => controller.abort();
  }, [projectId]);

  const [verified, setVerified] = useState(false);
  const [verification, setVerification] = useState("");
  const [verifying, setVerifying] = useState(false);

  async function verifyConnection() {
    setVerifying(true);
    setVerification("");
    setVerified(false);
    try {
      const response = await apiFetch("/api/v1/substack/verify", { method: "POST" });
      if (!response.ok) throw new Error(String(response.status));
      const result = await response.json();
      setVerified(result.state === "verified");
      setVerification(result.state === "verified"
        ? `Sesión verificada para @${result.handle}`
        : connectionMessages[result.state] ?? "No se pudo verificar la sesión.");
    } catch {
      setVerification("No se pudo verificar la sesión.");
    } finally {
      setVerifying(false);
    }
  }

  const current = revisions?.[0];
  return <section aria-labelledby="substack-title">
    <h1 id="substack-title">Substack</h1>
    {status?.connection === "configured" ? <>
      <p role="status">{verification || "Sesión configurada, pendiente de verificar"}</p>
      <button type="button" onClick={verifyConnection} disabled={verifying}>
        {verifying ? "Verificando…" : "Verificar sesión"}
      </button>
    </> : <p>Conexión sin configurar</p>}
    {verified && <SubstackDiscussion/>}
    <h2>Taller literario</h2>
    {error && <p role="alert">{error}</p>}
    {!status && !error && <p>Cargando…</p>}
    {status && !status.workshop_available && <p>Almacenamiento del taller no disponible.</p>}
    {status?.workshop_available && (
      status.projects.length ? <label>Proyecto{" "}
        <select value={projectId} onChange={event => setProjectId(event.target.value)}>
          <option value="">Seleccionar proyecto</option>
          {status.projects.map(project => <option key={project.project_id} value={project.project_id}>
            {project.title} · {states[project.state] ?? project.state}
          </option>)}
        </select>
      </label> : <p>Aún no hay proyectos literarios.</p>
    )}
    {projectId && !revisions && !error && <p>Cargando proyecto…</p>}
    {current && <>
      <h3>{current.title}</h3>
      <p>{current.premise}</p>
      {current.draft && <div style={{ whiteSpace: "pre-wrap" }}>{current.draft}</div>}
      <h4>Historial de revisiones</h4>
      <ol>
        {revisions?.map(revision => <li key={revision.revision}>
          Revisión {revision.revision} · {states[revision.state] ?? revision.state} ·{" "}
          <time dateTime={revision.saved_at}>{new Date(revision.saved_at).toLocaleString()}</time>
        </li>)}
      </ol>
    </>}
  </section>;
}
