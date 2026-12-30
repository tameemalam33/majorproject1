import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";
import { sessionSnapshot } from "./session";
import { emitSessionExpired } from "./authSessionSignals.mjs";

const dataChangedEvent = "mediqo:protected-data-changed";
const dataChangedStorageKey = "mediqo:protected-data-changed";

function broadcastProtectedDataChange() {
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
  const response = await apiFetch(path, options);
  const body = await response.json().catch(() => null);
  options.signal?.throwIfAborted();
  if (!token || token !== sessionSnapshot()) throw new Error("Your session changed. Sign in again.");
  if (typeof window !== "undefined") emitSessionExpired(response.status, window);
  if (!response.ok || body === null) {
    throw new ProtectedRequestError(responseError(body, "The service did not respond. Please try again."), response.status);
  }
  if (!/^(GET|HEAD|OPTIONS)$/i.test(options.method ?? "GET")) broadcastProtectedDataChange();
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
    const refreshTimer = window.setInterval(refreshWhenVisible, 60_000);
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
