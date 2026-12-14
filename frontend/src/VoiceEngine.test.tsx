// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { VoiceChat } from "./VoiceEngine";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it("plays an audio-only reply with a synchronized speaking state and optional transcript", async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(new Response(null, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ pending: false, text: "Hola.", mode: "voice", autoplay: false }))
    .mockResolvedValueOnce(new Response(new TextEncoder().encode("RIFF"), { headers: { "Content-Type": "audio/wav" } }));
  vi.stubGlobal("fetch", fetch);
  Object.defineProperty(URL, "createObjectURL", { value: vi.fn(() => "blob:artemis"), configurable: true });
  Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
  const speaking = vi.fn();
  render(<VoiceChat onSpeaking={speaking}/>);
  fireEvent.change(screen.getByLabelText("Mensaje"), { target: { value: "Dímelo con tu voz." } });
  fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
  const audio = await screen.findByLabelText("Respuesta de voz de Artemis");
  expect(screen.queryByText("Artemis", { selector: "strong" })).toBeNull();
  expect(screen.getByText("Transcripción")).toBeDefined();
  expect(screen.getByRole("link", { name: "Descargar audio" }).getAttribute("href")).toBe("blob:artemis");
  fireEvent.playing(audio);
  expect(speaking).toHaveBeenLastCalledWith(true);
  fireEvent.pause(audio);
  expect(speaking).toHaveBeenLastCalledWith(false);
  fireEvent.playing(audio);
  fireEvent.ended(audio);
  expect(speaking).toHaveBeenLastCalledWith(false);
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3));
});
