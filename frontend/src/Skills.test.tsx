import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Skills } from "./Skills";

afterEach(cleanup);

it.each([true, false])("shows TerraQuake only when assigned (%s)", async (assigned) => {
  const apiFetch = vi.fn(async (path: string) => {
    const data = {
      "/api/v1/channels/whatsapp": { configured: true, agent_name: "primary" },
      "/api/v1/channels/telegram": { configured: false },
      "/api/v1/agents/whatsapp/primary/skills": {
        capabilities: assigned ? ["terraquake.earthquakes"] : [],
        available_capabilities: ["terraquake.earthquakes"],
      },
      "/api/v1/skills/presentations": { terraquake: { name: "TerraQuake", description: "Consulta sismos" } },
    }[path];
    return new Response(JSON.stringify(data), { status: data ? 200 : 404 });
  });
  render(<Skills apiFetch={apiFetch}/>);
  await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/api/v1/agents/whatsapp/primary/skills"));
  if (assigned) {
    fireEvent.click(await screen.findByRole("button", { name: /TerraQuake/ }));
    expect(screen.getByText("Catálogo de TerraQuake")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Consultar sismos recientes" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Consultar sismos de un periodo" })).toBeTruthy();
    expect(apiFetch).not.toHaveBeenCalledWith("/api/v1/skills/terraquake/configuration");
  } else {
    expect(screen.queryByRole("button", { name: /TerraQuake/ })).toBeNull();
  }
});

it("shows rTorrent commands and confirmation in the catalog", () => {
  render(<Skills apiFetch={async () => new Response(null, { status: 404 })}/>);
  fireEvent.click(screen.getByRole("button", { name: /rTorrent/ }));
  expect(screen.getByRole("heading", { name: "Gestionar un torrent" })).toBeTruthy();
  expect(screen.getByText(/responde «confirmo torrent»/)).toBeTruthy();
});

it("shows periodic URL monitoring in the catalog", () => {
  render(<Skills apiFetch={async () => new Response(null, { status: 404 })}/>);
  fireEvent.click(screen.getByRole("button", { name: /Monitor de URL/ }));
  expect(screen.getByRole("heading", { name: "Vigilar una página" })).toBeTruthy();
  expect(screen.getByText(/primer MB/)).toBeTruthy();
});

it("groups meta-skills and loads autonomy for the selected agent", async () => {
  const apiFetch = vi.fn(async (path: string) => {
    if (path === "/api/v1/agent-directory") return Response.json({
      agents: [{ id: "a", name: "Alfa" }, { id: "b", name: "Beta" }],
    });
    if (path.endsWith("/autonomy")) return Response.json({
      daily: 5, targets: [], reviews: [
        { at: "2026-12-30T12:00:00Z", status: "Omitido · Proyecto cerrado" },
      ],
    });
    return new Response(null, { status: 404 });
  });
  render(<Skills apiFetch={apiFetch}/>);
  fireEvent.click(screen.getByRole("button", { name: "Meta-habilidades" }));
  const agent = await screen.findByRole("combobox", { name: "Agente" });
  fireEvent.change(agent, { target: { value: "b" } });
  await screen.findByRole("button", { name: "Guardar autonomía" });
  await screen.findByText("Omitido · Proyecto cerrado");
  expect(apiFetch).toHaveBeenCalledWith("/api/v1/agent-directory/b/autonomy", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: /Conversación natural/ }));
  expect(screen.getByRole("heading", { name: "Conversación natural" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Curiosidad/ }));
  expect(screen.getByRole("heading", { name: "Curiosidad" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Habilidades" }));
  expect(screen.getByRole("heading", { name: "Seerr" })).toBeTruthy();
});

it("finds tasks across sections, clears empty results and restores each selection", () => {
  render(<Skills apiFetch={async () => new Response(null, { status: 404 })}/>);
  const search = screen.getByRole("searchbox");
  fireEvent.change(search, { target: { value: "inexistente" } });
  fireEvent.click(screen.getByRole("button", { name: "Limpiar búsqueda" }));
  fireEvent.change(search, { target: { value: "temblores magnitud" } });
  fireEvent.keyDown(search, { key: "Enter" });
  expect(screen.getByRole("heading", { name: "Sismos USGS" })).toBeTruthy();
  fireEvent.change(search, { target: { value: "conversacion natural" } });
  fireEvent.click(screen.getByRole("button", { name: /Conversación natural/ }));
  fireEvent.click(screen.getByRole("button", { name: "Habilidades" }));
  expect(screen.getByRole("heading", { name: "Sismos USGS" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Meta-habilidades" }));
  expect(screen.getByRole("heading", { name: "Conversación natural" })).toBeTruthy();
});

it("encuentra Introspección por tarea y explica los límites de la consulta", () => {
  render(<Skills apiFetch={async () => new Response(null, { status: 404 })}/>);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "rasgos personalidad" } });
  fireEvent.click(screen.getByRole("button", { name: /Introspección/ }));
  expect(screen.getByRole("heading", { name: "Introspección" })).toBeTruthy();
  expect(screen.getByText(/La consulta es de solo lectura/)).toBeTruthy();
  expect(screen.getByText(/Qué características tuyas han evolucionado/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Meta-habilidades" }).getAttribute("aria-pressed")).toBe("true");
});
