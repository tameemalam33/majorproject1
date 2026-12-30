import { deepStrictEqual, equal, rejects } from "node:assert/strict";
import { test } from "node:test";
import { accessibleWorkspaceSections, isRole, readRoute, resolveWorkspaceReturnPath, workspaces, workspacePath } from "../src/app/routes.ts";
import { requireAccessToken, setSessionSnapshot } from "../src/lib/session.ts";
import { emitSessionExpired } from "../src/lib/authSessionSignals.mjs";
import { notificationSection } from "../src/features/clinical/notificationDestination.mjs";

test("each implemented workspace section survives a refresh", () => {
  for (const [role, workspace] of Object.entries(workspaces)) {
    for (const section of Object.keys(workspace.sections)) {
      deepStrictEqual(readRoute(workspacePath(role, section)), {
        page: "workspace", role, section, organizationId: null,
      });
    }
  }
});

test("organization context is scoped to the organization workspace", () => {
  deepStrictEqual(readRoute(workspacePath("ORGANIZATION_ADMIN", "stories", 42)), {
    page: "workspace", role: "ORGANIZATION_ADMIN", section: "stories", organizationId: 42,
  });
  for (const path of [
    "/workspace/patient/vault?organization=42",
    "/workspace/organization/stories?organization=0",
    "/workspace/organization/stories?organization=9007199254740992",
  ]) equal(readRoute(path).page, "missing");
});

test("every role can visit public routes and return to its authorized workspace context", () => {
  for (const role of Object.keys(workspaces)) {
    equal(readRoute("/").page, "home");
    equal(readRoute("/doctors").page, "directory");
    equal(resolveWorkspaceReturnPath(role, workspacePath(role)), workspacePath(role));
  }
  equal(resolveWorkspaceReturnPath("DOCTOR", "/workspace/doctor/availability?organization=42", [42]),
    "/workspace/doctor/availability?organization=42");
  equal(resolveWorkspaceReturnPath("DOCTOR", "/workspace/doctor/availability?organization=42", []),
    workspacePath("DOCTOR"));
  equal(resolveWorkspaceReturnPath("DOCTOR", "/workspace/patient/vault"), workspacePath("DOCTOR"));
  equal(resolveWorkspaceReturnPath("DOCTOR", "https://outside.invalid/workspace/doctor/overview"),
    workspacePath("DOCTOR"));
  equal(resolveWorkspaceReturnPath("SUPER_ADMIN", "/workspace/admin/settings", [], ["overview"]),
    workspacePath("SUPER_ADMIN"));
  equal(resolveWorkspaceReturnPath("SUPER_ADMIN", "/workspace/admin/settings", [], ["overview", "settings"]),
    "/workspace/admin/settings");
  equal(accessibleWorkspaceSections("SUPER_ADMIN", []).includes("settings"), false);
  equal(accessibleWorkspaceSections("SUPER_ADMIN", ["SETTINGS"]).includes("settings"), true);
});

test("legacy clinician directories resolve to the organization staff workspace", () => {
  for (const section of ["doctors", "nurses"]) {
    deepStrictEqual(readRoute(`/workspace/organization/${section}?organization=42`), {
      page: "workspace", role: "ORGANIZATION_ADMIN", section: "staff", organizationId: 42,
    });
  }
});

test("booking is refresh-safe and future features are unavailable", () => {
  deepStrictEqual(readRoute("/book/42"), { page: "book", doctorId: 42 });
  equal(readRoute("/book/-1").page, "missing");
  deepStrictEqual(readRoute("/workspace/receptionist/check-in?organization=42"), {
    page: "workspace", role: "RECEPTIONIST", section: "check-in", organizationId: 42,
  });
  equal(readRoute("/workspace/receptionist/vault").page, "missing");
  deepStrictEqual(readRoute("/workspace/nurse/notifications"), {
    page: "workspace", role: "NURSE", section: "notifications", organizationId: null,
  });
  equal(readRoute("/workspace/patient/medication-reminders").page, "workspace");
  equal(readRoute("/staff-invitation#token=synthetic").page, "staff-invitation");
  equal(readRoute("/workspace/patient/toString").page, "missing");
  equal(isRole("RECEPTIONIST"), true);
  equal(isRole("constructor"), false);
});

test("protected requests lose the previous token on account changes and logout", async () => {
  await rejects(requireAccessToken(), /session has expired/);
  setSessionSnapshot("synthetic-user-one");
  equal(await requireAccessToken(), "synthetic-user-one");
  setSessionSnapshot(null);
  await rejects(requireAccessToken(), /session has expired/);
  setSessionSnapshot("synthetic-user-two");
  equal(await requireAccessToken(), "synthetic-user-two");
  setSessionSnapshot(null);
  await rejects(requireAccessToken(), /session has expired/);
});

test("an API 401 dispatches the global session-expired signal", () => {
  let expired = false;
  const target = { dispatchEvent: event => { expired = event.type === "mediqo:session-expired"; return true; } };
  equal(emitSessionExpired(403, target), false);
  equal(expired, false);
  equal(emitSessionExpired(401, target), true);
  equal(expired, true);
});

test("notification quick actions open authorized resource lists without stale subject IDs", () => {
  equal(notificationSection("APPOINTMENT_CONFIRMED", "PATIENT"), "appointments");
  equal(notificationSection("HOME_CARE_UPDATE", "PATIENT"), "home-care");
  equal(notificationSection("QUEUE_CHANGED", "DOCTOR"), "queue");
  equal(notificationSection("QUEUE_CHANGED", "DOCTOR", "appointment-requested:2026-01-01T00:00:00+00:00"), "appointments");
  equal(notificationSection("TASK_ASSIGNED", "ORGANIZATION_ADMIN"), "staff");
  equal(notificationSection("HOME_CARE_PLAN", "RECEPTIONIST"), "home-care");
  equal(notificationSection("COMPLAINT_UPDATED", "SUPER_ADMIN"), null);
});
