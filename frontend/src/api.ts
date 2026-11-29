export function apiFetch(path: string, init: RequestInit = {}) {
  const token = sessionStorage.getItem("artemis_admin_token");
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(path, { ...init, headers }).then(response => {
    if (response.status === 401) window.dispatchEvent(new Event("artemis-session-expired"));
    return response;
  });
}
export const dateTime = (value: string) => new Date(value).toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
