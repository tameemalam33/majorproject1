export type Hours = Record<string, { start: string; end: string }[]>;
export type ProfessionalRole = "DOCTOR" | "NURSE";

export interface CatalogueService {
  id: number;
  organization_id: number;
  name: string;
  description: string;
  professional_role: ProfessionalRole;
  qualification_requirements: string;
  duration_minutes: number;
  operating_hours: Hours;
  currency: string;
  service_fee: string;
  professional_fee: string;
  additional_fee: string;
  additional_fee_description: string;
  recurring_eligible: boolean;
  requires_medication_order: boolean;
  is_active: boolean;
}

export interface CatalogueOrganization {
  id: number;
  name: string;
  city: string;
  state: string;
  timezone: string;
}

export interface CoverageArea {
  id: number;
  organization_id: number;
  locality: string;
  postal_code: string;
  travel_buffer_minutes: number;
  travel_fee: string;
  travel_notes: string;
  is_active: boolean;
}

export interface CatalogueEstimate {
  currency: string;
  service_fee: string;
  professional_fee: string;
  travel_fee: string;
  additional_fee: string;
  total: string;
}

export interface DiscoverableService extends CatalogueService {
  organization: CatalogueOrganization;
  coverage: (CoverageArea & { estimate: CatalogueEstimate })[];
}

export interface CatalogueStaff {
  id: number;
  name: string;
  role: ProfessionalRole;
  qualification: string;
}

export interface Eligibility {
  id: number;
  service_id: number;
  staff_id: number;
  is_active: boolean;
  eligible: boolean;
}

export const weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const roleLabels: Record<ProfessionalRole, string> = { DOCTOR: "Doctor", NURSE: "Nurse" };

export function charge(amount: string, currency: string) {
  return new Intl.NumberFormat(undefined, {
    style: "currency", currency, currencyDisplay: "code", maximumFractionDigits: 2, minimumFractionDigits: 2,
  }).format(Number(amount));
}
