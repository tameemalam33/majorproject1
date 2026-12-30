import { useEffect, useState, type FormEvent } from "react";
import { ShieldAlert } from "lucide-react";
import { useLocation } from "../../app/navigation";
import { useClinicalAction } from "../clinical/ClinicalUI";
import { Button } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { enumLabel, adminDate } from "./adminData";
import { idFromQuery } from "../clinical/clinicalData";
import { FactGrid, Header, Panel, ResourceState } from "./AdminUI";

interface CaseRow {
  id: number;
  subject: string;
  category: string;
  status: string;
  priority: string;
  version: number;
  reviewer_id: number | null;
  organization_name: string;
  updated_at: string;
}
interface CaseEvent { id: number; kind: string; message: string; created_at: string; actor_id: number | null }
interface CaseDetail extends CaseRow {
  description: string;
  events: CaseEvent[];
  complaint?: { subject: string; description: string; status: string };
}
interface Reviewer { id: number; name: string }
interface Page { cases: CaseRow[]; has_next: boolean; page: number }
interface ComplaintRow { id: number; status: string; created_at: string; appointment__organization_id: number }
interface ComplaintQueue { complaints: ComplaintRow[]; has_next: boolean; page: number }

const categories = ["SERVICE", "SECURITY", "CLINICAL_SAFETY"];
const priorities = ["ROUTINE", "HIGH", "URGENT"];
const statuses = ["OPEN", "INVESTIGATING", "AWAITING_ORGANIZATION", "ESCALATED", "RESOLVED"];

export default function PlatformCases({ accountId }: { accountId: number }) {
  const location = useLocation();
  const requestedCaseId = idFromQuery(new URL(location, window.location.origin).searchParams.get("case"));
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<CaseDetail>();
  const listPath = "/superadmin/cases/?" + new URLSearchParams({ ...(status ? { status } : {}), page: String(page) });
  const cases = useProtectedResource<Page>(listPath);
  const reviewers = useProtectedResource<{ reviewers: Reviewer[] }>("/superadmin/case-reviewers/");
  const complaints = useProtectedResource<ComplaintQueue>("/superadmin/complaints/");
  const action = useClinicalAction();
  const [notice, setNotice] = useState("");
  const [deepLinkError, setDeepLinkError] = useState<{ id: number; message: string } | null>(null);

  useEffect(() => {
    if (!requestedCaseId) return;
    const controller = new AbortController();
    void protectedRequest<{ case: CaseDetail }>(`/superadmin/cases/${requestedCaseId}/`, { signal: controller.signal })
      .then(result => { if (result.case?.id === requestedCaseId) setSelected(result.case); })
      .catch(error => { if (!controller.signal.aborted) setDeepLinkError({
        id: requestedCaseId, message: error instanceof Error ? error.message : "This case is unavailable.",
      }); });
    return () => controller.abort();
  }, [requestedCaseId]);

  async function openCase(id: number) {
    await action.run(async signal => protectedRequest<{ case: CaseDetail }>(`/superadmin/cases/${id}/`, { signal }), result => {
      setSelected(result.case);
      setNotice("");
    });
  }

  async function createCase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(event.currentTarget);
    await action.run(signal => protectedRequest<{ case: CaseDetail }>("/superadmin/cases/", {
      method: "POST", signal,
      body: JSON.stringify({ category: fields.get("category"), priority: fields.get("priority"),
        subject: fields.get("subject"), description: fields.get("description") }),
    }), result => {
      setSelected(result.case);
      setNotice("Case created and assigned to you.");
      cases.reload();
      form.reset();
    });
  }

  async function claimCase(row: CaseRow) {
    await action.run(signal => protectedRequest<{ case: CaseDetail }>(`/superadmin/cases/${row.id}/`, {
      method: "PATCH", signal, body: JSON.stringify({ version: row.version, action: "ASSIGN", reviewer_id: accountId }),
    }), result => {
      setSelected(result.case);
      setNotice("Case assigned to you.");
      cases.reload();
    });
  }

  async function createFromComplaint(row: ComplaintRow) {
    await action.run(signal => protectedRequest<{ case: CaseDetail }>("/superadmin/cases/", {
      method: "POST", signal,
      body: JSON.stringify({
        category: "SERVICE", priority: "ROUTINE", subject: "Patient complaint review",
        description: "Review the linked patient complaint and record the case decision.",
        complaint_id: row.id, organization_id: row.appointment__organization_id,
      }),
    }), result => {
      setSelected(result.case);
      setNotice("Complaint case created and assigned to you.");
      cases.reload();
      complaints.reload();
    });
  }

  async function updateCase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const fields = new FormData(event.currentTarget);
    const update: Record<string, unknown> = {
      version: selected.version,
      action: fields.get("action"),
      message: String(fields.get("message") ?? ""),
    };
    if (update.action === "ASSIGN") update.reviewer_id = Number(fields.get("reviewer_id"));
    if (update.action === "CLASSIFY") {
      update.category = fields.get("category");
      update.priority = fields.get("priority");
    }
    await action.run(signal => protectedRequest<{ case: CaseDetail }>(`/superadmin/cases/${selected.id}/`, {
      method: "PATCH", signal, body: JSON.stringify(update),
    }), result => {
      setSelected(result.case);
      setNotice("Case updated.");
      cases.reload();
    });
  }

  return <div className="sa-stack">
    <Header title="Complaints and incidents">Review assigned cases with scoped access. Patient and organization details remain hidden until the case is assigned to you.</Header>
    <div className="sa-panels">
      <Panel title="Open a platform case" icon={ShieldAlert}>
        <form className="sa-stack" onSubmit={createCase}>
          <label className="sa-field">Subject<input className="ds-control" name="subject" required maxLength={150} /></label>
          <label className="sa-field">Description<textarea className="ds-control" name="description" required maxLength={4000} rows={3} /></label>
          <div className="sa-account-row">
            <label className="sa-field">Category<select className="ds-control" name="category">{categories.map(value => <option key={value} value={value}>{enumLabel(value)}</option>)}</select></label>
            <label className="sa-field">Priority<select className="ds-control" name="priority">{priorities.map(value => <option key={value} value={value}>{enumLabel(value)}</option>)}</select></label>
          </div>
          <Button type="submit" busy={action.busy}>Create case</Button>
        </form>
      </Panel>
      <Panel title="Unassigned patient complaints" icon={ShieldAlert}>
        <ResourceState loading={complaints.loading} error={complaints.error} reload={complaints.reload} label="Loading complaints…">
          {complaints.data?.complaints.length ? <ul className="clinical-list">{complaints.data.complaints.map(row => <li key={row.id} className="sa-account-row">
            <span><strong>Complaint {row.id}</strong><br /><span className="sa-muted">{enumLabel(row.status)} · {adminDate(row.created_at)}</span></span>
            <Button variant="outline" disabled={action.busy} onClick={() => void createFromComplaint(row)}>Assign and review</Button>
          </li>)}</ul> : <p>No unassigned patient complaints.</p>}
        </ResourceState>
      </Panel>
      <Panel title="Case queue" icon={ShieldAlert}>
        <label className="sa-field">Status filter<select className="ds-control" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
          <option value="">All statuses</option>{statuses.map(value => <option key={value} value={value}>{enumLabel(value)}</option>)}
        </select></label>
        <ResourceState loading={cases.loading} error={cases.error} reload={cases.reload} label="Loading cases…">
          {cases.data?.cases.length ? <ul className="clinical-list">{cases.data.cases.map(row => <li key={row.id} className="sa-account-row">
            <span><strong>{row.subject || "Assigned case required to view subject"}</strong><br />
              <span className="sa-muted">{enumLabel(row.category)} · {enumLabel(row.priority)} · Updated {adminDate(row.updated_at)}</span></span>
            {row.reviewer_id === null ? <Button variant="outline" disabled={action.busy} onClick={() => void claimCase(row)}>Claim case</Button>
              : row.reviewer_id === accountId ? <Button variant="outline" disabled={action.busy} onClick={() => void openCase(row.id)}>Open</Button>
                : <span className="sa-muted">Assigned to another reviewer</span>}
          </li>)}</ul> : <p>No cases match this filter.</p>}
          <div className="sa-account-row"><span>Page {page}</span>
            <Button variant="outline" disabled={page === 1 || action.busy} onClick={() => setPage(value => value - 1)}>Previous</Button>
            <Button variant="outline" disabled={!cases.data?.has_next || action.busy} onClick={() => setPage(value => value + 1)}>Next</Button>
          </div>
        </ResourceState>
      </Panel>
    </div>
    {selected && <Panel title={`Case ${selected.id}`} icon={ShieldAlert} action={<Button variant="outline" onClick={() => setSelected(undefined)}>Close details</Button>}>
      <FactGrid values={[
        ["Status", enumLabel(selected.status)], ["Category", enumLabel(selected.category)], ["Priority", enumLabel(selected.priority)],
        ["Organization", selected.organization_name || "Not linked"], ["Updated", adminDate(selected.updated_at)],
      ]} />
      <p><strong>{selected.subject}</strong></p><p>{selected.description}</p>
      {selected.complaint && <Panel title="Linked patient complaint" icon={ShieldAlert}>
        <FactGrid values={[["Status", enumLabel(selected.complaint.status)]]} />
        <p><strong>{selected.complaint.subject}</strong></p><p>{selected.complaint.description}</p>
      </Panel>}
      <form className="sa-stack" onSubmit={updateCase}>
        <label className="sa-field">Case action<select className="ds-control" name="action">
          <option value="INVESTIGATE">Record investigation update</option><option value="ASSIGN">Assign or claim reviewer</option>
          <option value="CLASSIFY">Change category and priority</option><option value="REQUEST_ORGANIZATION">Request organization response</option>
          <option value="ESCALATE">Escalate for human review</option><option value="RESOLVE">Resolve case</option>
        </select></label>
        <label className="sa-field">Reviewer<select className="ds-control" name="reviewer_id" defaultValue="">
          <option value="">Select reviewer for assignment</option>{reviewers.data?.reviewers.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
        </select></label>
        <div className="sa-account-row">
          <label className="sa-field">Category<select className="ds-control" name="category">{categories.map(value => <option key={value} value={value}>{enumLabel(value)}</option>)}</select></label>
          <label className="sa-field">Priority<select className="ds-control" name="priority">{priorities.map(value => <option key={value} value={value}>{enumLabel(value)}</option>)}</select></label>
        </div>
        <label className="sa-field">Decision or investigation note<textarea className="ds-control" name="message" maxLength={4000} required rows={3} /></label>
        <Button type="submit" busy={action.busy}>Save case action</Button>
      </form>
      <h3>Case history</h3>
      <ul className="clinical-list">{selected.events.map(event => <li key={event.id}>
        <strong>{enumLabel(event.kind)}</strong><p>{event.message || "No note recorded."}</p><time>{adminDate(event.created_at)}</time>
      </li>)}</ul>
    </Panel>}
    {notice && <p role="status">{notice}</p>}{action.error && <p role="alert">{action.error}</p>}
    {deepLinkError && deepLinkError.id === requestedCaseId && <p role="alert">{deepLinkError.message}</p>}
  </div>;
}
