import { discoveryMatches } from "./discoverySearch.mjs";

export interface PublicOrganization {
  id: number;
  name: string;
  type: string;
  city: string;
  state: string;
  address?: string;
  postal_code?: string;
  latitude?: string | null;
  longitude?: string | null;
  timezone?: string;
}

export interface Doctor {
  id: number;
  name: string;
  specialization: string;
  qualification: string;
  experience_years: number;
  consultation_fee: string;
  bio: string;
  is_license_verified?: boolean;
  organizations: PublicOrganization[];
  profile_picture_url?: string;
  rating_average?: number | null;
  rating_count?: number;
  rating_score?: number | null;
  distance_km?: number | null;
  next_available?: { scheduled_start: string; scheduled_end: string; timezone: string; organization_id: number; organization_name: string } | null;
}

export interface Hospital extends PublicOrganization {
  verification_status?: string;
  address: string;
  departments: string[];
  doctor_count: number;
  latitude?: string | null;
  longitude?: string | null;
  distance_km?: number | null;
}

export interface Story {
  id: number;
  title: string;
  description: string;
  category: string;
  cover_image_url: string;
  organization_name: string;
  organization_city: string;
  published_at: string | null;
  likes?: number;
  comments?: number;
  liked?: boolean;
  bookmarked?: boolean;
  author?: { id: number; profile_id: number | null; name: string; role: string } | null;
}

export interface NursePublicProfile {
  id: number;
  name: string;
  qualification: string;
  experience_years: number;
  is_verified: boolean;
  organizations: { id: number; name: string; city: string }[];
  articles: { id: number; title: string; published_at: string | null }[];
  rating_average: number | null;
  rating_count: number;
}

export interface HospitalProfile {
  id: number;
  name: string;
  organization_type: string;
  city: string;
  state: string;
  address_line: string;
  postal_code: string;
  email: string;
  phone_number: string;
  description: string;
  verification_status: string;
  logo_url: string;
  cover_image_url: string;
  facilities_and_services: unknown;
  operating_hours: unknown;
  departments: { id: number; name: string; description: string }[];
  doctors: Omit<Doctor, "organizations">[];
  active_stories: Story[];
}

export type DirectoryKind = "doctors" | "hospitals" | "stories";
export type Results<T> = { count: number; results: T[] };

const matches = (value: string, term: string) => discoveryMatches(value, term);

export function filterDoctors(doctors: Doctor[], filters: URLSearchParams) {
  const search = filters.get("search") ?? "";
  const city = filters.get("city") ?? "";
  const specialty = filters.get("specialization") ?? "";
  const organization = filters.get("organization");
  const max = filters.get("max_fee")?.trim();
  const requestedMinimum = Number(filters.get("min_rating") ?? 0);
  const minimumRating = Number.isFinite(requestedMinimum) ? requestedMinimum : 0;
  const sort = filters.get("sort");
  const found = doctors.filter(doctor => {
    const matchesMembership = doctor.organizations.some(member =>
      (!organization || String(member.id) === organization)
      && matches([member.city, member.address ?? "", member.postal_code ?? ""].join(" "), city));
    return matchesMembership && matches(doctor.specialization, specialty)
      && matches([doctor.name, doctor.specialization, doctor.qualification,
        ...doctor.organizations.flatMap(org => [org.address ?? "", org.postal_code ?? ""])].join(" "), search)
      && (!minimumRating || (doctor.rating_average !== null && doctor.rating_average !== undefined && doctor.rating_average >= minimumRating))
      && (!max || (Number.isFinite(Number(max)) && Number(doctor.consultation_fee) <= Number(max)));
  });
  if (sort === "top-rated") found.sort((a, b) => (b.rating_score ?? -1) - (a.rating_score ?? -1));
  if (sort === "lowest-fee") found.sort((a, b) => Number(a.consultation_fee) - Number(b.consultation_fee));
  return found;
}

export function filterHospitals(hospitals: Hospital[], filters: URLSearchParams) {
  const search = filters.get("search") ?? "";
  const city = filters.get("city") ?? "";
  const type = filters.get("type");
  return hospitals.filter(hospital =>
    matches([hospital.name, hospital.city, hospital.state, hospital.address, hospital.postal_code, ...hospital.departments].join(" "), search)
    && matches([hospital.city, hospital.address, hospital.postal_code].join(" "), city) && (!type || hospital.type === type));
}

export function directoryHref(kind: DirectoryKind, fields: Record<string, string> = {}, base = "") {
  const query = new URLSearchParams();
  Object.entries(fields).forEach(([key, value]) => {
    if (value.trim()) query.set(key, value.trim());
  });
  return base + "/" + kind + (query.size ? "?" + query : "");
}

export function safeImageUrl(value?: string) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : undefined;
  } catch {
    return undefined;
  }
}

export const locationLabel = (city: string, state: string) => [city, state].filter(Boolean).join(", ");

export function distanceKm(origin: { latitude: number; longitude: number }, latitude?: string | number | null, longitude?: string | number | null) {
  if (latitude === null || latitude === undefined || latitude === "" || longitude === null || longitude === undefined || longitude === "") return undefined;
  const lat = Number(latitude), lon = Number(longitude);
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180
    || !Number.isFinite(origin.latitude) || !Number.isFinite(origin.longitude)
    || Math.abs(origin.latitude) > 90 || Math.abs(origin.longitude) > 180) return undefined;
  const rad = Math.PI / 180;
  const dLat = (lat - origin.latitude) * rad;
  const dLon = (lon - origin.longitude) * rad;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(origin.latitude * rad) * Math.cos(lat * rad) * Math.sin(dLon / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

