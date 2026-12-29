import { useEffect, useState } from "react";
import { API_URL } from "../../lib/api";

type Entry = { controller: AbortController; subscribers: number; result: Promise<unknown> };
const inFlight = new Map<string, Entry>();

class PublicRequestError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(status === 404 ? "This page is no longer available." : "We couldn’t load this information. Please try again.");
    this.status = status;
  }
}

function startRequest(path: string, requestBody?: string) {
  const requestKey = requestBody ? `${path}\u0000${requestBody}` : path;
  const existing = inFlight.get(requestKey);
  if (existing) return existing;
  const controller = new AbortController();
  const result = fetch(API_URL + "/public/" + path, {
    method: requestBody ? "POST" : "GET",
    headers: requestBody ? { "Content-Type": "application/json" } : undefined,
    body: requestBody,
    signal: controller.signal,
    credentials: "omit",
    cache: "no-store",
  }).then(response => {
    if (!response.ok) throw new PublicRequestError(response.status);
    return response.json();
  }).finally(() => {
    if (inFlight.get(requestKey)?.controller === controller) inFlight.delete(requestKey);
  });
  const entry = { controller, subscribers: 0, result };
  inFlight.set(requestKey, entry);
  return entry;
}

type Result<T> = { path: string; data?: T; error?: string; missing?: boolean };
const directoryCache = new Map<string, { data: unknown; expires: number }>();

export function usePublicResource<T>(path: string | null, reusePublicDirectory = false, requestBody?: string) {
  const resultKey = path ? (requestBody ? `${path}\u0000${requestBody}` : path) : null;
  const [result, setResult] = useState<Result<T> | undefined>(() => {
    const cached = path && reusePublicDirectory && !requestBody ? directoryCache.get(path) : undefined;
    return resultKey && cached && cached.expires > Date.now() ? { path: resultKey, data: cached.data as T } : undefined;
  });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!path) return;
    const cached = reusePublicDirectory && !requestBody ? directoryCache.get(path) : undefined;
    if (cached && cached.expires > Date.now()) return;
    const requestKey = requestBody ? `${path}\u0000${requestBody}` : path;
    const entry = startRequest(path, requestBody);
    let active = true;
    entry.subscribers += 1;
    void entry.result.then(data => {
      if (active) {
        if (reusePublicDirectory && !requestBody) directoryCache.set(path, { data, expires: Date.now() + 60_000 });
        setResult({ path: requestKey, data: data as T });
      }
    }).catch(error => {
      if (active) setResult({
        path: requestKey,
        error: error instanceof PublicRequestError ? error.message : "Connection interrupted. Please try again.",
        missing: error instanceof PublicRequestError && error.status === 404,
      });
    });
    return () => {
      active = false;
      entry.subscribers -= 1;
      // A same-tick remount can reuse this public request.
      queueMicrotask(() => {
        if (entry.subscribers === 0 && inFlight.get(requestKey) === entry) {
          inFlight.delete(requestKey);
          entry.controller.abort();
        }
      });
    };
  }, [path, attempt, reusePublicDirectory, requestBody]);

  return {
    ...(result?.path === resultKey ? result : {}),
    loading: path !== null && result?.path !== resultKey,
    retry: () => {
      if (path && reusePublicDirectory && !requestBody) directoryCache.delete(path);
      setResult(undefined);
      setAttempt(previous => previous + 1);
    },
  };
}
