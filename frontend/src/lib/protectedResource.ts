import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";
import { sessionSnapshot } from "./session";
import { emitSessionExpired } from "./authSessionSignals.mjs";

const dataChangedEvent = "mediqo:protected-data-changed";
const dataChangedStorageKey = "mediqo:protected-data-changed";
const inFlightReads = new Map<string, Promise<{ status: number; ok: boolean; body: unknown }>>();

function broadcastProtectedDataChange() {
  // A mutation may invalidate an in-flight read; don't let a new subscriber
  // after the mutation reuse the older snapshot.
  inFlightReads.clear();
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(dataChangedEvent));
  try {
    // The storage event reaches other Mediqo tabs without carrying clinical data.
    window.localStorage.setItem(dataChangedStorageKey, `${Date.now()}-${Math.random()}`);
  } catch { /* Same-tab refresh remains available if storage is blocked. */ }
}

export function responseError(body: { error?: unknown; fields?: unknown } | null, fallback: string) {
  const detail = body?.fields;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const message = Object.values(detail).flat().find(value => typeof value === "string");
    if (typeof message === "string") return message;
  }
  return typeof body?.error === "string" ? body.error : fallback;
}

export class ProtectedRequestError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function protectedRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = sessionSnapshot();
  const method = (options.method ?? "GET").toUpperCase();
  let status: number;
  let ok: boolean;
  let body: unknown;
  if (method === "GET") {
    const headers = new Headers(options.headers);
    const headerKey = [...headers.entries()].sort(([left], [right]) => left.localeCompare(right))
      .map(([name, value]) => `${name}:${value}`).join("|");
    const key = `${token ?? ""}\u0000${path}\u0000${headerKey}`;
    let pending = inFlightReads.get(key);
    if (!pending) {
      pending = apiFetch(path, { ...options, signal: undefined }).then(async response => ({
        status: response.status, ok: response.ok, body: await response.json().catch(() => null),
      }));
      inFlightReads.set(key, pending);
      void pending.finally(() => { if (inFlightReads.get(key) === pending) inFlightReads.delete(key); }).catch(() => {});
    }
    ({ status, ok, body } = await pending);
  } else {
    const response = await apiFetch(path, options);
    status = response.status;
    ok = response.ok;
    body = await response.json().catch(() => null);
  }
  options.signal?.throwIfAborted();
  if (!token || token !== sessionSnapshot()) throw new Error("Your session changed. Sign in again.");
  if (typeof window !== "undefined") emitSessionExpired(status, window);
  if (!ok || body === null) {
    throw new ProtectedRequestError(responseError(body as { error?: unknown; fields?: unknown } | null, "The service did not respond. Please try again."), status);
  }
  if (!/^(GET|HEAD|OPTIONS)$/i.test(method)) broadcastProtectedDataChange();
  return body as T;
}

export function useProtectedResource<T>(path: string) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{ path: string; revision: number; data?: T; error?: string }>();
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const refresh = () => setRevision(value => value + 1);
    const refreshFromStorage = (event: StorageEvent) => {
      if (event.key === dataChangedStorageKey) refresh();
    };
    const refreshWhenVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    const refreshTimer = window.setInterval(refreshWhenVisible, 5 * 60_000);
    window.addEventListener(dataChangedEvent, refresh);
    window.addEventListener("storage", refreshFromStorage);
    window.addEventListener("focus", refreshWhenVisible);
    document.addEventListener("visibilitychange", refreshWhenVisible);
    void protectedRequest<T>(path, { signal }).then(data => {
      if (!signal.aborted) setResult({ path, revision, data });
    }).catch(error => {
      if (!signal.aborted) setResult({
        path, revision, error: error instanceof Error ? error.message : "Please try again.",
      });
    });
    return () => {
      controller.abort();
      window.clearInterval(refreshTimer);
      window.removeEventListener(dataChangedEvent, refresh);
      window.removeEventListener("storage", refreshFromStorage);
      window.removeEventListener("focus", refreshWhenVisible);
      document.removeEventListener("visibilitychange", refreshWhenVisible);
    };
  }, [path, revision]);
  const current = result?.path === path && result.revision === revision ? result : undefined;
  return { data: current?.data, error: current?.error, loading: !current, reload: () => setRevision(value => value + 1) };
}

export function useActionSignal() {
  const controller = useRef<AbortController>(null);
  useEffect(() => {
    const current = new AbortController();
    controller.current = current;
    return () => current.abort();
  }, []);
  return useCallback(() => controller.current?.signal, []);
}
