// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChatInbox } from "./VoiceEngine";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("opens saved chats, sends to a new conversation and returns to the original", async () => {
  const created = new Date().toISOString();
  const chats = [{ id: "original", title: "Recetas", preview: "Sopa", created, pending: false }];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init: RequestInit) => {
    if (path.endsWith("/chats")) return Response.json(chats);
    if (path.endsWith("/original")) return Response.json({
      items: [{ id: "first", text: "¿Qué cocino?", reply: "Sopa", created }], more: false,
    });
    if (init.method === "POST") {
      const body = JSON.parse(String(init.body));
      chats.unshift({ id: body.conversation_id, title: body.content, preview: "Hola", created, pending: false });
      return new Response(null, { status: 202 });
    }
    return Response.json({ pending: false, mode: "text", text: "Hola" });
  }));
  render(<ChatInbox onSpeaking={vi.fn()}/>);
  const log = within(await screen.findByRole("log"));
  await log.findByText("Sopa");
  fireEvent.click(screen.getByRole("button", { name: /Nuevo chat/ }));
  expect(within(screen.getByRole("log")).queryByText("Sopa")).toBeNull();
  const input = screen.getByLabelText("Mensaje");
  fireEvent.change(input, { target: { value: "Buenos días" } });
  fireEvent.keyDown(input, { key: "Enter" });
  await within(screen.getByRole("log")).findByText("Hola");
  expect(chats[0].id).not.toBe("original");
  expect(chats[0].title).toBe("Buenos días");
  fireEvent.click(screen.getByRole("button", { name: /Recetas/ }));
  await within(screen.getByRole("log")).findByText("Sopa");
  expect(within(screen.getByRole("log")).queryByText("Hola")).toBeNull();
});
