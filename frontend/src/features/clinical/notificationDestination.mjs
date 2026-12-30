const clinicalRoles = new Set(["DOCTOR", "NURSE"]);
const workspaceRoles = new Set(["PATIENT", "ORGANIZATION_ADMIN", "RECEPTIONIST"]);

export function notificationSection(kind, role, eventKey = "") {
  if (kind.startsWith("HOME_CARE_")) return workspaceRoles.has(role) || clinicalRoles.has(role) ? "home-care" : null;
  if (role === "PATIENT") {
    if (kind === "PRESCRIPTION_ISSUED") return "prescriptions";
    if (kind === "FOLLOW_UP" || kind === "FOLLOW_UP_REMINDER") return "follow-ups";
    if (kind === "MEDICATION_REMINDER") return "medication-reminders";
    if (kind === "MEDICAL_RECORD_UPDATED") return "records";
    if (kind === "VAULT_PERMISSION_CHANGED") return "access-control";
    if (kind === "COMPLAINT_UPDATED") return "feedback";
    return "appointments";
  }
  if (role === "DOCTOR") {
    if (kind === "QUEUE_CHANGED") return eventKey.startsWith("appointment-") ? "appointments" : "queue";
    if (kind === "PRESCRIPTION_ISSUED" || kind === "CLINICAL_MESSAGE") return "records";
    if (kind === "TASK_ASSIGNED" || kind === "TASK_COMPLETED") return "patients";
    return "appointments";
  }
  if (role === "NURSE") return "assignments";
  if (role === "ORGANIZATION_ADMIN") return kind === "TASK_ASSIGNED" || kind === "TASK_COMPLETED" ? "staff" : "appointments";
  if (role === "RECEPTIONIST") return "appointments";
  return null;
}
