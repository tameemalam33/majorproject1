import { useSyncExternalStore, type MouseEvent } from "react";
import { readRoute } from "./routes";

const navigationEvent = "mediqo:navigate";
const currentPath = () => window.location.pathname + window.location.search + window.location.hash;
const navigationGuards = new Set<() => boolean>();
let lastLocation = currentPath();

export function registerNavigationGuard(guard: () => boolean) {
  navigationGuards.add(guard);
  return () => navigationGuards.delete(guard);
}

function mayLeave() {
  for (const guard of navigationGuards) if (!guard()) return false;
  return true;
}

function handlePopState() {
  const next = currentPath();
  if (!mayLeave()) {
    window.history.pushState(null, "", lastLocation);
    return;
  }
  lastLocation = next;
  window.dispatchEvent(new Event(navigationEvent));
}
window.addEventListener("popstate", handlePopState);

function subscribe(notify: () => void) {
  window.addEventListener("hashchange", notify);
  window.addEventListener(navigationEvent, notify);
  return () => {
    window.removeEventListener("hashchange", notify);
    window.removeEventListener(navigationEvent, notify);
  };
}

export function useRoute() {
  return readRoute(useLocation());
}

export function useLocation() {
  return useSyncExternalStore(subscribe, currentPath);
}

export function navigate(path: string, replace = false, force = false) {
  if (path === currentPath()) {
    if (path.includes("#")) document.getElementById(path.split("#")[1])?.scrollIntoView();
    return;
  }
  if (!force && !mayLeave()) return;
  if (replace) window.history.replaceState(null, "", path);
  else window.history.pushState(null, "", path);
  lastLocation = currentPath();
  window.dispatchEvent(new Event(navigationEvent));
  if (!path.includes("#")) window.scrollTo({ top: 0, behavior: "instant" });
}

export function followLink(event: MouseEvent<HTMLAnchorElement>, onNavigate?: () => void) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey ||
      event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  onNavigate?.();
  navigate(event.currentTarget.pathname + event.currentTarget.search + event.currentTarget.hash);
}
