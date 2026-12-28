import type { CatalogueEstimate } from "./catalogueData";

export const visitsPath = "/home-care/visits/";

export type Assignment = {
  id: number; professional_id: number; professional_name: string; professional_role: string;
  starts_at: string; ends_at: string; expires_at: string; timezone: string; status: string; estimate: CatalogueEstimate;
};

export type HomeVisit = {
  id: number; state: string; status: string; version: number; organization_id: number; organization_name: string;
  timezone: string;
  service_id: number; service_name: string; professional_role: string; locality: string; postal_code: string;
  preferred_start: string; recurring_requested: boolean; completed_at: string | null;
  assignment: Assignment | null; estimate: CatalogueEstimate | null; final_charges: CatalogueEstimate | null;
  allowed_actions: string[]; patient_id?: number; patient_name?: string; patient_age?: number; patient_gender?: string;
  reason?: string; clinical_instructions?: string; assessment_notes?: string; requires_medication_order?: boolean;
  authorization_until?: string | null;
  address?: string; contact_phone?: string; identity_code?: string; clinical_appointment_id?: number | null;
  assessment_by_me?: boolean; clarification?: string;
  clarifications?: { id: number; message: string; created_at: string; actor_name?: string; actor_role?: string }[];
  assignment_history?: Assignment[];
};

export const stateLabels: Record<string, string> = {
  REQUESTED: "Requested", UNDER_ASSESSMENT: "Under assessment", CLARIFICATION: "Awaiting clarification",
  REJECTED: "Rejected", AWAITING_ASSIGNMENT: "Awaiting assignment", AWAITING_PROFESSIONAL: "Awaiting professional",
  AWAITING_PATIENT: "Awaiting patient confirmation", SCHEDULED: "Scheduled", EN_ROUTE: "En route",
  ARRIVED: "Arrived", IN_PROGRESS: "In progress", COMPLETED: "Completed", CANCELLED: "Cancelled", MISSED: "Missed",
};

export const isClosed = (state: string) => ["COMPLETED", "CANCELLED", "MISSED", "REJECTED"].includes(state);

function wallParts(zone: string, date: Date) {
  const formatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  return Object.fromEntries(formatter.formatToParts(date).map(part => [part.type, part.value]));
}

export function localVisitTime(instant: string, zone: string) {
  const parts = wallParts(zone, new Date(instant));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

export function visitStamp(instant: string, zone?: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: zone }).format(new Date(instant));
}

export function facilityInstant(local: string, zone: string) {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(local)) throw new Error("Enter a valid facility date and time.");
  const wall = Date.parse(local + ":00Z");
  const hours = 3600000;
  const offsets = new Set([-36, 0, 36].map(delta => {
    const sample = wall + delta * hours;
    return Date.parse(localVisitTime(new Date(sample).toISOString(), zone) + ":00Z") - sample;
  }));
  const valid = [...offsets].map(offset => new Date(wall - offset)).filter(date => localVisitTime(date.toISOString(), zone) === local);
  if (valid.length !== 1) throw new Error("This local time is skipped or repeated. Select a different time.");
  return valid[0].toISOString();
}
