// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { VoiceChat } from "./VoiceEngine";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("ignores late pauses and frees older recordings while retaining their text", async () => {
  let count = 0;
  const revoke = vi.fn();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:" + ++count;
    static revokeObjectURL = revoke;
  });
  const pause = vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  vi.stubGlobal("fetch", vi.fn(async (path: string, options: RequestInit) => {
    if (path.endsWith("/audio")) return new Response("RIFF");
    if (options.method === "POST") return new Response(null, { status: 202 });
    return Response.json({ pending: false, text: "Voz " + (count + 1), mode: "voice" });
  }));
  const speaking = vi.fn();
  const { unmount } = render(<VoiceChat onSpeaking={speaking}/>);
  const send = async (index: number) => {
    fireEvent.change(screen.getByLabelText("Mensaje"), { target: { value: "Hola" } });
    fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
    await screen.findByText("Voz " + index);
  };
  await send(1);
  await send(2);
  const [first, second] = screen.getAllByLabelText("Respuesta de voz de Artemis");
  fireEvent.playing(first);
  fireEvent.playing(second);
  expect(pause).toHaveBeenCalledOnce();
  fireEvent.pause(first);
  expect(speaking).toHaveBeenLastCalledWith(true);
  fireEvent.ended(second);
  expect(speaking).toHaveBeenLastCalledWith(false);
  await send(3);
  await send(4);
  await waitFor(() => expect(revoke).toHaveBeenCalledWith("blob:1"));
  expect(screen.getAllByLabelText("Respuesta de voz de Artemis")).toHaveLength(3);
  expect(screen.getByText(/Voz 1/).closest("details")).toBeNull();
  unmount();
  expect(revoke).toHaveBeenCalledTimes(4);
});
