import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Judgments } from "./Judgments";

afterEach(cleanup);

const counts = { total: 1, corrected: 1, disputed: 0, consolidated: 0, proposals: 0 };
const event = { id: "first", at: "2027-01-01T12:00:00Z", event: "juicio", position: "Separar cada servicio.",
  reason: "Facilitar el despliegue.", source: "respuesta", evidence: "Probemos esta opción.",
  confidence: 64, trait: "Prudencia", impact: "Sin ajuste", pending_at_time: false };
const thread = { id: "first", scope: "telegram:bot:12345678", status: "En observación",
  topic: "Arquitectura", due: "2027-01-16T12:00:00Z", events: [event, { ...event,
    id: "second", at: "2027-01-09T12:00:00Z", event: "corrección", position: "Usar módulos.",
    reason: "La operación se complicó.", source: "mensaje", evidence: "Tardó el doble." }],
  reviews: [{ baseline: "first", day: 7, at: "2027-01-08T12:00:00Z", outcome: "Contradicción",
    support: 0, objections: 1 }] };

it("muestra el antes y después, los controles intermedios y la fuente de cada cita", async () => {
  const fetch = vi.fn(async () => Response.json({ items: [thread], total: 1 }));
  render(<Judgments url="/judgments" apiFetch={fetch} counts={counts} revision={1}/>);
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Ver historial de juicios" }));
  fireEvent.click(await screen.findByText("Arquitectura"));
  expect(screen.getByText("Antes").parentElement?.textContent).toContain("Separar cada servicio.");
  expect(screen.getByText("Después").parentElement?.textContent).toContain("Usar módulos.");
  const timeline = screen.getByRole("list").textContent!;
  expect(timeline.indexOf("Juicio inicial")).toBeLessThan(timeline.indexOf("Revisión a 7 días"));
  expect(timeline.indexOf("Revisión a 7 días")).toBeLessThan(timeline.indexOf("Corrección"));
  fireEvent.click(screen.getAllByText("Ver evidencia")[1]);
  expect(screen.getByText("Mensaje recibido · «Tardó el doble.»")).toBeTruthy();
});

it("combina filtros del servidor y ofrece reintentar tras un error", async () => {
  const fetch = vi.fn<(path: string) => Promise<Response>>()
    .mockImplementation(async () => Response.json({ items: [], total: 0 }))
    .mockResolvedValueOnce(new Response(null, { status: 503 }));
  render(<Judgments url="/judgments" apiFetch={fetch} counts={counts} revision={1}/>);
  fireEvent.click(screen.getByRole("button", { name: "Ver historial de juicios" }));
  fireEvent.click(await screen.findByText("Reintentar"));
  await screen.findByText("Sin resultados para estos filtros.");
  fireEvent.change(screen.getByLabelText("Estado del juicio"), { target: { value: "En revisión" } });
  fireEvent.change(screen.getByLabelText("Contiene"), { target: { value: "contradicción" } });
  fireEvent.change(screen.getByLabelText("Buscar tema"), { target: { value: "módulo" } });
  await waitFor(() => {
    const params = new URL(fetch.mock.calls.at(-1)![0], "http://test").searchParams;
    expect(params.get("search")).toBe("módulo");
    expect(params.get("kind")).toBe("contradicción");
    expect(params.get("status")).toBe("En revisión");
  });
});
