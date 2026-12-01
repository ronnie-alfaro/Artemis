import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ContextBuilder } from "./ContextBuilder";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("previews simulated context and preserves it while inspecting policies and metrics", async () => {
  const settings = {
    config: {}, defaults: { enabled: true, components: {} }, revisions: [],
    agents: { telegram: "Artemis" }, providers: { test: "Proveedor de prueba" },
    internal_auth_configured: true, bridge_enabled: true,
  };
  const preview = {
    estimated_tokens: 80, baseline_tokens: 100, input_budget: 200, runtime_enabled: true,
    persona_revision: "r1", capabilities: ["memory.search"], prompt: "Contexto de prueba",
    sections: [
      { name: "core", source: "agent_persona_or_channel", priority: 255, tokens: 60, reason: "protected" },
      { name: "memory", source: "agent_memory", priority: 10, tokens: 0, reason: "not_relevant_disabled_or_budget" },
    ],
  };
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    if (path.endsWith("/simulate")) {
      expect(JSON.parse(String(init?.body))).toEqual({
        channel: "telegram", provider: "test", conversation: null, message: "¿Qué recuerdas?",
      });
      return Response.json(preview);
    }
    return Response.json(path.includes("/settings") ? settings : []);
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<ContextBuilder/>);
  const button = await screen.findByRole("button", { name: "Simular contexto" });
  expect((button as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Mensaje de prueba"), { target: { value: "¿Qué recuerdas?" } });
  fireEvent.click(button);
  const result = screen.getByRole("region", { name: "Resultado de la simulación" });
  expect(await within(result).findByText("Decisiones por componente")).toBeTruthy();
  expect((within(result).getByRole("progressbar") as HTMLProgressElement).value).toBe(80);
  expect(within(result).getByText("Protegido")).toBeTruthy();
  expect(within(result).getByText("Omitido")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Configuración" }));
  expect(screen.getByRole("heading", { name: "Políticas de armado" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Métricas" }));
  expect(screen.getByText("Todavía no hay muestras.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Simulador" }));
  expect(screen.getByText("Decisiones por componente")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Mensaje de prueba"), { target: { value: "Otra pregunta" } });
  expect(screen.queryByText("Decisiones por componente")).toBeNull();
});
