import { useState, type FormEvent } from "react";
import { Search } from "lucide-react";
import { navigate, useLocation } from "../../app/navigation";
import { Button } from "../../components/ui";
import { directoryHref, distanceKm, filterDoctors, filterHospitals, type DirectoryKind, type Doctor, type Hospital, type Results, type Story } from "./data";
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
  const [origin, setOrigin] = useState<{ latitude: number; longitude: number }>();
  const [locationMessage, setLocationMessage] = useState("");
  const location = useLocation();
  const url = new URL(location, window.location.origin);
  const filters = url.searchParams;
  const query = usePublicResource<Results<Doctor | Hospital | Story>>(
    kind + "/" + (filters.get("sort") === "top-rated" ? "?sort=top-rated" : ""), workspace);
  const { title, intro, item } = labels[kind];
  const results = query.data?.results ?? [];
  const doctors = kind === "doctors" ? results as Doctor[] : [];
  const hospitals = kind === "hospitals" ? results as Hospital[] : [];
  const cities = [...new Set(kind === "doctors"
    ? doctors.flatMap(doctor => doctor.organizations.map(org => org.city))
    : hospitals.map(hospital => hospital.city))].filter(Boolean).sort();
  const specialties = [...new Set(doctors.map(doctor => doctor.specialization).filter(Boolean))].sort();
  const storySearch = filters.get("search")?.trim().toLowerCase() ?? "";
  const found = kind === "doctors" ? filterDoctors(doctors, filters) : kind === "hospitals"
    ? filterHospitals(hospitals, filters) : (results as Story[]).filter(story =>
      [story.title, story.description, story.organization_name].join(" ").toLowerCase().includes(storySearch));
  function distanceFor(item: Doctor | Hospital | Story) {
    if (!origin || kind === "stories") return undefined;
    if (kind === "hospitals") {
      const hospital = item as Hospital;
      return distanceKm(origin, hospital.latitude, hospital.longitude);
    }
    return (item as Doctor).organizations.map(org => distanceKm(origin, org.latitude, org.longitude))
      .filter((value): value is number => value !== undefined).sort((a, b) => a - b)[0];
  }
  const ordered = origin ? [...found].sort((a, b) => (distanceFor(a) ?? Infinity) - (distanceFor(b) ?? Infinity)) : found;
  const currentSpecialty = filters.get("specialization") ?? "";
  const association = filters.get("organization");
  const affiliatedName = doctors.flatMap(doctor => doctor.organizations).find(org => String(org.id) === association)?.name;
  const activeFilters = [...filters.entries()].filter(([key]) => key !== "sort");

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = Object.fromEntries(Array.from(new FormData(event.currentTarget), ([key, value]) => [key, String(value)]));
    if (kind === "doctors" && association) fields.organization = association;
    navigate(directoryHref(kind, fields, base));
  }

  function removeFilter(key: string) {
    const next = new URLSearchParams(filters);
    next.delete(key);
    navigate(directoryHref(kind, Object.fromEntries(next), base));
  }

  function useCurrentLocation() {
    setLocationMessage("");
    if (!navigator.geolocation) { setLocationMessage("Location is unavailable in this browser. Search by city or locality instead."); return; }
    navigator.geolocation.getCurrentPosition(position => {
      setOrigin({ latitude: position.coords.latitude, longitude: position.coords.longitude });
      setLocationMessage("Sorted by straight-line distance. This is not driving distance or a Home Care eligibility check.");
    }, () => setLocationMessage("Location permission was unavailable. Search by city or locality instead."),
    { enableHighAccuracy: false, timeout: 8000, maximumAge: 300000 });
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
          <AddressAutocomplete name="city" value={filters.get("city") ?? ""} options={cities} />
        </label>}
        {kind === "doctors" && <>
          <label>Specialty<select className="ds-control" name="specialization" defaultValue={currentSpecialty}>
            <option value="">All specialties</option>
            {currentSpecialty && !specialties.includes(currentSpecialty) && <option value={currentSpecialty}>{currentSpecialty}</option>}
            {specialties.map(specialty => <option key={specialty}>{specialty}</option>)}
          </select></label>
          <label>Maximum fee (₹)<input className="ds-control" name="max_fee" min="0" step="0.01" type="number"
            defaultValue={filters.get("max_fee") ?? ""} placeholder="Any fee" /></label>
          <label>Minimum rating<select className="ds-control" name="min_rating" defaultValue={filters.get("min_rating") ?? ""}>
            <option value="">Any rating</option>{[4, 3, 2, 1].map(value => <option key={value} value={value}>{value} stars and above</option>)}
          </select></label>
          <label>Sort by<select className="ds-control" name="sort" defaultValue={filters.get("sort") ?? "relevance"}>
            <option value="relevance">Relevance</option><option value="top-rated">Top rated</option><option value="lowest-fee">Lowest fee</option>
          </select></label>
        </>}
        {kind === "hospitals" && <label>Facility type<select className="ds-control" name="type" defaultValue={filters.get("type") ?? ""}>
          <option value="">All facilities</option><option value="HOSPITAL">Hospitals</option><option value="CLINIC">Clinics</option>
        </select></label>}
        <div className="public-filter-actions"><Button type="submit"><Search size={17} aria-hidden="true" />Search</Button>
          {kind !== "stories" && <Button type="button" variant="outline" onClick={useCurrentLocation}>Use my location</Button>}
          {filters.size > 0 && <PublicLink href={base + "/" + kind} className="ds-button ghost">Clear filters</PublicLink>}
        </div>
      </form>
      {locationMessage && <p role="status" className="public-location-status">{locationMessage}</p>}
      {affiliatedName && <p className="public-badge">Affiliated with {affiliatedName}</p>}
      {activeFilters.length > 0 && <div className="public-active-filters" aria-label="Active filters"><strong>Active filters</strong>
        {activeFilters.map(([key, value]) => <Button key={key} variant="ghost" aria-label={`Remove ${key} filter ${value}`}
          onClick={() => removeFilter(key)}>{({ search: "Search", city: "Location", specialization: "Specialty", max_fee: "Maximum fee",
            min_rating: "Minimum rating", type: "Facility type", organization: "Hospital" } as Record<string, string>)[key] ?? key}: {value} <span aria-hidden="true">×</span></Button>)}
        <PublicLink href={base + "/" + kind} className="ds-button ghost">Clear all</PublicLink>
      </div>}
      {query.loading ? <PublicLoading label={"Loading " + kind + "…"} />
        : query.error ? <PublicStatus title={"Could not load " + kind} message={query.error} retry={query.retry} />
        : <>
          <p className="public-result-count" role="status">{ordered.length} {ordered.length === 1 ? item : kind === "stories" ? "stories" : kind === "hospitals" ? "facilities" : "doctors"}</p>
          {!ordered.length ? <PublicStatus title={filters.size ? "No results match your filters" : "Nothing listed yet"}
            message={filters.size ? "Try a different search or clear your filters." : "Check back as new listings become available."} />
            : <div className="public-grid">
              {kind === "doctors" ? (ordered as Doctor[]).map(doctor => <DoctorCard key={doctor.id} doctor={doctor} book={() => onBookDoctor(doctor)} base={base} distance={distanceFor(doctor)}
                  favorite={favoriteIds?.has(`doctor:${doctor.id}`)} favoriteBusy={busyKey === `doctor:${doctor.id}`}
                  onFavoriteToggle={onFavoriteToggle ? () => onFavoriteToggle("doctor", doctor.id) : undefined} />)
                : kind === "hospitals" ? (ordered as Hospital[]).map(hospital => <HospitalCard key={hospital.id} hospital={hospital} base={base} distance={distanceFor(hospital)}
                  favorite={favoriteIds?.has(`hospital:${hospital.id}`)} favoriteBusy={busyKey === `hospital:${hospital.id}`}
                  onFavoriteToggle={onFavoriteToggle ? () => onFavoriteToggle("hospital", hospital.id) : undefined} />)
                : (ordered as Story[]).map(story => <StoryCard key={story.id} story={story} />)}
            </div>}
        </>}
    </section>
  </>;
}
