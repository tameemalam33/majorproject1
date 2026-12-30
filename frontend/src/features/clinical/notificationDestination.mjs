const clinicalRoles = new Set(["DOCTOR", "NURSE"]);
const workspaceRoles = new Set(["PATIENT", "ORGANIZATION_ADMIN", "RECEPTIONIST"]);

export function notificationSection(kind, role, eventKey = "") {
  if (kind.startsWith("HOME_CARE_")) return workspaceRoles.has(role) || clinicalRoles.has(role) || role === "SUPER_ADMIN" ? "home-care" : null;
  if (role === "SUPER_ADMIN") return kind === "PLATFORM_CASE_UPDATE" ? "cases" : null;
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
    if (kind === "TASK_COMPLETED") return "appointments";
    if (kind === "CLINICAL_MESSAGE") return "appointments";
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

export function notificationDetailQuery(kind, role, subjectId, eventKey = "") {
  if (kind === "HOME_CARE_PLAN") return "plans=1";
  if (kind.startsWith("HOME_CARE_")) return `visit=${subjectId}`;
  if (role === "SUPER_ADMIN" && kind === "PLATFORM_CASE_UPDATE") return `case=${subjectId}`;
  if (role === "PATIENT" && kind === "COMPLAINT_UPDATED") return `complaint=${subjectId}`;
  if (role === "PATIENT" && kind === "PRESCRIPTION_ISSUED") {
    const prescriptionId = Number(eventKey);
    if (Number.isSafeInteger(prescriptionId) && prescriptionId > 0) return `prescription=${prescriptionId}`;
  }
  if (["APPOINTMENT_CONFIRMED", "APPOINTMENT_CANCELLED", "APPOINTMENT_RESCHEDULED"].includes(kind)
    || kind === "CLINICAL_MESSAGE" || kind === "TASK_COMPLETED"
    || kind === "QUEUE_CHANGED" && (eventKey.startsWith("appointment-")
      || ["PATIENT", "ORGANIZATION_ADMIN", "RECEPTIONIST"].includes(role))) return `appointment=${subjectId}`;
  if (role === "NURSE" && kind === "TASK_ASSIGNED") {
    const taskId = Number(eventKey.split(":", 1)[0]);
    if (Number.isSafeInteger(taskId) && taskId > 0) return `task=${taskId}`;
  }
  if (role === "DOCTOR" && kind === "TASK_COMPLETED") return `appointment=${subjectId}`;
  return "";
}
