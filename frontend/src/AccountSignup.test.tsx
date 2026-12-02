import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AccountSignup } from "./AccountSignup";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("detects a country and submits the character only after an invitation is entered", async () => {
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    if (path.endsWith("/country")) return Response.json({ country: "CR" });
    expect(path).toBe("/api/v1/auth/signup");
    expect(JSON.parse(String(init?.body))).toEqual({
      display_name: "Atenea", username: "atenea", email: "atenea@example.com",
      country: "CR", invitation: "TEST-INVITATION",
    });
    return Response.json({ status: "pending" }, { status: 201 });
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<AccountSignup/>);
  expect(screen.getByRole("heading", { name: "Crea tu usuario" })).toBeTruthy();
  expect(screen.queryByText("OLIMPO")).toBeNull();
  const country = screen.getByLabelText<HTMLSelectElement>("País");
  await waitFor(() => expect(country.value).toBe("CR"));
  const submit = screen.getByRole<HTMLButtonElement>("button", { name: "Crear usuario" });
  fireEvent.change(screen.getByLabelText("Nombre completo"), { target: { value: "Atenea" } });
  fireEvent.change(screen.getByLabelText("Nombre de usuario"), { target: { value: "atenea" } });
  fireEvent.change(screen.getByLabelText("Correo electrónico"), { target: { value: "atenea@example.com" } });
  expect(submit.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Código de invitación"), { target: { value: "test-invitation" } });
  fireEvent.click(submit);
  expect(await screen.findByRole("heading", { name: "Usuario creado" })).toBeTruthy();
  expect(screen.getByText(/quedó pendiente de activación/)).toBeTruthy();
});
