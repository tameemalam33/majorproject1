import { useState, type FormEvent } from "react";
import { ArrowUp, Filter, MapPin, Search, Star } from "lucide-react";
import { navigate, useLocation } from "../../app/navigation";
import { Button } from "../../components/ui";
import { directoryHref, type DirectoryKind, type Doctor, type Hospital, type Results, type Story } from "./data";
import { DoctorCard, HospitalCard, StoryCard } from "./PublicCards";
import { PublicLink, PublicLoading, PublicStatus } from "./PublicLayout";
import { usePublicResource } from "./usePublicResource";
import { AddressAutocomplete } from "./AddressAutocomplete";
import { patientRequest, usePatientResource } from "../patient/patientRequest";
import { Feedback } from "../patient/PatientUI";

type Favorite = { id: number; target_type: "doctor" | "hospital"; target_id: number; name: string; path: string; available: boolean };

export default function Directory(props: { kind: DirectoryKind; onBookDoctor: (doctor: Doctor | number) => void; workspace?: boolean }) {
  return props.workspace ? <PatientDirectory {...props} /> : <DirectoryContent {...props} />;
}

function PatientDirectory(props: { kind: DirectoryKind; onBookDoctor: (doctor: Doctor | number) => void; workspace?: boolean }) {
  const favorites = usePatientResource<{ favorites: Favorite[] }>("/patient/favorites/");
  const [busyKey, setBusyKey] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  async function toggle(type: "doctor" | "hospital", targetId: number) {
    const key = `${type}:${targetId}`;
    if (busyKey) return;
    const existing = favorites.data?.favorites.find(item => item.target_type === type && item.target_id === targetId);
    setBusyKey(key); setMessage(""); setError("");
    try {
      if (existing) await patientRequest(`/patient/favorites/${existing.id}/`, { method: "DELETE" });
      else await patientRequest("/patient/favorites/", { method: "POST", body: JSON.stringify({
        [type === "doctor" ? "doctor_id" : "organization_id"]: targetId,
      }) });
      favorites.reload();
      setMessage(existing ? `${existing.name} removed from favorites.` : "Saved to favorites.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Favorites could not be updated.");
    } finally { setBusyKey(""); }
  }
  const favoriteIds = new Set((favorites.data?.favorites ?? []).map(item => `${item.target_type}:${item.target_id}`));
  return <><DirectoryContent {...props} favoriteIds={favoriteIds} busyKey={busyKey} onFavoriteToggle={toggle} />
    <div className="public-container"><Feedback message={message} error={error} />
      {favorites.data?.favorites.length ? <section className="ds-card patient-favorites-summary" aria-label="Saved healthcare providers">
        <h2>Saved providers and hospitals</h2>
        <ul>{favorites.data.favorites.map(item => <li key={item.id}>
          <PublicLink href={item.path}>{item.name}</PublicLink>{!item.available && <span>Currently unavailable</span>}
          <Button variant="ghost" onClick={() => void toggle(item.target_type, item.target_id)}>Remove</Button>
        </li>)}</ul>
      </section> : null}
    </div>
  </>;
}

const labels = {
  doctors: { title: "Find a doctor", intro: "Compare professional profiles and find a doctor at an approved hospital or clinic.", item: "doctor" },
  hospitals: { title: "Explore hospitals and clinics", intro: "Browse approved facilities, their departments, and the doctors who practice there.", item: "facility" },
  stories: { title: "Healthcare stories", intro: "Read published updates from organizations on Mediqo.", item: "story" },
};

function DirectoryContent({ kind, onBookDoctor, workspace = false, favoriteIds, onFavoriteToggle, busyKey }: {
  kind: DirectoryKind; onBookDoctor: (doctor: Doctor | number) => void; workspace?: boolean;
  favoriteIds?: Set<string>; onFavoriteToggle?: (type: "doctor" | "hospital", id: number) => void; busyKey?: string;
}) {
  const base = workspace ? "/workspace/patient" : "";
  const [origin, setOrigin] = useState<{ latitude: number; longitude: number } | undefined>(() => {
    try {
      const value = sessionStorage.getItem("mediqo-nearby-origin");
      const parsed = value ? JSON.parse(value) as { latitude?: number; longitude?: number } : undefined;
      if (parsed && Number.isFinite(parsed.latitude) && Number.isFinite(parsed.longitude)
        && Math.abs(parsed.latitude!) <= 90 && Math.abs(parsed.longitude!) <= 180) {
        return { latitude: parsed.latitude!, longitude: parsed.longitude! };
      }
    } catch { /* location remains optional; manual locality search stays available */ }
    return undefined;
  });
  const [locationMessage, setLocationMessage] = useState("");
  const location = useLocation();
  const url = new URL(location, window.location.origin);
  const filters = url.searchParams;
  const requestParams = new URLSearchParams(filters);
  requestParams.set("page", filters.get("page") ?? "1");
  requestParams.set("page_size", "12");
  if (origin && (!requestParams.has("sort") || requestParams.get("sort") === "relevance")) requestParams.set("sort", "distance");
  const locationRequestBody = origin ? JSON.stringify({
    ...Object.fromEntries(requestParams), latitude: origin.latitude, longitude: origin.longitude,
  }) : undefined;
  const directoryPath = (kind === "stories" ? "community/feed/" : kind + "/") + "?" + requestParams.toString();
  const query = usePublicResource<Results<Doctor | Hospital | Story> & {
    page: number; page_size: number; has_next: boolean; has_previous: boolean;
  }>(directoryPath, workspace, locationRequestBody);
  const { title, intro } = labels[kind];
  const results = query.data?.results ?? [];
  const doctors = kind === "doctors" ? results as Doctor[] : [];
  const hospitals = kind === "hospitals" ? results as Hospital[] : [];
  const nextAvailableBody = kind === "doctors" && doctors.length
    ? JSON.stringify({ doctor_ids: doctors.map(doctor => doctor.id), days: 7 }) : undefined;
  const nextAvailableQuery = usePublicResource<{ results: { doctor_id: number; next_available: Doctor["next_available"] }[] }>(
    nextAvailableBody ? "next-available/" : null, false, nextAvailableBody,
  );
  const nextAvailableByDoctor = new Map((nextAvailableQuery.data?.results ?? []).map(row => [row.doctor_id, row.next_available]));
  const [presentation, setPresentation] = useState<"list" | "map">("list");
  const [mapTargetId, setMapTargetId] = useState("");
  const cities = [...new Set(kind === "doctors"
    ? doctors.flatMap(doctor => doctor.organizations.map(org => org.city))
    : hospitals.map(hospital => hospital.city))].filter(Boolean).sort();
  const specialties = [...new Set(doctors.map(doctor => doctor.specialization).filter(Boolean))].sort();
  const found = results;
  function distanceFor(item: Doctor | Hospital | Story) {
    if (kind === "stories") return undefined;
    const distance = (item as Doctor | Hospital).distance_km;
    return distance === null || distance === undefined ? undefined : distance;
  }
  const ordered = found;
  const currentSpecialty = filters.get("specialization") ?? "";
  const association = filters.get("organization");
  const affiliatedName = doctors.flatMap(doctor => doctor.organizations).find(org => String(org.id) === association)?.name;
  const activeFilters = [...filters.entries()].filter(([key]) => !["sort", "page", "page_size"].includes(key));
  const advancedFilterCount = [...filters.keys()].filter(key => ["specialization", "max_fee", "experience_min", "radius_km", "min_rating", "availability_within_days", "type", "category", "organization", "organization_id"].includes(key)).length;
  const mapItems = kind === "hospitals"
    ? hospitals.filter(item => item.latitude != null && item.longitude != null && Number.isFinite(Number(item.latitude))
      && Number.isFinite(Number(item.longitude)) && Math.abs(Number(item.latitude)) <= 90 && Math.abs(Number(item.longitude)) <= 180).map(item => ({
      id: `hospital-${item.id}`, name: item.name, place: [item.city, item.state].filter(Boolean).join(", "),
      latitude: Number(item.latitude), longitude: Number(item.longitude),
    }))
    : doctors.flatMap(doctor => doctor.organizations.filter(org => org.latitude != null && org.longitude != null
      && Number.isFinite(Number(org.latitude)) && Number.isFinite(Number(org.longitude))
      && Math.abs(Number(org.latitude)) <= 90 && Math.abs(Number(org.longitude)) <= 180).map(org => ({
      id: `doctor-${doctor.id}-${org.id}`, name: doctor.name, place: org.name + (org.city ? `, ${org.city}` : ""),
      latitude: Number(org.latitude), longitude: Number(org.longitude),
    })));
  const selectedMapItem = mapItems.find(item => item.id === mapTargetId) ?? mapItems[0];
  const mapBounds = selectedMapItem ? `${selectedMapItem.longitude - 0.018},${selectedMapItem.latitude - 0.012},${selectedMapItem.longitude + 0.018},${selectedMapItem.latitude + 0.012}` : "";
  const mapUrl = selectedMapItem ? `https://www.openstreetmap.org/export/embed.html?bbox=${encodeURIComponent(mapBounds)}&layer=mapnik&marker=${selectedMapItem.latitude}%2C${selectedMapItem.longitude}` : "";

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = new URLSearchParams(filters);
    for (const key of ["search", "city", "specialization", "max_fee", "experience_min", "radius_km", "min_rating", "availability_within_days", "type", "category", "organization", "organization_id", "sort"]) {
      if (!form.has(key)) continue;
      const value = String(form.get(key) ?? "").trim();
      if (value) next.set(key, value); else next.delete(key);
    }
    next.set("page", "1");
    navigate(directoryHref(kind, Object.fromEntries(next), base));
  }

  function removeFilter(key: string) {
    const next = new URLSearchParams(filters);
    next.delete(key);
    next.set("page", "1");
    navigate(directoryHref(kind, Object.fromEntries(next), base));
  }

  function requestCurrentLocation() {
    setLocationMessage("");
    if (!navigator.geolocation) { setLocationMessage("Location is unavailable in this browser. Search by city or locality instead."); return; }
    navigator.geolocation.getCurrentPosition(position => {
      const coordinates = { latitude: position.coords.latitude, longitude: position.coords.longitude };
      setOrigin(coordinates);
      try { sessionStorage.setItem("mediqo-nearby-origin", JSON.stringify(coordinates)); } catch { /* session storage may be unavailable */ }
      setLocationMessage("Nearby results are sorted by straight-line distance. This is not driving distance or a Home Care eligibility check.");
    }, () => setLocationMessage("Location permission was unavailable. Search by city or locality instead."),
    { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 });
  }

  function clearNearby() {
    setOrigin(undefined);
    try { sessionStorage.removeItem("mediqo-nearby-origin"); } catch { /* session storage may be unavailable */ }
    if (filters.has("radius_km")) {
      const next = new URLSearchParams(filters);
      next.delete("radius_km"); next.set("page", "1");
      navigate(directoryHref(kind, Object.fromEntries(next), base));
    }
    setLocationMessage("Location sorting is off.");
  }

  return <>
    <section className="public-intro">
      <div className="public-container">
        {!workspace && <nav className="public-breadcrumb" aria-label="Breadcrumb"><PublicLink href="/">Home</PublicLink><span aria-hidden="true">/</span><span aria-current="page">{title}</span></nav>}
        <h1>{title}</h1><p>{intro}</p>
      </div>
    </section>
    <section className="public-container public-section" aria-label={title + " results"}>
      <form className="public-filter ds-card" role="search" aria-label={"Filter " + kind} onSubmit={search} key={location}>
        <label>{kind === "doctors" ? "Doctor or specialty" : kind === "hospitals" ? "Facility name or department" : "Search stories"}
          <input className="ds-control" type="search" name="search" defaultValue={filters.get("search") ?? ""}
            placeholder={kind === "doctors" ? "Enter a name or specialty" : kind === "hospitals" ? "Enter a facility or department" : "Enter a title or keyword"} />
        </label>
        {kind !== "stories" && <label>City or locality
          <span className="directory-location-control"><AddressAutocomplete name="city" value={filters.get("city") ?? ""} options={cities} />
            <Button type="button" icon variant="ghost" aria-label="Use my current location" title="Use my current location" onClick={requestCurrentLocation}><MapPin size={18} aria-hidden="true" /></Button></span>
        </label>}
        <details className="public-advanced-filters">
          <summary><Filter size={16} aria-hidden="true" />Filters{advancedFilterCount ? ` (${advancedFilterCount})` : ""}</summary>
          <div className="public-advanced-grid">
        {kind === "doctors" && <>
          <label>Specialty<select className="ds-control" name="specialization" defaultValue={currentSpecialty}>
            <option value="">All specialties</option>
            {currentSpecialty && !specialties.includes(currentSpecialty) && <option value={currentSpecialty}>{currentSpecialty}</option>}
            {specialties.map(specialty => <option key={specialty}>{specialty}</option>)}
          </select></label>
          <label>Maximum fee (₹)<input className="ds-control" name="max_fee" min="0" step="0.01" type="number"
            defaultValue={filters.get("max_fee") ?? ""} placeholder="Any fee" /></label>
          <label>Minimum experience (years)<input className="ds-control" name="experience_min" type="number" min="0" max="80"
            defaultValue={filters.get("experience_min") ?? ""} placeholder="Any experience" /></label>
          {origin && <label>Within<select className="ds-control" name="radius_km" defaultValue={filters.get("radius_km") ?? ""}>
            <option value="">Any distance</option>{[2, 5, 10, 25, 50].map(value => <option key={value} value={value}>{value} km</option>)}
          </select></label>}
          <label>Minimum rating<select className="ds-control" name="min_rating" defaultValue={filters.get("min_rating") ?? ""}>
            <option value="">Any rating</option>{[4, 3, 2, 1].map(value => <option key={value} value={value}>{value} stars and above</option>)}
          </select></label>
          <label>Availability<select className="ds-control" name="availability_within_days" defaultValue={filters.get("availability_within_days") ?? ""}>
            <option value="">Any schedule</option><option value="7">Verified free slot in 7 days</option><option value="14">Verified free slot in 14 days</option>
          </select></label>
        </>}
        {kind === "hospitals" && <label>Facility type<select className="ds-control" name="type" defaultValue={filters.get("type") ?? ""}>
          <option value="">All facilities</option><option value="HOSPITAL">Hospitals</option><option value="CLINIC">Clinics</option>
        </select></label>}
            {kind === "stories" && <>
              <label>Organization<input className="ds-control" name="organization" defaultValue={filters.get("organization") ?? ""} placeholder="Search by organization" /></label>
              <label>Story category<select className="ds-control" name="category" defaultValue={filters.get("category") ?? ""}>
                <option value="">All categories</option>{["MEDICAL_CAMP", "HEALTH_AWARENESS", "HOSPITAL_ANNOUNCEMENT", "DOCTOR_INTRODUCTION", "NEW_FACILITY", "HEALTHCARE_ACHIEVEMENT", "EDUCATIONAL_CONTENT", "PATIENT_SUCCESS_STORY"].map(category => <option key={category} value={category}>{category.replaceAll("_", " ").toLowerCase().replace(/\b\w/g, char => char.toUpperCase())}</option>)}
              </select></label>
            </>}
          </div>
          <div className="directory-filter-actions"><Button type="submit">Apply filters</Button>
            <Button type="button" variant="ghost" onClick={() => navigate(base + "/" + kind)}>Reset</Button></div>
        </details>
        <div className="public-filter-actions"><Button type="submit"><Search size={17} aria-hidden="true" />Search</Button>
        </div>
      </form>
      {kind !== "stories" && <div className="public-quick-filters" aria-label="Quick filters">
        {kind === "doctors" && <Button type="button" variant="outline" aria-pressed={filters.get("sort") === "top-rated"}
          onClick={() => navigate(directoryHref(kind, { ...Object.fromEntries(filters), sort: filters.get("sort") === "top-rated" ? "relevance" : "top-rated", page: "1" }, base))}><Star size={15} aria-hidden="true" />Top rated</Button>}
        <Button type="button" variant="outline" aria-pressed={!!origin}
          onClick={() => origin ? clearNearby() : requestCurrentLocation()}><MapPin size={15} aria-hidden="true" />{origin ? "Clear nearby" : "Nearby"}</Button>
        {activeFilters.length > 0 && <PublicLink href={base + "/" + kind} className="ds-button ghost">Clear filters</PublicLink>}
      </div>}
      {locationMessage && <p role="status" className="public-location-status">{locationMessage}</p>}
      {kind !== "stories" && results.length > 0 && <div className="public-view-toggle" role="group" aria-label="Directory display">
        <Button type="button" variant={presentation === "list" ? "secondary" : "outline"} aria-pressed={presentation === "list"}
          onClick={() => setPresentation("list")}>List</Button>
        <Button type="button" variant={presentation === "map" ? "secondary" : "outline"} aria-pressed={presentation === "map"}
          onClick={() => setPresentation("map")}>Map</Button>
      </div>}
      {affiliatedName && <p className="public-badge">Affiliated with {affiliatedName}</p>}
      {activeFilters.length > 0 && <div className="public-active-filters" aria-label="Active filters"><strong>Active filters</strong>
        {activeFilters.map(([key, value]) => <Button key={key} variant="ghost" aria-label={`Remove ${key} filter ${value}`}
          onClick={() => removeFilter(key)}>{({ search: "Search", city: "Location", specialization: "Specialty", max_fee: "Maximum fee",
            min_rating: "Minimum rating", type: "Facility type", organization: kind === "stories" ? "Organization" : "Hospital", category: "Category" } as Record<string, string>)[key] ?? key}: {value} <span aria-hidden="true">×</span></Button>)}
        <PublicLink href={base + "/" + kind} className="ds-button ghost">Clear all</PublicLink>
      </div>}
      {query.loading ? <PublicLoading label={"Loading " + kind + "…"} />
        : query.error ? <PublicStatus title={"Could not load " + kind} message={query.error} retry={query.retry} />
        : <>
          <div className="public-results-toolbar"><p className="public-result-count" role="status">{query.data?.count ?? ordered.length} {kind === "stories" ? "stories" : kind === "hospitals" ? "facilities" : "doctors"}</p>
            {kind === "stories" ? <label className="public-sort-control">Sort by<select className="ds-control" value={filters.get("sort") ?? "recent"} onChange={event => navigate(directoryHref(kind, { ...Object.fromEntries(filters), sort: event.currentTarget.value, page: "1" }, base))}>
              <option value="recent">Most recent</option><option value="popular">Most popular</option>
            </select></label> : <label className="public-sort-control">Sort by<select className="ds-control" value={filters.get("sort") ?? (origin ? "distance" : "relevance")} onChange={event => navigate(directoryHref(kind, { ...Object.fromEntries(filters), sort: event.currentTarget.value, page: "1" }, base))}>
              <option value="relevance">Recommended</option>{origin && <option value="distance">Nearest</option>}<option value="top-rated">Top rated</option><option value="lowest-fee">Lowest fee</option>
            </select></label>}
          </div>
          {!ordered.length ? <PublicStatus title={activeFilters.length ? "No results match your filters" : "Nothing listed yet"}
            message={activeFilters.length ? "Try a different search or clear your filters." : "Check back as new listings become available."} />
            : presentation === "map" && kind !== "stories" ? <section className="public-map-view" aria-label="Map of listed providers">
              <div className="public-map-provider-list">{mapItems.map(item => <Button key={item.id} variant={selectedMapItem?.id === item.id ? "secondary" : "outline"}
                aria-pressed={selectedMapItem?.id === item.id} onClick={() => setMapTargetId(item.id)}>{item.name}<small>{item.place}</small></Button>)}
                {!mapItems.length && <p>Map locations are not available for this page of listings.</p>}
              </div>
              {selectedMapItem && <div className="public-map-panel">
                <iframe title={`Map showing ${selectedMapItem.name}`} src={mapUrl} loading="lazy" referrerPolicy="no-referrer" />
                <p><a href={`https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=%3B${selectedMapItem.latitude}%2C${selectedMapItem.longitude}`} target="_blank" rel="noopener noreferrer">Open directions in OpenStreetMap</a>
                  <span>Map data © OpenStreetMap contributors</span></p>
              </div>}
            </section> : <div className="public-grid">
              {kind === "doctors" ? (ordered as Doctor[]).map(doctor => <DoctorCard key={doctor.id} doctor={{ ...doctor, next_available: doctor.next_available ?? nextAvailableByDoctor.get(doctor.id) }} book={() => onBookDoctor(doctor)} base={base} distance={distanceFor(doctor)}
                  favorite={favoriteIds?.has(`doctor:${doctor.id}`)} favoriteBusy={busyKey === `doctor:${doctor.id}`}
                  onFavoriteToggle={onFavoriteToggle ? () => onFavoriteToggle("doctor", doctor.id) : undefined} />)
                : kind === "hospitals" ? (ordered as Hospital[]).map(hospital => <HospitalCard key={hospital.id} hospital={hospital} base={base} distance={distanceFor(hospital)}
                  favorite={favoriteIds?.has(`hospital:${hospital.id}`)} favoriteBusy={busyKey === `hospital:${hospital.id}`}
                  onFavoriteToggle={onFavoriteToggle ? () => onFavoriteToggle("hospital", hospital.id) : undefined} />)
                : (ordered as Story[]).map(story => <StoryCard key={story.id} story={story} />)}
            </div>}
          {query.data && (query.data.has_previous || query.data.has_next) && <nav className="public-pagination" aria-label={`${title} result pages`}>
            <Button variant="outline" disabled={!query.data.has_previous} onClick={() => navigate(directoryHref(kind,
              { ...Object.fromEntries(filters), page: String(Math.max(1, Number(filters.get("page") ?? 1) - 1)) }, base))}>Previous</Button>
            <span>Page {query.data.page}</span>
            <Button variant="outline" disabled={!query.data.has_next} onClick={() => navigate(directoryHref(kind,
              { ...Object.fromEntries(filters), page: String(Number(filters.get("page") ?? 1) + 1) }, base))}>Next</Button>
          </nav>}
        </>}
    </section>
    <Button className="public-back-top" icon variant="secondary" aria-label="Back to top"
      onClick={() => window.scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" })}>
      <ArrowUp size={18} aria-hidden="true" />
    </Button>
  </>;
}
