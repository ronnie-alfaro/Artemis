import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./main";

const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
let saved: string[];
let persona: string;
let personaName: string;
let confirmMemoryChanges: boolean;
let requireAuth: boolean;
let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  sessionStorage.clear(); localStorage.clear(); window.history.replaceState(null, "", "/");
  saved = ["assistant.status"]; persona = "Eres Artemis, cercano y claro."; personaName = "Artemis"; confirmMemoryChanges = true; requireAuth = false;
  const portraits = new Set<string>();
  fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    if (path === "/api/v1/auth/status") return Promise.resolve(response({ authentication_required: requireAuth }));
    if (path === "/api/v1/health") return Promise.resolve(response({ status: "ok" }));
    if (requireAuth && !new Headers(init?.headers).get("Authorization")?.includes("correct-token")) return Promise.resolve(response({}, 401));
    if (path === "/api/v1/channels/telegram") return Promise.resolve(response({ configured: false, running: false, agent_name: null, last_error: null }));
    if (path === "/api/v1/channels/whatsapp") return Promise.resolve(response({ configured: true, running: true, agent_name: "primary", last_error: null }));
    if (path.endsWith("/portrait")) {
      if (init?.method === "PUT") portraits.add(path);
      return Promise.resolve(portraits.has(path)
        ? new Response(new Uint8Array([1, 2, 3]), { headers: { "Content-Type": "image/webp" } })
        : response({}, 404));
    }
    if (path === "/api/v1/persona/telegram") {
      return Promise.resolve(response({ agent_name: "telegram-bot", display_name: null, persona: "Sé breve." }));
    }
    if (path.startsWith("/api/v1/persona/whatsapp")) {
      if (init?.method === "PUT") {
        const value = JSON.parse(String(init.body));
        persona = value.persona;
        personaName = value.display_name;
        confirmMemoryChanges = value.confirm_memory_changes;
      }
      return Promise.resolve(response({ agent_name: "primary", persona, display_name: personaName, confirm_memory_changes: confirmMemoryChanges }));
    }
    if (path.endsWith("/skills") && path.includes("/agents/")) {
      if (init?.method === "PUT") saved = ["assistant.status", ...JSON.parse(String(init.body)).capabilities];
      return Promise.resolve(response({ capabilities: saved, available_capabilities: ["seerr.media", "karakeep.bookmarks", "usenet.downloads"] }));
    }
    if (path.endsWith("/skills/presentations")) return Promise.resolve(response({ seerr: { name: "Seerr", description: "Películas y series" }, karakeep: { name: "Karakeep", description: "Marcadores" }, usenet: { name: "Usenet", description: "Descargas" } }));
    if (path.includes("/skills/") && path.endsWith("/configuration")) return Promise.resolve(response({ configured: false, base_url: null, credential_source: null, last_test: null }));
    if (path === "/api/v1/tools/notifications/configuration") return Promise.resolve(response({ settings: { enabled: true, channel: "whatsapp", recipient_id: null }, storage_available: true, whatsapp_configured: true, recipient_available: true, available_recipients: [] }));
    if (path === "/api/v1/webhooks/configuration") return Promise.resolve(response({ configured: true, storage_available: true, whatsapp_enabled: true, whatsapp_recipient_available: true, docker_url: "http://artemis-api:8000/api/v1/webhooks/{source}" }));
    if (path.startsWith("/api/v1/tools/") || path.startsWith("/api/v1/webhooks/events")) return Promise.resolve(response([]));
    if (path === "/api/v1/substack") return Promise.resolve(response({ workshop_available: true, projects: [] }));
    return Promise.resolve(response({}, 404));
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Artemis en español", () => {
  it("shows Spanish navigation and removes executions and approval pages", async () => {
    render(<App/>);
    const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
    expect(within(nav).getAllByRole("button").map(item => item.getAttribute("aria-label"))).toEqual(["Inicio", "Conversación", "Agentes", "PERSONA", "Habilidades", "Herramientas", "Substack", "Cerebro", "Context Builder", "Canales", "Ajustes", "Voice Engine"]);
    expect(screen.queryByText("Runs")).toBeNull(); expect(screen.queryByText("Approvals")).toBeNull();
    expect(screen.queryByRole("button", { name: "Webhooks" })).toBeNull();
    expect(await screen.findByRole("heading", { name: "Consola de administración", level: 1 })).toBeDefined();
  });

  it("shows the existing Artemis logo and console title in the dashboard header", async () => {
    const { container } = render(<App/>);
    const title = await screen.findByRole("heading", { name: "Consola de administración", level: 1 });
    const heading = title.parentElement!;
    const logo = within(heading).getByRole("img", { name: "Artemis" });
    expect(logo.getAttribute("src")).toBe("/images/arty_final.png");
    expect([...heading.children]).toEqual([logo, title]);
    expect(screen.getByRole("button", { name: "Gestionar agentes" })).toBeTruthy();
    expect(container.querySelectorAll(".artemis-mascot canvas")).toHaveLength(2);
  });

  it("shows the local workshop and disconnected Substack status", async () => {
    window.location.hash = "#/substack";
    render(<App/>);
    expect(await screen.findByRole("heading", { name: "Taller literario" })).toBeTruthy();
    expect(screen.getByText("Conexión sin configurar")).toBeTruthy();
    expect(await screen.findByText("Aún no hay proyectos literarios.")).toBeTruthy();
  });

  it("opens the Curiosidad profile from its existing shortcut", async () => {
    window.location.hash = "#/curiosidad";
    render(<App/>);
    const profile = await screen.findByRole("region", { name: "Curiosidad" });
    expect(within(profile).getByRole("heading", { name: "Consultar información" })).toBeTruthy();
    expect(within(profile).queryByText(/Aprende esta API|URL_OPENAPI_JSON/)).toBeNull();
  });

  it("shows learning and finished jobs alongside notifications on Inicio", async () => {
    fetchMock.mockImplementation((input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/v1/activity/memories") return Promise.resolve(response([
        { id: "learn", text: "Aprendí a usar Curiosidad.", metadata: { kind: "learning", created_at: "2026-01-01T00:00:00Z" } },
      ]));
      if (path === "/api/v1/skills/codex/jobs") return Promise.resolve(response([
        { id: "job", status: "completed", created_at: 1767225600 },
      ]));
      if (path.includes("/notifications/history")) return Promise.resolve(response([
        { id: "notice", title: "Película disponible", source: "seerr", whatsapp_status: "sent", received_at: "2026-01-01T00:00:00Z" },
      ]));
      if (path.endsWith("/jobs") || path.endsWith("/reminders")) return Promise.resolve(response([]));
      return Promise.resolve(response({}));
    });
    render(<App/>);
    expect(await screen.findByText("Aprendí a usar Curiosidad.")).toBeDefined();
    expect(screen.getByText("Artemis completó una tarea")).toBeDefined();
    expect(screen.getByText("Película disponible")).toBeDefined();
    expect(screen.queryByText(/Cualquier forma, sensación/)).toBeNull();
  });

  it("shows Telegram in Channels before the bot is configured", async () => {
    render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "Canales" }));
    expect(await screen.findByRole("heading", { name: "Telegram" })).toBeDefined();
    expect(await screen.findByText("Conexión de Telegram")).toBeDefined();
    expect(screen.getByRole("heading", { name: "WhatsApp" })).toBeDefined();
  });

  it("opens the matching agent from Channels", async () => {
    render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "Canales" }));
    fireEvent.click(await screen.findByRole("button", { name: "Configurar agente de Telegram" }));
    const switcher = within(await screen.findByRole("group", { name: "Canal del agente" }));
    expect(window.location.hash).toBe("#/agentes/telegram");
    expect(switcher.getByRole("button", { name: "Telegram" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByRole("region", { name: "Agente de WhatsApp" })).toBeNull();

    fireEvent.click(switcher.getByRole("button", { name: "WhatsApp" }));
    expect(screen.queryByRole("textbox", { name: "Descripción del personaje" })).toBeNull();
  });

  it("shows Seerr capabilities and an ordered workflow", async () => {
    render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "Habilidades" }));
    const profile = await screen.findByRole("region", { name: "Seerr" });
    expect(within(profile).getByRole("heading", { name: "Buscar títulos" })).toBeTruthy();
    expect(within(profile).getByRole("heading", { name: "Solicitar título" })).toBeTruthy();
    expect(within(profile).getByText("Tu biblioteca en Seerr")).toBeTruthy();
    expect(within(profile).queryByText(/API|\/api\/|utiliza seerr|escribe/i)).toBeNull();
    const workflow = within(profile).getByRole("region", { name: "Pedir una película para tu biblioteca" });
    expect(within(workflow).getAllByRole("heading", { level: 4 }).map(heading => heading.textContent))
      .toEqual(["Eliges qué ver", "Artemis busca en Seerr", "Confirmas la solicitud"]);
    expect(screen.queryByRole("heading", { name: "Ajustes de la habilidad" })).toBeNull();
  });

  it("preserves skill binding by drag and drop and only persists optional capabilities", async () => {
    render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "Agentes" }));
    expect(await screen.findByText("Habilidades disponibles")).toBeDefined();
    const button = screen.getByRole("button", { name: "Guardar habilidades asignadas" });
    expect(button).toHaveProperty("disabled", true);
    const zone = screen.getByText("Asignadas al agente").parentElement!;
    const network = within(zone).getByRole("group", { name: "Habilidades de primary" });
    expect(within(network).getByText("primary")).toBeTruthy();
    expect(within(network).getByRole("button", { name: "Conversación natural" })).toHaveProperty("disabled", true);
    fireEvent.drop(zone, { dataTransfer: { getData: () => "karakeep.bookmarks" } });
    expect(within(network).getByRole("button", { name: "Buscar y guardar enlaces · Karakeep" })).toBeTruthy();
    fireEvent.click(button);
    await screen.findByText("Habilidades asignadas guardadas.");
    expect(saved).toEqual(["assistant.status", "karakeep.bookmarks"]);
    const put = fetchMock.mock.calls.find(([path, init]) => String(path).endsWith("/skills") && init?.method === "PUT");
    expect(JSON.parse(String(put?.[1].body))).toEqual({ capabilities: ["karakeep.bookmarks"] });
  });

  it("supports keyboard-friendly assignment of skills", async () => {
    render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "Agentes" }));
    await screen.findByText("Habilidades disponibles");
    fireEvent.click(screen.getByRole("button", { name: "Buscar y guardar enlaces · Karakeep" }));
    expect(screen.getByRole("button", { name: "Guardar habilidades asignadas" })).toHaveProperty("disabled", false);
  });

  it("shows the character portrait and saves its description for natural conversation", async () => {
    render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "PERSONA" }));
    const portrait = await screen.findByRole("img", { name: "Retrato de Artemis en pixel art" });
    expect(portrait.getAttribute("src")).toBe("/images/arty_full_nes.png");
    const field = await screen.findByLabelText("Descripción del personaje");
    expect(field).toHaveProperty("value", persona);
    const confirmation = screen.getByRole("switch", { name: /Pedir confirmación/ });
    expect(confirmation).toHaveProperty("checked", true);
    fireEvent.click(confirmation);
    fireEvent.change(screen.getByLabelText("Nombre"), { target: { value: "Capitana" } });
    await screen.findByText("PERSONA activa en la animación.");
    fireEvent.change(field, { target: { value: "Hablas como un pirata enérgico." } });
    fireEvent.click(within(field.closest("section")!).getByRole("button", { name: "Guardar PERSONA" }));
    await screen.findByText("PERSONA guardada. Se aplicará al próximo mensaje.");
    expect(persona).toBe("Hablas como un pirata enérgico.");
    expect(screen.getByText("Carrera rápida y saltos")).toBeTruthy();
    expect(document.querySelector(".artemis-mascot")?.getAttribute("data-motion-profile")).toBe("energetic");
    expect(personaName).toBe("Capitana");
    expect(confirmMemoryChanges).toBe(false);
    expect(screen.queryByRole("img", { name: "Retrato de Artemis en pixel art" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Telegram" }));
    expect(await screen.findByLabelText("Nombre")).toHaveProperty("value", "");
    expect(screen.getByText("Sin retrato")).toBeTruthy();
    expect(screen.getByLabelText("Descripción del personaje")).toHaveProperty("value", "Sé breve.");
    expect(document.querySelector(".artemis-mascot")?.getAttribute("data-motion-profile")).toBe("energetic");
    fireEvent.click(screen.getByRole("button", { name: "Usar en la animación" }));
    expect(document.querySelector(".artemis-mascot")?.getAttribute("data-motion-profile")).toBe("balanced");
    expect(localStorage.getItem("artemis_mascot_persona:workspace")).toBe("/api/v1/persona/telegram");
    expect(screen.queryByText(/Usa «utiliza HABILIDAD»/)).toBeNull();
  });

  it("uploads a portrait for the selected agent and loads it again", async () => {
    render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "PERSONA" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Cambiar imagen" })).toHaveProperty("disabled", false));
    const file = new File(["portrait"], "artemis.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Archivo de retrato"), { target: { files: [file] } });
    await screen.findByText("Retrato actualizado.");
    expect(screen.getByRole("img", { name: "Retrato de Artemis" }).getAttribute("src")).toMatch(/^data:image\/webp/);
    expect(fetchMock.mock.calls.some(([path, init]) =>
      path === "/api/v1/persona/whatsapp/primary/portrait" && init?.body === file)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Telegram" }));
    expect(await screen.findByText("Sin retrato")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "WhatsApp" }));
    expect(await screen.findByRole("img", { name: "Retrato de Artemis" })).toBeTruthy();
  });

  it("opens reminders directly from the command palette", async () => {
    render(<App/>);
    await screen.findByRole("navigation");
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const dialog = await screen.findByRole("dialog", { name: "Buscar en Artemis" });
    const field = within(dialog).getByLabelText("Buscar sección o herramienta");
    fireEvent.change(field, { target: { value: "recordatorios" } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(await screen.findByLabelText("Mensaje del recordatorio")).toBeDefined();
    expect(window.location.hash).toBe("#/herramientas/reminders");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(fetchMock.mock.calls.every(([, init]) => !init?.method)).toBe(true);
  });

  it("persists the color palette independently of screen mode and motion", async () => {
    const { unmount } = render(<App/>);
    fireEvent.click(await screen.findByRole("button", { name: "Ajustes" }));
    const palettes = screen.getByRole("group", { name: "Tema de color" });
    expect(within(palettes).getAllByRole("radio")).toHaveLength(6);
    expect(within(palettes).getByRole<HTMLInputElement>("radio", { name: "Lavanda" }).checked).toBe(true);
    fireEvent.click(within(palettes).getByRole("radio", { name: "Azul marino" }));
    fireEvent.click(screen.getByRole("button", { name: "Tema oscuro" }));
    fireEvent.click(screen.getByRole("button", { name: "Menos movimiento" }));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    expect(document.documentElement.dataset.palette).toBe("navy");
    expect(document.documentElement.dataset.motion).toBe("reduced");
    expect(JSON.parse(localStorage.getItem("artemis_preferences")!)).toMatchObject({
      theme: "dark", palette: "navy", motion: "reduced",
    });
    unmount();
    render(<App/>);
    const selected = await screen.findByRole<HTMLInputElement>("radio", { name: "Azul marino" });
    expect(selected.checked).toBe(true);
  });

  it("requires a valid token before opening an authenticated workspace", async () => {
    requireAuth = true;
    render(<App/>);
    const token = await screen.findByLabelText("Clave de acceso");
    fireEvent.change(token, { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: "Entrar a Artemis" }));
    await screen.findByRole("alert");
    expect(sessionStorage.getItem("artemis_admin_token")).toBeNull();
    fireEvent.change(token, { target: { value: "correct-token" } });
    fireEvent.click(screen.getByRole("button", { name: "Entrar a Artemis" }));
    await screen.findByRole("navigation");
    expect(sessionStorage.getItem("artemis_admin_token")).toBe("correct-token");
  });
});

it("resume las conexiones y los recordatorios de una cuenta en Inicio", async () => {
  const originalFetch = fetchMock.getMockImplementation() as typeof fetch;
  fetchMock.mockImplementation((input, init) => {
    const path = String(input);
    if (path === "/api/v1/auth/status") return Promise.resolve(response({
      authentication_required: true, account_login: true, user: { username: "ronnie", role: "admin" },
    }));
    if (path === "/api/v1/agent-directory") return Promise.resolve(response({
      agents: [{ id: "artemis", name: "Artemis" }],
      connections: [{ provider: "telegram", enabled: true, running: true }],
    }));
    if (path === "/api/v1/tools/reminders") return Promise.resolve(response([
      { id: "reminder", message: "Revisar el calendario", status: "active", next_check_at: "2026-12-01T12:00:00Z" },
    ]));
    return originalFetch(input, init);
  });

  render(<App/>);
  const heading = await screen.findByRole("heading", { name: "Inicio", level: 1 });
  expect(within(heading.parentElement!).queryByRole("img")).toBeNull();
  const connections = screen.getByRole("region", { name: "Conexiones" });
  expect(await within(connections).findByText("1 de 1 en marcha")).toBeTruthy();
  expect(within(connections).getByText("Sin configurar")).toBeTruthy();
  expect(await screen.findByText("Revisar el calendario")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Gestionar conexiones" }));
  expect(window.location.hash).toBe("#/canales");
});

it("identifica al administrador con una sesión de cuenta y permite cerrarla", async () => {
  sessionStorage.setItem("artemis_admin_token", "old-token");
  const originalFetch = fetchMock.getMockImplementation() as typeof fetch;
  fetchMock.mockImplementation((input, init) => {
    switch (String(input)) {
      case "/api/v1/auth/status":
        return Promise.resolve(response({ authentication_required: true, account_login: true, user: null }));
      case "/api/v1/auth/login":
        return Promise.resolve(response({ user: { username: "ronnie", role: "admin" } }));
      case "/api/v1/auth/logout":
        return Promise.resolve(response({ user: null }));
      default:
        return originalFetch(input, init);
    }
  });

  render(<App />);
  fireEvent.change(await screen.findByLabelText("Usuario"), { target: { value: "ronnie" } });
  fireEvent.change(screen.getByLabelText("Contraseña"), { target: { value: "password for test only" } });
  fireEvent.click(screen.getByRole("button", { name: "Entrar a Artemis" }));
  expect(await screen.findByText("ronnie · Administrador")).toBeTruthy();
  expect(sessionStorage.getItem("artemis_admin_token")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Cerrar sesión" }));
  expect(await screen.findByRole("heading", { name: "Inicia sesión" })).toBeTruthy();
});

it("muestra Olympus debajo de la navegación personal sin duplicar PERSONA ni Webhooks", async () => {
  const originalFetch = fetchMock.getMockImplementation() as typeof fetch;
  let pending = false;
  fetchMock.mockImplementation((input, init) => {
    if (String(input) === "/api/v1/auth/status") {
      return Promise.resolve(response({
        authentication_required: true, account_login: true, user: { username: "ronnie", role: "admin" },
      }));
    }
    if (String(input) === "/api/v1/olympus/users") {
      if (init?.method === "POST") {
        pending = JSON.parse(String(init.body)).username === "cuenta_prueba";
        return Promise.resolve(response({ status: "pending" }, 201));
      }
      return Promise.resolve(response({ users: [
        { id: "admin", username: "ronnie", role: "admin", status: "active" },
        ...(pending ? [{ id: "candidate", username: "cuenta_prueba", role: "user", status: "pending" }] : []),
      ], events: [] }));
    }
    return originalFetch(input, init);
  });

  render(<App />);
  const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
  const olympus = within(nav).getByRole("group", { name: "Olympus" });
  expect(within(olympus).getByRole("button", { name: "Cerebro" })).toBeTruthy();
  expect(within(olympus).queryByRole("button", { name: "PERSONA" })).toBeNull();
  expect(within(olympus).queryByRole("button", { name: "Webhooks" })).toBeNull();
  expect(nav.lastElementChild).toBe(olympus);
  expect(within(nav).getByRole("button", { name: "Conexiones" })).toBeTruthy();
  expect(within(nav).getByRole("button", { name: "PERSONA" })).toBeTruthy();
  fireEvent.click(within(olympus).getByRole("button", { name: "Usuarios" }));
  await screen.findByRole("heading", { name: "Usuarios" });
  await screen.findByRole("button", { name: "Revocar otras sesiones" });
  expect(window.location.pathname).toBe("/olympus");
  expect(within(nav).getByRole("button", { name: "Cerebro" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Nombre de usuario"), { target: { value: "cuenta_prueba" } });
  fireEvent.click(screen.getByRole("button", { name: "Preparar cuenta" }));
  expect(await screen.findByRole("button", { name: "Suspender cuenta_prueba" })).toBeTruthy();
  fireEvent.click(within(nav).getByRole("button", { name: "Inicio" }));
  expect(await screen.findByRole("heading", { name: "Inicio" })).toBeTruthy();
  fireEvent.click(within(olympus).getByRole("button", { name: "Usuarios" }));
  fireEvent.click(within(nav).getByRole("button", { name: "PERSONA" }));
  expect(await screen.findByRole("heading", { name: "PERSONA" })).toBeTruthy();
  expect(window.location.pathname).toBe("/");
  expect(window.location.hash).toBe("#/persona");
  fireEvent.click(within(olympus).getByRole("button", { name: "Usuarios" }));
  fireEvent.click(within(nav).getByRole("button", { name: "Webhooks" }));
  expect(await screen.findByRole("heading", { name: "Webhooks" })).toBeTruthy();
  expect(window.location.pathname).toBe("/");
  expect(window.location.hash).toBe("#/webhooks");
});

it("mantiene el espacio normal y protege las rutas de Olympus para una cuenta no administradora", async () => {
  const originalFetch = fetchMock.getMockImplementation() as typeof fetch;
  fetchMock.mockImplementation((input, init) => String(input) === "/api/v1/auth/status"
    ? Promise.resolve(response({
        authentication_required: true, account_login: true, user: { username: "invitado", role: "user" },
      }))
    : originalFetch(input, init));

  render(<App />);
  const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
  expect(within(nav).queryByRole("group", { name: "Olympus" })).toBeNull();
  expect(within(nav).getByRole("button", { name: "PERSONA" })).toBeTruthy();
  expect(within(nav).getByRole("button", { name: "Webhooks" })).toBeTruthy();
  window.history.pushState(null, "", "/olympus#/tareas");
  fireEvent.popState(window);
  expect(await screen.findByText("Olympus requiere una sesión de administrador.")).toBeTruthy();
});

it("muestra la cola del usuario seleccionado y el detalle de un error en Olympus", async () => {
  const originalFetch = fetchMock.getMockImplementation() as typeof fetch;
  const id = "3750f7e1-f4df-50fc-bdce-b1d550063c07";
  const task = {
    id, source: "antigravity", category: "error", state: "failed", request: "Revisa el proyecto",
    channel: "telegram", agent: "primary", created_at: "2026-11-30T16:47:28Z",
  };
  fetchMock.mockImplementation((input, init) => {
    const path = String(input);
    if (path === "/api/v1/auth/status") return Promise.resolve(response({
      authentication_required: true, account_login: true, user: { username: "ronnie", role: "admin" },
    }));
    if (path === "/api/v1/olympus/users") return Promise.resolve(response({ users: [
      { id: "owner", username: "ronnie", role: "admin", status: "active" },
      { id: "pending", username: "invitado", role: "user", status: "pending" },
    ], events: [] }));
    if (path.startsWith("/api/v1/olympus/users/owner/tasks?")) return Promise.resolve(response({
      groups: [{ source: "antigravity", totals: { error: 1 }, tasks: [task] }],
      incomplete: [], limit: 50,
    }));
    if (path === `/api/v1/olympus/users/owner/tasks/antigravity/${id}`) return Promise.resolve(response({
      ...task, result: "Antigravity no pudo iniciar.", log_reference: `workspaces/${id}.stderr`,
    }));
    if (path.startsWith("/api/v1/olympus/users/pending/tasks?")) return Promise.resolve(response({
      groups: [], incomplete: [], limit: 50,
    }));
    return originalFetch(input, init);
  });

  render(<App />);
  const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
  fireEvent.click(within(nav).getByRole("button", { name: "Tareas" }));
  expect(window.location.hash).toBe("#/tareas");
  await screen.findByRole("option", { name: "ronnie" });
  fireEvent.change(screen.getByLabelText("Usuario"), { target: { value: "owner" } });
  fireEvent.click(await screen.findByRole("button", { name: /Revisa el proyecto/ }));
  expect(await screen.findByText("Antigravity no pudo iniciar.")).toBeTruthy();
  expect(screen.getByText(`workspaces/${id}.stderr`)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Usuario"), { target: { value: "pending" } });
  expect(await screen.findByText("Este usuario no tiene tareas registradas.")).toBeTruthy();
  expect(screen.queryByText("Antigravity no pudo iniciar.")).toBeNull();
});

it("crea un agente y conecta su propio bot de Telegram desde el asistente", async () => {
  const originalFetch = fetchMock.getMockImplementation() as typeof fetch;
  const directory = {
    agents: [{ id: "artemis", name: "Artemis" }],
    connections: [
      { provider: "whatsapp", connection_name: "primary", agent_id: "artemis", enabled: true, running: false },
      { provider: "telegram", connection_name: "123", agent_id: "artemis", enabled: true, running: false },
    ],
    available_capabilities: ["seerr.media"],
  };
  fetchMock.mockImplementation((input, init) => {
    const path = String(input);
    if (path === "/api/v1/auth/status") return Promise.resolve(response({
      authentication_required: true, account_login: true, user: { username: "ronnie", role: "admin" },
    }));
    if (path === "/api/v1/agent-directory" && init?.method === "POST") {
      const agent = { id: "hoth", name: JSON.parse(String(init.body)).name };
      directory.agents.push(agent);
      return Promise.resolve(response(agent, 201));
    }
    if (path === "/api/v1/agent-directory") return Promise.resolve(response(directory));
    if (path === "/api/v1/agent-directory/hoth/channels/telegram" && init?.method === "POST") {
      expect(JSON.parse(String(init.body))).toEqual({ token: "456:fake", allowed_user_ids: [42] });
      const connection = { provider: "telegram", connection_name: "456", agent_id: "hoth", enabled: true, running: false };
      directory.connections.push(connection);
      return Promise.resolve(response(connection, 201));
    }
    if (path.endsWith("/skills") && path.startsWith("/api/v1/agent-directory/")) {
      return Promise.resolve(response({ capabilities: ["assistant.status"] }));
    }
    if (path === "/api/v1/agent-directory/hoth/persona") {
      return Promise.resolve(response({ agent_name: "hoth", display_name: "Hoth", persona: "Eres Hoth, un agente curioso." }));
    }
    return originalFetch(input, init);
  });

  render(<App/>);
  const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
  fireEvent.click(within(nav).getByRole("button", { name: "Agentes" }));
  expect(await screen.findByRole("option", { name: "Artemis · WhatsApp, Telegram" })).toBeTruthy();
  const summary = screen.getByRole("region", { name: "Resumen de agentes" });
  expect(within(summary).getByText("Agentes registrados").parentElement?.textContent).toBe("Agentes registrados1");
  expect(within(summary).getByText("Canales activos").parentElement?.textContent).toBe("Canales activos0");
  const settings = screen.getByRole("group", { name: "Configuración del agente" });
  expect(within(settings).queryByRole("button", { name: "PERSONA" })).toBeNull();
  const name = screen.getByLabelText("Nombre del nuevo agente");
  fireEvent.click(screen.getByRole("button", { name: "Nuevo agente" }));
  expect(document.activeElement).toBe(name);
  fireEvent.change(name, { target: { value: "Hoth" } });
  fireEvent.click(screen.getByRole("button", { name: "Crear agente" }));
  const wizard = await screen.findByRole("region", { name: "Agregar canal" });
  fireEvent.click(within(wizard).getByRole("button", { name: "Telegram" }));
  fireEvent.change(within(wizard).getByLabelText("Token del bot de Telegram"), { target: { value: "456:fake" } });
  fireEvent.change(within(wizard).getByLabelText("IDs de usuarios autorizados"), { target: { value: "42" } });
  fireEvent.click(within(wizard).getByRole("button", { name: "Conectar canal" }));
  expect(await screen.findByRole("option", { name: "Hoth · Telegram" })).toBeTruthy();
  expect(screen.getByRole("option", { name: "Artemis · WhatsApp, Telegram" })).toBeTruthy();
  expect(window.location.hash).toBe("#/agentes/hoth");
  fireEvent.click(within(nav).getByRole("button", { name: "PERSONA" }));
  await screen.findByRole("option", { name: "Hoth · Telegram" });
  fireEvent.change(screen.getByLabelText("Agente"), { target: { value: "hoth" } });
  expect(await screen.findByRole("region", { name: "Ficha de Hoth" })).toBeTruthy();
  expect(screen.getByText("Se detiene y saluda")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Usar en la animación" }));
  expect(document.querySelector(".artemis-mascot")?.getAttribute("data-motion-profile")).toBe("curious");
});

it("confirma el borrado de un agente sin canal y vuelve al agente disponible", async () => {
  const originalFetch = fetchMock.getMockImplementation() as typeof fetch;
  const directoryPath = "/api/v1/agent-directory";
  const directory = {
    agents: [{ id: "artemis", name: "Artemis" }, { id: "hoth", name: "Hoth" }],
    connections: [
      { provider: "telegram", connection_name: "123", agent_id: "artemis", enabled: true, running: true },
    ],
    available_capabilities: ["assistant.status"],
  };
  fetchMock.mockImplementation((input, init) => {
    const path = String(input);
    if (path === "/api/v1/auth/status") return Promise.resolve(response({
      authentication_required: true, account_login: true, user: { username: "ronnie", role: "admin" },
    }));
    if (path === directoryPath) return Promise.resolve(response(directory));
    if (path === `${directoryPath}/hoth` && init?.method === "DELETE") {
      directory.agents.pop();
      return Promise.resolve(new Response(null, { status: 204 }));
    }
    if (path.startsWith(directoryPath) && path.endsWith("/skills")) {
      return Promise.resolve(response({ capabilities: ["assistant.status"] }));
    }
    return originalFetch(input, init);
  });
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  try {
    render(<App/>);
    const nav = await screen.findByRole("navigation", { name: "Navegación principal" });
    fireEvent.click(within(nav).getByRole("button", { name: "Agentes" }));
    await screen.findByRole("option", { name: "Hoth · Sin canal" });
    const remove = screen.getByRole<HTMLButtonElement>("button", { name: "Eliminar agente" });
    expect(remove.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Agente"), { target: { value: "hoth" } });
    fireEvent.click(remove);
    expect(screen.getByRole("option", { name: "Hoth · Sin canal" })).toBeTruthy();
    fireEvent.click(remove);
    expect(await screen.findByText("Hoth se eliminó correctamente.")).toBeTruthy();
    expect(screen.queryByRole("option", { name: "Hoth · Sin canal" })).toBeNull();
    expect(window.location.hash).toBe("#/agentes/artemis");
  } finally {
    confirm.mockRestore();
  }
});
