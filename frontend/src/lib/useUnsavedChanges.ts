import { useEffect, useRef } from "react";
import { registerNavigationGuard } from "../app/navigation";

/** Protect edits from SPA links, browser history, reloads and tab closure. */
export function useUnsavedChanges(dirty: boolean, message = "You have unsaved changes. Leave this page?") {
  const dirtyRef = useRef(dirty);
  useEffect(() => { dirtyRef.current = dirty; }, [dirty]);
  useEffect(() => {
    const unregister = registerNavigationGuard(() => !dirtyRef.current || window.confirm(message));
    return () => { unregister(); };
  }, [message]);
  useEffect(() => {
    if (!dirty) return;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (!dirtyRef.current) return;
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [dirty]);
}
