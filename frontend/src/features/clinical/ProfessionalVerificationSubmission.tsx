import { useState, type FormEvent, type ChangeEvent } from "react";
import { ShieldCheck } from "lucide-react";
import { Button } from "../../components/ui";
import { downloadPrivateFile } from "../../lib/privateDownload";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { adminDate, enumLabel } from "../superadmin/adminData";
import { useClinicalAction, ClinicalEmpty, ClinicalHeader, ClinicalResult, Panel } from "./ClinicalUI";

interface Evidence { id: number; content_type: string; size_bytes: number; created_at: string }
interface History { id: number; decision: string; reason: string; reviewer: string; created_at: string }
interface Review { id: number; status: string; version: number; submitted_at: string | null; reviewed_at: string | null; reason: string; evidence: Evidence[]; decision_history: History[] }
interface ReviewResponse { review: Review | null }

export default function ProfessionalVerificationSubmission({ role }: { role: "DOCTOR" | "NURSE" }) {
  const query = useProtectedResource<ReviewResponse>("/professional/verification/");
  const action = useClinicalAction();
  const [notice, setNotice] = useState("");

  async function submitReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await action.run(signal => protectedRequest("/professional/verification/", { method: "POST", signal }), () => {
      setNotice("Your credential review was submitted.");
      query.reload();
    });
  }

  async function uploadEvidence(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    const review = query.data?.review;
    if (!file || !review) return;
    if (file.size < 1 || file.size > 5 * 1024 * 1024) {
      action.setError("Choose a PDF, JPEG or PNG smaller than 5 MiB.");
      event.currentTarget.value = "";
      return;
    }
    const body = new FormData();
    body.set("file", file);
    await action.run(signal => protectedRequest(`/superadmin/verifications/evidence/professional/${review.id}/`, {
      method: "POST", signal, body,
    }), () => {
      setNotice("The evidence file passed scanning and was stored privately.");
      query.reload();
    });
    event.currentTarget.value = "";
  }

  return <div className="clinical-stack">
    <ClinicalHeader title="Professional verification" description="Submit your current registration and qualification details for review." />
    <ClinicalResult {...query} label="Loading your verification status…">
      {query.data && <>
        <Panel title="Review status" icon={ShieldCheck}>
          {query.data.review ? <>
            <p>Status: <strong>{enumLabel(query.data.review.status)}</strong></p>
            {query.data.review.submitted_at && <p>Submitted {adminDate(query.data.review.submitted_at)}</p>}
            {query.data.review.reason && <p>Latest decision: {query.data.review.reason}</p>}
            {query.data.review.status !== "PENDING" && <form onSubmit={submitReview}>
              <Button type="submit" busy={action.busy}>Submit updated credentials</Button>
            </form>}
          </> : <>
            <ClinicalEmpty title="No review submitted">Your qualification and registration details will be sent for verification.</ClinicalEmpty>
            <form onSubmit={submitReview}><Button type="submit" busy={action.busy}>Submit for review</Button></form>
          </>}
        </Panel>
        {query.data.review && <Panel title="Private credential evidence" icon={ShieldCheck}>
          <p>PDF, JPEG or PNG files up to 5 MiB are scanned before private storage. Upload fails closed if malware scanning is unavailable.</p>
          <label className="clinical-field">Upload registration evidence<input className="ds-control" type="file" accept="application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png"
            disabled={action.busy || query.data.review.status === "WITHDRAWN"} onChange={event => void uploadEvidence(event)} /></label>
          {query.data.review.evidence.length ? <ul className="clinical-list">{query.data.review.evidence.map(file => <li className="clinical-titlebar" key={file.id}>
            <span>{file.content_type} · {(file.size_bytes / 1024).toFixed(0)} KiB</span>
            <Button variant="outline" disabled={action.busy} onClick={() => void action.run(
              signal => downloadPrivateFile(`/superadmin/verifications/evidence/${file.id}/`, signal),
              () => setNotice("Private evidence downloaded."),
            )}>Download file</Button>
          </li>)}</ul> : <ClinicalEmpty title="No evidence uploaded" />}
          {query.data.review.decision_history.length > 0 && <div><h3>Decision history</h3><ol className="clinical-list">
            {query.data.review.decision_history.map(item => <li key={item.id}><strong>{enumLabel(item.decision)}</strong> · {item.reviewer} · {adminDate(item.created_at)}
              {item.reason && <p>{item.reason}</p>}</li>)}
          </ol></div>}
        </Panel>}
      </>}
    </ClinicalResult>
    {notice && <p role="status">{notice}</p>}{action.error && <p role="alert">{action.error}</p>}
    <p className="clinical-muted">Your {role.toLowerCase()} profile must include a qualification and registration number before it can be submitted.</p>
  </div>;
}
