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
