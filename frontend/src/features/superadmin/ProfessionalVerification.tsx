import { useState } from "react";
import { Button, Dialog } from "../../components/ui";
import { useClinicalAction } from "../clinical/ClinicalUI";
import { downloadPrivateFile } from "../../lib/privateDownload";
import { useProtectedResource } from "../../lib/protectedResource";
import { adminDate, enumLabel, roleNames } from "./adminData";
import { Badge, DecisionForm, Empty, FactGrid, Filters, focusHeading, Header, Pagination, ResourceState, Table, Toast, type Decision } from "./AdminUI";

type ProfessionalRole = "DOCTOR" | "NURSE";
interface Evidence { id: number; content_type: string; size_bytes: number; created_at: string }
interface DecisionHistory { id: number; decision: string; reason: string; reviewer: string; created_at: string }
interface ProfessionalReview {
  id: number;
  user_id: number;
  name: string;
  role: ProfessionalRole;
  status: "PENDING" | "APPROVED" | "REJECTED" | "WITHDRAWN";
  version: number;
  snapshot: { qualification?: string; registration?: string; specialization?: string; experience_years?: number };
  reason: string;
  submitted_at: string | null;
  reviewed_at: string | null;
  reviewer: string | null;
  evidence_count: number;
  evidence: Evidence[];
  decision_history: DecisionHistory[];
}

export default function ProfessionalVerification() {
  const [filters, setFilters] = useState({ role: "DOCTOR" as ProfessionalRole, status: "PENDING", search: "", page: 1 });
  const [selected, setSelected] = useState<ProfessionalReview>();
  const [decision, setDecision] = useState<Decision>();
  const [message, setMessage] = useState("");
  const action = useClinicalAction();
  const path = "/superadmin/verifications/?kind=PROFESSIONAL&" + new URLSearchParams({
    role: filters.role, status: filters.status, search: filters.search, page: String(filters.page), limit: "25",
  });
  const query = useProtectedResource<{ professionals: ProfessionalReview[]; has_next: boolean; page: number }>(path);

  function refresh(message = "") {
    setMessage(message);
    setDecision(undefined);
    setSelected(undefined);
    query.reload();
    focusHeading();
  }

  function review(profile: ProfessionalReview, next: "APPROVED" | "REJECTED" | "WITHDRAWN") {
    const label = next === "APPROVED" ? "Approve professional credentials"
      : next === "REJECTED" ? "Reject professional credentials" : "Withdraw professional verification";
    setDecision({
      label,
      endpoint: `/superadmin/verifications/professionals/${profile.id}/decision/`,
      payload: { version: profile.version, decision: next },
      warning: `${label} for ${profile.name}? The decision and credential snapshot will be retained in the verification history.`,
      destructive: next !== "APPROVED",
      reason: next === "APPROVED" ? undefined : { field: "reason", required: true },
    });
  }

  return <div className="sa-stack">
    <Header title="Professional verification">Review submitted credentials, inspect private evidence after assignment, and retain every verification decision.</Header>
    <Filters onApply={values => setFilters({
      role: values.get("role") === "NURSE" ? "NURSE" : "DOCTOR",
      status: String(values.get("status")), search: String(values.get("search")), page: 1,
    })}>
      <label className="sa-field">Search professionals<input className="ds-control" name="search" type="search" maxLength={200} placeholder="Name, qualification or registration" /></label>
      <label className="sa-field">Profession<select className="ds-control" name="role" defaultValue="DOCTOR">
        <option value="DOCTOR">Doctors</option><option value="NURSE">Nurses</option>
      </select></label>
      <label className="sa-field">Review status<select className="ds-control" name="status" defaultValue="PENDING">
        <option value="">All statuses</option><option value="PENDING">Pending</option><option value="APPROVED">Approved</option>
        <option value="REJECTED">Rejected</option><option value="WITHDRAWN">Withdrawn</option>
      </select></label>
    </Filters>
    <ResourceState {...query} label="Loading professional verification queue…">{query.data && <>
      {query.data.professionals.length ? <Table label="Professional verification queue" items={query.data.professionals} columns={[
        { id: "name", header: "Professional", primary: true, cell: row => <>{row.name}<small>{roleNames[row.role]} · {row.snapshot.qualification || "Qualification unavailable"}</small></> },
        { id: "registration", header: "Registration", cell: row => row.snapshot.registration || "Unavailable" },
        { id: "evidence", header: "Evidence", cell: row => `${row.evidence_count} files` },
        { id: "status", header: "Status", cell: row => <Badge value={row.status} /> },
        { id: "action", header: "Details", cell: row => <Button variant="outline" onClick={() => setSelected(row)}>Review credentials</Button> },
      ]} /> : <Empty title="No matching reviews">Change the profession, status or search terms.</Empty>}
      <Pagination page={filters.page} hasNext={query.data.has_next} onPage={page => setFilters(current => ({ ...current, page }))} />
    </>}</ResourceState>
    {decision ? <DecisionForm decision={decision} onBack={() => setDecision(undefined)} onSuccess={refresh} onConflict={() => refresh()} /> : selected &&
      <Dialog title={selected.name} onDismiss={() => setSelected(undefined)}>
        <div className="sa-stack sa-dialog-body">
          <FactGrid values={[
            ["Profession", roleNames[selected.role]], ["Qualification", selected.snapshot.qualification || "Unavailable"],
            ["Specialization", selected.snapshot.specialization || "Unavailable"], ["Registration", selected.snapshot.registration || "Unavailable"],
            ["Experience", selected.snapshot.experience_years === undefined ? "Unavailable" : `${selected.snapshot.experience_years} years`],
            ["Status", <Badge value={selected.status} />], ["Submitted", selected.submitted_at ? adminDate(selected.submitted_at) : "Not recorded"],
            ["Last reviewer", selected.reviewer], ["Last reviewed", selected.reviewed_at ? adminDate(selected.reviewed_at) : null],
          ]} />
          {selected.reason && <p className="sa-notice">Latest decision reason: {selected.reason}</p>}
          <section className="sa-stack"><h3>Private evidence</h3>
            {selected.evidence.length ? <ul className="sa-panel-list">{selected.evidence.map(file => <li key={file.id} className="sa-account-row">
              <span>{file.content_type} · {(file.size_bytes / 1024).toFixed(0)} KiB · {adminDate(file.created_at)}</span>
              <Button variant="outline" disabled={action.busy} onClick={() => void action.run(
                signal => downloadPrivateFile(`/superadmin/verifications/evidence/${file.id}/`, signal),
                () => setMessage("Private evidence downloaded."),
              )}>Download securely</Button>
            </li>)}</ul> : <p>No evidence files have been submitted.</p>}
          </section>
          <section className="sa-stack"><h3>Verification history</h3>
            {selected.decision_history.length ? <ol className="sa-panel-list">{selected.decision_history.map(item => <li key={item.id}>
              <strong>{enumLabel(item.decision)}</strong> · {item.reviewer} · {adminDate(item.created_at)}<p>{item.reason || "No reason recorded."}</p>
            </li>)}</ol> : <p>No prior decisions.</p>}
          </section>
          {action.error && <p role="alert">{action.error}</p>}
          <div className="ds-dialog-actions"><Button variant="outline" onClick={() => setSelected(undefined)} autoFocus>Close</Button>
            <Button variant="destructive" disabled={action.busy} onClick={() => review(selected, "REJECTED")}>Reject</Button>
            <Button variant="outline" disabled={action.busy} onClick={() => review(selected, "WITHDRAWN")}>Withdraw</Button>
            <Button disabled={action.busy} onClick={() => review(selected, "APPROVED")}>Approve</Button>
          </div>
        </div>
      </Dialog>}
    <Toast message={message} onDismiss={() => setMessage("")} />
  </div>;
}
