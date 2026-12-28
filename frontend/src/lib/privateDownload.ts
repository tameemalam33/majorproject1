import { apiFetch } from "./api";
import { responseError, ProtectedRequestError } from "./protectedResource";

export async function downloadPrivateFile(path: string, signal?: AbortSignal) {
  const response = await apiFetch(path, { signal });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ProtectedRequestError(responseError(body, "The protected file could not be downloaded."), response.status);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const filename = disposition.match(/filename="?([^";]+)"?/i)?.[1] ?? "verification-evidence";
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.hidden = true;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
