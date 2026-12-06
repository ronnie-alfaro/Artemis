import { useState, type FormEvent } from "react";
import { apiFetch } from "./api";

type Operation = "comments" | "comment-replies" | "note-replies";

const messages: Record<string, string> = {
  duplicate: "Ya se registró este intento. Revisa el hilo de Substack antes de continuar.",
  uncertain: "Substack no confirmó el resultado. Revisa el hilo antes de volver a intentarlo.",
  local_limit: "Se alcanzó el límite de actividad de Artemis.",
  rate_limited: "Substack limitó las solicitudes.",
  rejected: "Substack rechazó la operación.",
  wrong_account: "La sesión pertenece a otra cuenta.",
  unconfigured: "Falta configurar la sesión de Substack.",
};

export function SubstackDiscussion() {
  const [operation, setOperation] = useState<Operation>("comments");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const payload = {
      body: String(fields.get("body")).trim(),
      ...operation !== "note-replies" && {
        publication: String(fields.get("publication")).trim(),
        post_id: Number(fields.get("post_id")),
      },
      ...operation !== "comments" && { parent_id: Number(fields.get("parent_id")) },
    };
    if (!payload.body || !window.confirm("¿Confirmas que quieres publicar este texto en Substack?")) {
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      const response = await apiFetch(`/api/v1/substack/${operation}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error(String(response.status));
      const result = await response.json();
      if (result.state === "sent") {
        setMessage(`Substack confirmó la publicación. ID ${result.remote_id}.`);
        form.reset();
      } else {
        setMessage(messages[result.state] ?? "No se pudo confirmar la publicación.");
      }
    } catch {
      setMessage("No se pudo confirmar la publicación. Revisa el hilo antes de reintentar.");
    } finally {
      setBusy(false);
    }
  }

  return <section aria-labelledby="substack-discussion">
    <h2 id="substack-discussion">Comentarios y respuestas</h2>
    <form onSubmit={publish}>
      <fieldset disabled={busy}>
        <label>Acción{" "}
          <select value={operation} onChange={event => setOperation(event.target.value as Operation)}>
            <option value="comments">Comentar un artículo</option>
            <option value="comment-replies">Responder a un comentario</option>
            <option value="note-replies">Responder a una Note</option>
          </select>
        </label>
        {operation !== "note-replies" && <>
          <label>Subdominio de la publicación{" "}
            <input name="publication" required maxLength={63} pattern="[a-z0-9\-]+" />
          </label>
          <label>ID del artículo{" "}
            <input name="post_id" required type="number" min={1} max={Number.MAX_SAFE_INTEGER} />
          </label>
        </>}
        {operation !== "comments" && <label>ID del mensaje al que respondes{" "}
          <input name="parent_id" required type="number" min={1} max={Number.MAX_SAFE_INTEGER} />
        </label>}
        <label>Texto{" "}<textarea name="body" required maxLength={5000} /></label>
        <button type="submit">{busy ? "Publicando…" : "Publicar en Substack"}</button>
      </fieldset>
    </form>
    {message && <p role="status">{message}</p>}
  </section>;
}
