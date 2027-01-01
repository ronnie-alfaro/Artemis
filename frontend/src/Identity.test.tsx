import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Identity } from "./Identity";

afterEach(cleanup);

it("configura el rasgo por identidad, valida el rango y conserva la revisión", async () => {
  const config = { enabled: true, daily: 3, initiative: "observar", traits: {
    Curiosidad: { value: 85, low: 20, high: 95, mode: "limitada", sensitivity: 2 },
  } };
  const profile = { version: 3, pillars: { Agencia: ["Curiosidad"] }, config, initial: config,
    seed: config, history: [], journal: [], portrait: "Soy curiosa." };
  const fetch = vi.fn(async (_path: string, init?: RequestInit) => Response.json(init?.body
    ? { ...profile, version: 4, config: JSON.parse(String(init.body)).config } : profile));
  render(<Identity agent="artemis" apiFetch={fetch}/>);
  const slider = await screen.findByLabelText("Curiosidad");
  fireEvent.change(slider, { target: { value: "99" } });
  expect(screen.getByRole("alert").textContent).toContain("Curiosidad");
  fireEvent.change(screen.getByLabelText("Modo de Curiosidad"), { target: { value: "supervisada" } });
  fireEvent.click(screen.getByText("Guardar identidad"));
  await screen.findByText("Identidad actualizada.");
  expect(fetch.mock.calls[1][0]).toBe("/api/v1/agent-directory/artemis/identity");
  expect(JSON.parse(String(fetch.mock.calls[1][1]?.body))).toMatchObject({
    version: 3, action: "save", config: { traits: { Curiosidad: { mode: "supervisada", value: 99 } } },
  });
});

it("separa la autopercepción por conversación y conserva la procedencia de cada cita", async () => {
  const trait = { value: 85, low: 20, high: 95, mode: "limitada", sensitivity: 2 };
  const config = { enabled: true, daily: 3, initiative: "observar", traits: { Curiosidad: trait } };
  const event = { kind: "motivación", at: "2027-01-01", scope: "web:bot:12345678",
    source: "respuesta", evidence: "Pude verificarlo" };
  const profile = { version: 3, pillars: { Agencia: ["Curiosidad"] }, config,
    initial: { traits: { Curiosidad: { ...trait, value: 80 } } }, changes: { Curiosidad: 5 },
    seed: config, history: [], portrait: "Soy curiosa.", journal: [
      { ...event, id: "1", note: "Quiero comprender." },
      { ...event, id: "2", note: "Reflexión anterior." },
      { ...event, id: "3", scope: "web:bot:87654321", note: "Quiero explorar." },
    ] };
  render(<Identity agent="artemis" apiFetch={async () => Response.json(profile)}/>);
  const panel = await screen.findByRole("region", { name: "Autopercepción" });
  expect(panel.textContent).toContain("Curiosidad · 80 → 85");
  expect(panel.textContent).toContain("Quiero comprender.");
  expect(panel.textContent).toContain("Respuesta de Artemis · «Pude verificarlo»");
  expect(panel.textContent).not.toContain("Reflexión anterior.");
  expect(panel.textContent).not.toContain("Quiero explorar.");
  fireEvent.change(screen.getByLabelText("Conversación"), { target: { value: "web:bot:87654321" } });
  expect(panel.textContent).toContain("Quiero explorar.");
  expect(panel.textContent).not.toContain("Quiero comprender.");
});
