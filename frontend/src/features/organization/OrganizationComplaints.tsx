import { useState, type FormEvent } from "react";
import { ClipboardList, MessageSquare } from "lucide-react";
import type { OrganizationSummary } from "../../app/useAccount";
import { Button, Dialog, WorkspaceToast } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { ClinicalEmpty, ClinicalHeader, ClinicalResult, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import { ComplaintDetails, RatingList, type Complaint, type Rating } from "../patient/PatientFeedback";

export default function OrganizationComplaints({ organization }: { organization: OrganizationSummary }) {
  const root = `/organization/${organization.id}`;
  const complaints = useProtectedResource<{ complaints: Complaint[] }>(root + "/complaints/");
  const feedback = useProtectedResource<{ feedback: Rating[]; summary?: { review_count: number; average_rating: number | null } }>(root + "/feedback/");
  const [editing, setEditing] = useState<Complaint>();
  const [message, setMessage] = useState("");
  const action = useClinicalAction();

  function close() { action.setError(""); setEditing(undefined); }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing) return;
    const body = Object.fromEntries(new FormData(event.currentTarget));
    void action.run(signal => protectedRequest<{ complaint: Complaint }>(root + "/complaints/" + editing.id + "/", {
      signal, method: "PATCH", body: JSON.stringify(body),
    }), result => {
      if (result.complaint?.id !== editing.id) { action.setError("The complaint response could not be confirmed."); return; }
      close(); complaints.reload(); setMessage("Complaint response saved.");
    });
  }

  return <div className="clinical-stack">
    <ClinicalHeader title="Feedback and complaints" description={organization.name} />
    <WorkspaceToast message={message} onDismiss={() => setMessage("")} />
    <Panel title="Private complaints" icon={MessageSquare}>
      <ClinicalResult {...complaints} label="Loading organization complaints…">
        {complaints.data?.complaints.length ? <ul className="clinical-list clinical-history">{complaints.data.complaints.map(row => <li key={row.id}>
          <ComplaintDetails row={row} />
          {row.status !== "RESOLVED" && <Button variant="outline" onClick={() => setEditing(row)}>Respond to complaint</Button>}
        </li>)}</ul> : <ClinicalEmpty title="No complaints submitted" />}
      </ClinicalResult>
    </Panel>
    <Panel title="Visit ratings" icon={ClipboardList}>
      <ClinicalResult {...feedback} label="Loading visit feedback…">
        <p className="clinical-muted">{feedback.data?.summary?.review_count
          ? `${feedback.data.summary.average_rating} / 5 from ${feedback.data.summary.review_count} reviews`
          : "No eligible reviews yet."}</p>
        <RatingList rows={feedback.data?.feedback ?? []} />
      </ClinicalResult>
    </Panel>
    {editing && <Dialog title="Respond to complaint" busy={action.busy} onDismiss={close}>
      <form className="ds-dialog-form" onSubmit={submit}>
        <p>{editing.subject}</p>
        <label>Status<select className="ds-control" name="status" required defaultValue="">
          <option value="">Choose a status</option>
          {editing.status !== "ESCALATED" && <option value="IN_REVIEW">In review</option>}
          <option value="RESOLVED">Resolved</option><option value="ESCALATED">Escalated</option>
        </select></label>
        <label>Response to the patient<textarea className="ds-control" name="message" maxLength={4000} rows={4} required /></label>
        <Feedback error={action.error} />
        <div className="ds-dialog-actions"><Button variant="outline" disabled={action.busy} onClick={close}>Cancel</Button>
          <Button type="submit" busy={action.busy}>Save response</Button></div>
      </form>
    </Dialog>}
  </div>;
}
