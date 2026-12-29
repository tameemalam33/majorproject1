import { useState, type ReactNode } from "react";
import { ArrowRight, BadgeCheck, Building2, CalendarDays, FileText, Heart, MapPin, Star, Stethoscope, UserRound } from "lucide-react";
import { Button } from "../../components/ui";
import { locationLabel, safeImageUrl, type Doctor, type Hospital, type Story } from "./data";
import { PublicLink } from "./PublicLayout";

export function PublicImage({ url, fallback, className }: { url?: string; fallback: ReactNode; className: string }) {
  const source = safeImageUrl(url);
  const [failed, setFailed] = useState<string>();
  return <div className={className} aria-hidden="true">
    {source && source !== failed
      ? <img src={source} alt="" loading="lazy" decoding="async" referrerPolicy="no-referrer"
          onError={() => setFailed(source)} />
      : fallback}
  </div>;
}

type DoctorDisplay = Omit<Doctor, "organizations"> & { organizations?: Doctor["organizations"] };

export function DoctorCard({ doctor, book, base = "", favorite = false, favoriteBusy = false, distance, onFavoriteToggle }: {
  doctor: DoctorDisplay; book: (id: number) => void; base?: string; favorite?: boolean; favoriteBusy?: boolean; distance?: number; onFavoriteToggle?: () => void;
}) {
  const places = [...new Set(doctor.organizations?.map(org => org.city).filter(Boolean) ?? [])];
  return <article className="public-card ds-card doctor-card">
    <div className="public-card-identity">
      <PublicImage className="provider-avatar" url={doctor.profile_picture_url} fallback={<UserRound size={26} />} />
      <div><p className="public-card-category">{doctor.specialization}</p><h2>{doctor.name}{doctor.is_license_verified && <span className="verified-mark" title="Medical license verified by Mediqo"><BadgeCheck size={17} aria-label="Medical license verified" /></span>}</h2></div>
    </div>
    {doctor.qualification && <p>{doctor.qualification}</p>}
    <p className="public-card-rating" aria-label={doctor.rating_count ? `${doctor.rating_average} out of 5 from ${doctor.rating_count} reviews` : "Not yet rated"}>
      <Star size={15} aria-hidden="true" />{doctor.rating_count
        ? <>{doctor.rating_average} / 5 <span>({doctor.rating_count} {doctor.rating_count === 1 ? "review" : "reviews"})</span></>
        : <span>Not yet rated</span>}
    </p>
    <div className="public-card-facts">
      <span><Stethoscope size={16} aria-hidden="true" />{doctor.experience_years} {doctor.experience_years === 1 ? "year" : "years"} of experience</span>
      <span className="provider-fee">₹{Number(doctor.consultation_fee).toLocaleString("en-IN")} consultation</span>
      {!!places.length && <span><MapPin size={16} aria-hidden="true" />{places.join(", ")}</span>}
      {distance !== undefined && <span>{distance < 1 ? `${Math.round(distance * 1000)} m` : `${distance.toFixed(1)} km`} straight-line</span>}
    </div>
    {doctor.next_available && <p className="public-next-slot" role="status">
      Next available: {new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: doctor.next_available.timezone })
        .format(new Date(doctor.next_available.scheduled_start))} · {doctor.next_available.organization_name}
    </p>}
    {!!doctor.organizations?.length && <p className="public-card-facilities">{doctor.organizations.map(org => org.name).join(" · ")}</p>}
    <div className="public-card-actions">
      <PublicLink href={base + "/doctors/" + doctor.id} className="ds-button outline" aria-label={"View profile for " + doctor.name}>View profile</PublicLink>
      <Button variant="secondary" aria-label={"Check available times with " + doctor.name}
        onClick={() => book(doctor.id)}>Check available times <ArrowRight size={15} aria-hidden="true" /></Button>
      {onFavoriteToggle && <Button icon variant={favorite ? "secondary" : "outline"} disabled={favoriteBusy} aria-pressed={favorite}
        aria-label={(favorite ? "Remove " : "Save ") + doctor.name + " " + (favorite ? "from" : "to") + " favorites"}
        onClick={onFavoriteToggle}><Heart size={17} fill={favorite ? "currentColor" : "none"} aria-hidden="true" /></Button>}
    </div>
  </article>;
}

export function HospitalCard({ hospital, base = "", favorite = false, favoriteBusy = false, distance, onFavoriteToggle }: {
  hospital: Hospital; base?: string; favorite?: boolean; favoriteBusy?: boolean; distance?: number; onFavoriteToggle?: () => void;
}) {
  const place = locationLabel(hospital.city, hospital.state);
  return <article className="public-card ds-card">
    <div className="public-card-identity"><span className="public-icon"><Building2 size={24} aria-hidden="true" /></span>
      <div><p className="public-card-category">{hospital.type === "CLINIC" ? "Clinic" : "Hospital"}</p><h2>{hospital.name}{hospital.verification_status === "APPROVED" && <span className="verified-mark" title="Organization verified by Mediqo"><BadgeCheck size={17} aria-label="Organization verified" /></span>}</h2></div>
    </div>
    {place && <p className="public-card-facts"><span><MapPin size={16} aria-hidden="true" />{place}</span></p>}
    {distance !== undefined && <p className="public-card-facts">{distance < 1 ? `${Math.round(distance * 1000)} m` : `${distance.toFixed(1)} km`} straight-line</p>}
    {!!hospital.departments.length && <div className="public-tags">{hospital.departments.slice(0, 3).map(dept => <span key={dept}>{dept}</span>)}</div>}
    <div className="public-card-actions">
      <PublicLink href={base + "/hospitals/" + hospital.id} className="ds-button outline"
        aria-label={"View hospital profile for " + hospital.name}>View hospital <ArrowRight size={15} aria-hidden="true" /></PublicLink>
      {onFavoriteToggle && <Button icon variant={favorite ? "secondary" : "outline"} disabled={favoriteBusy} aria-pressed={favorite}
        aria-label={(favorite ? "Remove " : "Save ") + hospital.name + " " + (favorite ? "from" : "to") + " favorites"}
        onClick={onFavoriteToggle}><Heart size={17} fill={favorite ? "currentColor" : "none"} aria-hidden="true" /></Button>}
    </div>
  </article>;
}

export function PublicationDate({ value }: { value: string | null }) {
  if (!value || !Number.isFinite(Date.parse(value))) return null;
  return <span className="story-date"><CalendarDays size={15} aria-hidden="true" />
    <time dateTime={value}>{new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" }).format(new Date(value))}</time>
  </span>;
}

export function StoryCard({ story }: { story: Story }) {
  return <article className="public-card ds-card story-card">
    <PublicImage className="story-image" url={story.cover_image_url} fallback={<FileText size={35} />} />
    <div className="story-card-content">
      <p className="public-card-category">{story.organization_name}</p>
      <h3><PublicLink href={"/stories/" + story.id}>{story.title}</PublicLink></h3>
      <p className="story-preview">{story.description}</p>
      <PublicationDate value={story.published_at} />
      <PublicLink href={"/stories/" + story.id} className="public-text-link" aria-label={"Read " + story.title}>
        Read story <ArrowRight size={16} aria-hidden="true" />
      </PublicLink>
    </div>
  </article>;
}
