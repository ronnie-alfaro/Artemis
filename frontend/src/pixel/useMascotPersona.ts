import { useEffect, useState } from "react";
import { apiFetch } from "../api";
import { personaMotion } from "./persona-motion";

type Directory = {
  agents: { id: string }[];
  connections: { provider: string; agent_id: string }[];
};
type Source = { scope: string; path: string; persona: string };

export function agentPersonaPath(agent: string) {
  return `/api/v1/agent-directory/${encodeURIComponent(agent)}/persona`;
}

async function read<T>(path: string, signal: AbortSignal): Promise<T | null> {
  const response = await apiFetch(path, { signal });
  return response.ok ? response.json() : null;
}

async function defaultPaths(account: boolean, signal: AbortSignal): Promise<string[]> {
  if (!account) return ["/api/v1/persona/whatsapp", "/api/v1/persona/telegram"];
  const directory = await read<Directory>("/api/v1/agent-directory", signal);
  const agent = directory?.connections.find(item => item.provider === "whatsapp")?.agent_id
    ?? directory?.connections[0]?.agent_id ?? directory?.agents[0]?.id;
  return agent ? [agentPersonaPath(agent)] : [];
}

export function useMascotPersona(scope: string | undefined, account: boolean) {
  const [source, setSource] = useState<Source>();
  const [reaction, setReaction] = useState(0);
  const active = scope && scope === source?.scope ? source : undefined;
  const storageKey = scope ? `artemis_mascot_persona:${scope}` : undefined;
  const activePath = active?.path;

  useEffect(() => {
    if (!scope || !storageKey || activePath) return;
    const controller = new AbortController();
    const { signal } = controller;
    async function load(key: string, sourceScope: string) {
      let preferred: string | null = null;
      try { preferred = localStorage.getItem(key); } catch { /* Browser storage is optional. */ }
      // The stored value is a selection, never an arbitrary request URL.
      if (preferred && !(account
        ? /^\/api\/v1\/agent-directory\/[\w-]+\/persona$/.test(preferred)
        : /^\/api\/v1\/persona\/(whatsapp|telegram)$/.test(preferred))) preferred = null;
      async function tryPath(path: string) {
        const profile = await read<{ persona: string }>(path, signal);
        if (!signal.aborted && typeof profile?.persona === "string") {
          setSource({ scope: sourceScope, path, persona: profile.persona });
          return true;
        }
        return false;
      }
      if (preferred && await tryPath(preferred)) return;
      if (signal.aborted) return;
      for (const path of await defaultPaths(account, signal)) {
        if (signal.aborted || (path !== preferred && await tryPath(path))) return;
      }
    }
    void load(storageKey, scope).catch(() => { /* Use the balanced motion while the persona is unavailable. */ });
    return () => controller.abort();
  }, [account, activePath, scope, storageKey]);

  function select(path: string, persona: string) {
    if (!scope || !storageKey) return;
    try { localStorage.setItem(storageKey, path); } catch { /* Keep the choice for this session. */ }
    setSource({ scope, path, persona });
    setReaction(value => value + 1);
  }

  function saved(path: string, persona: string) {
    if (active?.path !== path) return;
    setSource({ ...active, persona });
    setReaction(value => value + 1);
  }

  function removed(path: string) {
    if (activePath !== path || !storageKey) return;
    try { localStorage.removeItem(storageKey); } catch { /* Ignore unavailable storage. */ }
    setSource(undefined);
  }

  return { path: activePath, motion: personaMotion(active?.persona ?? ""), select, saved, removed, reaction };
}

export type MascotPersona = Pick<ReturnType<typeof useMascotPersona>, "path" | "select" | "saved" | "removed">;
