import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ArrowRight, BadgeCheck, Bookmark, Building2, CalendarDays, FileText, Heart, MapPin, MessageCircle, Star, Stethoscope, UserRound } from "lucide-react";
import { Button } from "../../components/ui";
import { locationLabel, safeImageUrl, type Doctor, type Hospital, type Story } from "./data";
import { PublicLink } from "./PublicLayout";
import { patientRequest } from "../patient/patientRequest";
import { API_URL } from "../../lib/api";
import { sessionSnapshot } from "../../lib/session";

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
  const [liked, setLiked] = useState(Boolean(story.liked));
  const [bookmarked, setBookmarked] = useState(Boolean(story.bookmarked));
  const [likes, setLikes] = useState(story.likes ?? 0);
  const [comments, setComments] = useState<{ id: number; author: string; body: string; replies: { id: number; author: string; body: string }[] }[]>([]);
  const [commentBody, setCommentBody] = useState("");
  const [showComments, setShowComments] = useState(false);
  const [replyTo, setReplyTo] = useState<number>();
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!sessionSnapshot()) return;
    let current = true;
    void Promise.all([
      patientRequest<{ liked: boolean; count: number }>(`/community/stories/${story.id}/reaction/`),
      patientRequest<{ story_ids: number[] }>(`/community/stories/${story.id}/bookmark/`),
    ]).then(([reaction, bookmarks]) => {
      if (current) { setLiked(reaction.liked); setLikes(reaction.count); setBookmarked(bookmarks.story_ids.includes(story.id)); }
    }).catch(() => { /* Public reading stays available if the signed-in session expired. */ });
    return () => { current = false; };
  }, [story.id]);
  async function react() {
    if (busy) return;
    setBusy(true); setNotice("");
    try {
      const response = await patientRequest<{ liked: boolean; count: number }>(`/community/stories/${story.id}/reaction/`, { method: liked ? "DELETE" : "POST" });
      setLiked(response.liked); setLikes(response.count);
    } catch (error) { setNotice(error instanceof Error ? error.message : "Sign in to react to this story."); }
    finally { setBusy(false); }
  }
  async function save() {
    if (busy) return;
    setBusy(true); setNotice("");
    try {
      const response = await patientRequest<{ bookmarked: boolean }>(`/community/stories/${story.id}/bookmark/`, { method: bookmarked ? "DELETE" : "POST" });
      setBookmarked(response.bookmarked);
    } catch (error) { setNotice(error instanceof Error ? error.message : "Sign in to save this story."); }
    finally { setBusy(false); }
  }
  async function loadComments() {
    const opening = !showComments;
    setShowComments(opening);
    if (!opening) return;
    try {
      const response = await fetch(`${API_URL}/community/stories/${story.id}/comments/`, { credentials: "omit", cache: "no-store" });
      if (!response.ok) throw new Error("Comments could not be loaded.");
      const data = await response.json() as { comments: typeof comments };
      setComments(data.comments);
    }
    catch (error) { setNotice(error instanceof Error ? error.message : "Comments could not be loaded."); }
  }
  async function addComment(event: FormEvent) {
    event.preventDefault();
    try {
      await patientRequest(`/community/stories/${story.id}/comments/`, { method: "POST", body: JSON.stringify({ body: commentBody, ...(replyTo ? { parent_id: replyTo } : {}) }) });
      setCommentBody("");
      setReplyTo(undefined);
      const response = await fetch(`${API_URL}/community/stories/${story.id}/comments/`, { credentials: "omit", cache: "no-store" });
      if (!response.ok) throw new Error("Comment was saved, but the refreshed comments could not be loaded.");
      const data = await response.json() as { comments: typeof comments };
      setComments(data.comments); setNotice("Comment added.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Comment could not be added."); }
  }
  async function report() {
    try {
      await patientRequest("/community/reports/", { method: "POST", body: JSON.stringify({ story_id: story.id, reason: "OTHER", details: "Reported from the public community feed." }) });
      setNotice("Thanks. The community team will review this report.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Sign in to report this story."); }
  }
  return <article className="public-card ds-card story-card">
    <PublicImage className="story-image" url={story.cover_image_url} fallback={<FileText size={35} />} />
    <div className="story-card-content">
      <p className="public-card-category">{story.organization_name || (story.author ? <>{story.author.profile_id
        ? <PublicLink href={`/${story.author.role === "NURSE" ? "nurses" : "doctors"}/${story.author.profile_id}`}>{story.author.name}</PublicLink>
        : story.author.name} · {story.author.role.toLowerCase()}</> : "Mediqo community")}</p>
      <h3><PublicLink href={"/stories/" + story.id}>{story.title}</PublicLink></h3>
      <p className="story-preview">{story.description}</p>
      <PublicationDate value={story.published_at} />
      <PublicLink href={"/stories/" + story.id} className="public-text-link" aria-label={"Read " + story.title}>
        Read story <ArrowRight size={16} aria-hidden="true" />
      </PublicLink>
      <div className="public-card-actions community-actions">
        <Button variant={liked ? "secondary" : "outline"} aria-pressed={liked} disabled={busy} onClick={() => void react()}><Heart size={16} fill={liked ? "currentColor" : "none"} />{likes} {likes === 1 ? "like" : "likes"}</Button>
        <Button variant="outline" onClick={() => void loadComments()}><MessageCircle size={16} />{comments.length || story.comments || 0} comments</Button>
        <Button variant={bookmarked ? "secondary" : "outline"} aria-pressed={bookmarked} disabled={busy} onClick={() => void save()}><Bookmark size={16} fill={bookmarked ? "currentColor" : "none"} />{bookmarked ? "Saved" : "Save"}</Button>
        <Button variant="ghost" onClick={() => void report()}>Report</Button>
      </div>
      {notice && <p className="public-location-status" role="status">{notice}</p>}
      {showComments && <section className="community-comments" aria-label={`Comments on ${story.title}`}>
        {comments.map(comment => <article key={comment.id}><strong>{comment.author}</strong><p>{comment.body}</p>
          <Button variant="ghost" onClick={() => setReplyTo(comment.id)}>Reply</Button>
          {comment.replies.map(reply => <p className="community-reply" key={reply.id}><strong>{reply.author}</strong> {reply.body}</p>)}</article>)}
        {!comments.length && <p>No comments yet.</p>}
        <form onSubmit={event => void addComment(event)}><label className="sr-only" htmlFor={`comment-${story.id}`}>{replyTo ? "Add a reply" : "Add a comment"}</label><input id={`comment-${story.id}`} className="ds-control" value={commentBody} maxLength={2000} onChange={event => setCommentBody(event.currentTarget.value)} placeholder={replyTo ? "Write a reply" : "Add a thoughtful comment"} required />{replyTo && <Button type="button" variant="ghost" onClick={() => setReplyTo(undefined)}>Cancel reply</Button>}<Button type="submit">{replyTo ? "Reply" : "Comment"}</Button></form>
      </section>}
    </div>
  </article>;
}
