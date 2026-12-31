import { deepEqual, equal, throws } from "node:assert/strict";
import { test } from "node:test";
import { readRoute, workspacePath } from "../src/app/routes.ts";
import { appointmentActions, clinicalHref, hasCareEncounter, idFromQuery, scopedApi, vitalMeasurements } from "../src/features/clinical/clinicalData.ts";
import { notificationDetailQuery, notificationSection } from "../src/features/clinical/notificationDestination.mjs";

test("clinician routes preserve facility context and legacy addresses", () => {
  deepEqual(readRoute(clinicalHref("DOCTOR", "records", 23, { patient: 4, appointment: 18 })), {
    page: "workspace", section: "records", role: "DOCTOR", organizationId: 23,
  });
  deepEqual(readRoute("/workspace/nurse/patient-care?organization=29&task=22"), {
    page: "workspace", section: "patient-care", role: "NURSE", organizationId: 29,
  });
  equal(readRoute("/workspace/nurse/schedule").section, "assignments");
  equal(readRoute("/workspace/doctor/prescriptions").section, "records");
  equal(readRoute("/workspace/nurse/patient-care?organization=0").page, "missing");
  equal(readRoute("/workspace/patient/overview?organization=3").page, "missing");
});

test("public entry points and role notification destinations preserve workspace context", () => {
  equal(readRoute("/").page, "home");
  deepEqual(readRoute("/stories"), { page: "directory", kind: "stories" });
  for (const role of ["PATIENT", "DOCTOR", "NURSE", "RECEPTIONIST", "ORGANIZATION_ADMIN", "SUPER_ADMIN"]) {
    const organizationScoped = ["DOCTOR", "NURSE", "RECEPTIONIST", "ORGANIZATION_ADMIN"].includes(role);
    const destination = readRoute(workspacePath(role, "notifications", organizationScoped ? 23 : undefined));
    equal(destination.page, "workspace");
    equal(destination.role, role);
    equal(destination.section, "notifications");
    equal(destination.organizationId, organizationScoped ? 23 : null);
  }
});

test("query helpers preserve the explicit facility and reject malformed IDs", () => {
  const path = scopedApi("/vitals/", 43, { patient_id: 7, organization_id: 9, care_task_id: 2 });
  const query = new URL(path, "https://example.test").searchParams;
  equal(query.get("organization_id"), "43");
  equal(query.get("care_task_id"), "2");
  equal(idFromQuery("05"), undefined);
  equal(idFromQuery("9007199254740992"), undefined);
  equal(idFromQuery("18"), 18);
});

test("appointment actions mirror the existing care status rules", () => {
  deepEqual(appointmentActions("PENDING"), ["ACCEPT", "REJECT", "CANCEL"]);
  deepEqual(appointmentActions("CONFIRMED"), ["COMPLETE", "CANCEL"]);
  deepEqual(appointmentActions("COMPLETED"), []);
  equal(hasCareEncounter("PENDING"), false);
  equal(hasCareEncounter("COMPLETED"), true);
});

test("vitals retain entered measurements and omit blank or unsupported fields", () => {
  deepEqual(vitalMeasurements(new Map([
    ["temperature", "36.7"], ["heart_rate", "72"], ["height", ""], ["blood_glucose", "99"],
  ])), { temperature: 36.7, heart_rate: 72 });
  throws(() => vitalMeasurements(new Map()), /at least one measurement/);
  throws(() => vitalMeasurements(new Map([["oxygen_saturation", "105"]])), /between 50 and 100/);
  throws(() => vitalMeasurements(new Map([["systolic_bp", "110"], ["diastolic_bp", "110"]])), /must be lower/);
});

test("notifications route to role-specific records and preserve appointment/task context", () => {
  equal(notificationSection("PLATFORM_CASE_UPDATE", "SUPER_ADMIN"), "cases");
  equal(notificationSection("HOME_CARE_UPDATE", "SUPER_ADMIN"), "home-care");
  equal(notificationDetailQuery("QUEUE_CHANGED", "DOCTOR", 72, "appointment-requested:v1"), "appointment=72");
  equal(notificationDetailQuery("TASK_ASSIGNED", "NURSE", 72, "18:assigned"), "task=18");
  equal(notificationDetailQuery("PLATFORM_CASE_UPDATE", "SUPER_ADMIN", 9, "2"), "case=9");
  equal(notificationDetailQuery("COMPLAINT_UPDATED", "PATIENT", 14, "3"), "complaint=14");
  equal(notificationDetailQuery("PRESCRIPTION_ISSUED", "PATIENT", 72, "44"), "prescription=44");
  equal(notificationDetailQuery("TASK_ASSIGNED", "NURSE", 72, "bad:assigned"), "");
});
