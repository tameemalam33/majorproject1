import { useEffect, useState, type FormEvent } from "react";
import { ClipboardList, MessageSquare } from "lucide-react";
import { useLocation } from "../../app/navigation";
import { Button, Dialog, WorkspaceToast } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { Badge, ClinicalEmpty, ClinicalHeader, ClinicalResult, FactGrid, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import { displayDate } from "./patientData";

export type Visit = { id: number; organization_name: string; doctor_name: string; appointment_date: string; home_care_managed?: boolean };
export type Rating = Visit & { service_rating: number; waiting_rating: number; professionalism_rating: number; comments: string };
export type Complaint = {
  id: number; organization_name: string; subject: string; description: string; status: string; created_at: string;
  updates: { id: number; status: string; message: string; created_at: string }[];
};
const ratings = [["service_rating", "Overall service"], ["waiting_rating", "Waiting time"], ["professionalism_rating", "Professionalism"]] as const;
const feedbackPath = "/patient/feedback/";
const complaintsPath = "/patient/complaints/";

export function RatingList({ rows }: { rows: Rating[] }) {
  return rows.length ? <ul className="clinical-list clinical-history">{rows.map(row => <li key={row.id}>
    <strong>{row.organization_name} · {displayDate(row.appointment_date)}{row.home_care_managed ? " · Home Care" : ""}</strong>
    <p>{row.doctor_name}</p>
    <FactGrid values={ratings.map(([key, label]) => [key === "waiting_rating" && row.home_care_managed ? "Punctuality" : label, `${row[key]} / 5`])} />
    {row.comments && <p className="clinical-observations">{row.comments}</p>}
  </li>)}</ul> : <ClinicalEmpty title="No submitted feedback" />;
}

export function ComplaintDetails({ row }: { row: Complaint }) {
  return <div className="clinical-stack">
    <div className="clinical-titlebar"><h3>{row.subject}</h3><Badge status={row.status} /></div>
    <p>{row.organization_name} · {displayDate(row.created_at, true)}</p>
    <p className="clinical-observations">{row.description}</p>
    {row.updates.length > 0 && <details><summary>Organization responses ({row.updates.length})</summary>
      <ul className="clinical-list clinical-history">{row.updates.map(update => <li key={update.id}>
        <strong>{displayDate(update.created_at, true)}</strong> <Badge status={update.status} />
        <p className="clinical-observations">{update.message}</p>
      </li>)}</ul>
    </details>}
  </div>;
}

export default function PatientFeedback() {
  const location = useLocation();
  const complaintValue = new URL(location, window.location.origin).searchParams.get("complaint");
  const complaintId = complaintValue && /^[1-9]\d*$/.test(complaintValue) ? Number(complaintValue) : undefined;
  const feedback = useProtectedResource<{ feedback: Rating[]; eligible_appointments: Visit[] }>(feedbackPath);
  const complaints = useProtectedResource<{ complaints: Complaint[]; appointments: Visit[] }>(complaintsPath);
  const [mode, setMode] = useState<"rating" | "complaint">();
  const [selectedVisit, setSelectedVisit] = useState<number>();
  const [message, setMessage] = useState("");
  const action = useClinicalAction();

  useEffect(() => {
    if (complaintId && complaints.data?.complaints.some(row => row.id === complaintId)) {
      document.getElementById(`patient-complaint-${complaintId}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [complaintId, complaints.data]);

  function close() { setMode(undefined); setSelectedVisit(undefined); action.setError(""); }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = { ...Object.fromEntries(form), appointment_id: Number(form.get("appointment_id")) };
    void action.run(signal => protectedRequest<{ feedback?: Rating; complaint?: Complaint }>(mode === "rating" ? feedbackPath : complaintsPath, {
      signal, method: "POST", body: JSON.stringify(body),
    }), result => {
      if (!(result.feedback?.id || result.complaint?.id)) { action.setError("The submission could not be confirmed."); return; }
      if (mode === "rating") feedback.reload(); else complaints.reload();
      setMessage(mode === "rating" ? "Feedback submitted." : "Private complaint submitted.");
      close();
    });
  }

  const visits = mode === "rating" ? feedback.data?.eligible_appointments : complaints.data?.appointments;
  const homeVisit = visits?.some(row => row.id === selectedVisit && row.home_care_managed);
  return <div className="clinical clinical-stack">
    <ClinicalHeader title="Feedback and complaints" description="Share feedback about a visit or track a private complaint with the organization." />
    <WorkspaceToast message={message} onDismiss={() => setMessage("")} />
    <Panel title="Visit feedback" icon={ClipboardList} action={<Button disabled={!feedback.data?.eligible_appointments.length}
      onClick={() => setMode("rating")}>Rate a completed visit</Button>}>
      <ClinicalResult {...feedback} label="Loading feedback…">
        <RatingList rows={feedback.data?.feedback ?? []} />
      </ClinicalResult>
    </Panel>
    <PublicReviewPanel />
    <Panel title="Private complaints" icon={MessageSquare} action={<Button variant="outline" disabled={!complaints.data?.appointments.length}
      onClick={() => setMode("complaint")}>Submit a complaint</Button>}>
      <ClinicalResult {...complaints} label="Loading complaints…">
        {complaints.data?.complaints.length ? <ul className="clinical-list clinical-history">{complaints.data.complaints.map(row => <li id={`patient-complaint-${row.id}`} key={row.id}>
          <ComplaintDetails row={row} />
        </li>)}</ul> : <ClinicalEmpty title="No complaints submitted" />}
      </ClinicalResult>
    </Panel>
    {mode && <Dialog title={mode === "rating" ? "Rate your visit" : "Submit a private complaint"} busy={action.busy} onDismiss={close}>
      <form className="ds-dialog-form" onSubmit={submit}>
        <label>Appointment<select className="ds-control" name="appointment_id" required value={selectedVisit ?? ""}
          onChange={event => setSelectedVisit(Number(event.target.value) || undefined)}>
          <option value="">Choose a visit</option>{visits?.map(row => <option key={row.id} value={row.id}>
            {displayDate(row.appointment_date)} · {row.doctor_name} · {row.organization_name}{row.home_care_managed ? " · Home Care" : ""}
          </option>)}
        </select></label>
        {mode === "rating" ? <>
          <fieldset className="clinical-field-grid" disabled={action.busy}>{ratings.map(([key, label]) => <label key={key}>
            {key === "waiting_rating" && homeVisit ? "Punctuality" : label}
            <select className="ds-control" name={key} required defaultValue="">
              <option value="">Choose a rating</option>
              {[1, 2, 3, 4, 5].map(value => <option key={value} value={value}>{value} out of 5</option>)}
            </select>
          </label>)}</fieldset>
          <label>Comments (optional)<textarea className="ds-control" name="comments" maxLength={2000} rows={4} /></label>
        </> : <>
          <label>Subject<input className="ds-control" name="subject" maxLength={120} required /></label>
          <label>What happened?<textarea className="ds-control" name="description" maxLength={4000} rows={4} required /></label>
        </>}
        <Feedback error={action.error} />
        <div className="ds-dialog-actions"><Button variant="outline" onClick={close} disabled={action.busy}>Cancel</Button>
          <Button type="submit" busy={action.busy}>{mode === "rating" ? "Submit feedback" : "Submit complaint"}</Button></div>
      </form>
    </Dialog>}
  </div>;
}

type PublicInteraction = { appointment_id: number; date: string; targets: { type: "doctor" | "nurse" | "organization"; id: number; name: string }[] };
type SubmittedPublicReview = { id: number; appointment_id: number; target: "doctor" | "nurse" | "organization"; target_id: number; rating: number; status: string; moderation_reason: string };

function PublicReviewPanel() {
  const query = useProtectedResource<{ eligible_interactions: PublicInteraction[]; submitted_reviews: SubmittedPublicReview[] }>("/patient/public-reviews/");
  const [selected, setSelected] = useState("");
  const [message, setMessage] = useState("");
  const action = useClinicalAction();
  const options = (query.data?.eligible_interactions ?? []).flatMap(item => item.targets.map(target => ({ ...target, appointment_id: item.appointment_id, date: item.date })));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const target = options.find(option => `${option.appointment_id}:${option.type}:${option.id}` === selected);
    const form = new FormData(event.currentTarget);
    if (!target) { action.setError("Choose a completed visit and provider."); return; }
    void action.run(signal => protectedRequest<{ id: number; status: string }>("/public/reviews/", { signal, method: "POST", body: JSON.stringify({
      appointment_id: target.appointment_id, target: target.type, target_id: target.id,
      rating: Number(form.get("rating")), body: String(form.get("body") ?? "").trim(),
      public_consent_confirmed: form.get("public_consent_confirmed") === "on",
    }) }), result => {
      if (!result.id || result.status !== "PENDING_REVIEW") { action.setError("The review submission could not be confirmed."); return; }
      query.reload(); setSelected(""); setMessage("Review submitted for a fair platform moderation check.");
    });
  }
  return <Panel title="Public verified reviews" icon={MessageSquare}>
    <p>Share a rating about a completed visit. Reviews are checked for eligibility and moderated before they appear publicly.</p>
    <WorkspaceToast message={message} onDismiss={() => setMessage("")} />
    <ClinicalResult {...query} label="Loading eligible completed visits…">
      <div className="clinical-stack">
      {query.data?.submitted_reviews.length ? <section className="clinical-stack" aria-label="Submitted public reviews">
        <h3>Your submitted reviews</h3>
        <ul className="clinical-list">{query.data.submitted_reviews.map(review => <li key={review.id}>
          <div className="clinical-titlebar"><strong>{review.rating} / 5 · {review.target}</strong><Badge status={review.status} /></div>
          {review.moderation_reason && <p className="clinical-observations">Moderator feedback: {review.moderation_reason}</p>}
          {review.status === "REJECTED" && <p>You can edit and resubmit this review below.</p>}
        </li>)}</ul>
      </section> : null}
      {options.length ? <form className="clinical-stack clinical-form" onSubmit={submit}>
        <label>Completed visit and provider<select className="ds-control" required value={selected} onChange={event => setSelected(event.currentTarget.value)}>
          <option value="">Choose a completed visit</option>{options.map(option => <option key={`${option.appointment_id}:${option.type}:${option.id}`} value={`${option.appointment_id}:${option.type}:${option.id}`}>
            {displayDate(option.date)} · {option.name} ({option.type === "organization" ? "facility" : option.type})
          </option>)}</select></label>
        <label>Rating<select className="ds-control" name="rating" required defaultValue=""><option value="">Choose 1–5</option>{[5, 4, 3, 2, 1].map(value => <option key={value} value={value}>{value} out of 5</option>)}</select></label>
        <label>Written review (optional)<textarea className="ds-control" name="body" maxLength={2000} rows={4} placeholder="Describe your experience without including private medical details." /></label>
        <label className="clinical-consent"><input type="checkbox" name="public_consent_confirmed" required /> I agree that this review may be published publicly without showing my identity, after moderation.</label>
        <Feedback error={action.error} />
        <div><Button type="submit" busy={action.busy}>{query.data?.submitted_reviews.some(review => review.status === "REJECTED" && options.some(option => option.appointment_id === review.appointment_id && option.type === review.target && option.id === review.target_id)) ? "Submit or resubmit for moderation" : "Submit for moderation"}</Button></div>
      </form> : !query.data?.submitted_reviews.length ? <ClinicalEmpty title="No completed visit is available to review">A provider can be reviewed after a completed interaction.</ClinicalEmpty> : null}
      </div>
    </ClinicalResult>
  </Panel>;
}
