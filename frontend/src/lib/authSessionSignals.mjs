export function emitSessionExpired(status, target = globalThis.window) {
  if (status !== 401 || typeof target?.dispatchEvent !== "function") return false;
  target.dispatchEvent(new Event("mediqo:session-expired"));
  return true;
}
