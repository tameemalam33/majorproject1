import { useState, type FormEvent } from "react";
import { MailPlus, UsersRound } from "lucide-react";
import type { OrganizationSummary } from "../../app/useAccount";
import { useLocation } from "../../app/navigation";
import { Button, Dialog } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { ClinicalEmpty, ClinicalHeader, ClinicalResult, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import { displayDate } from "../patient/patientData";
import { AdminStatus, ConfirmAction, OrganizationToast } from "./OrganizationUI";
import { organizationEndpoint, type Department } from "./organizationData";

const roles = { DOCTOR: "Doctor", NURSE: "Nurse", RECEPTIONIST: "Receptionist" } as const;
type StaffRole = keyof typeof roles;
type Invitation = { id: number; email: string; role: StaffRole; state: string; expires_at: string };
type Membership = { id: number; name: string; role: StaffRole; email: string; is_active: boolean;
  membership_active: boolean; is_verified: boolean; department_ids: number[] };

export default function StaffInvitations({ organization }: { organization: OrganizationSummary }) {
  const endpoint = organizationEndpoint(organization.id, "staff-invitations/");
  const query = useProtectedResource<{ invitations: Invitation[] }>(endpoint);
  const action = useClinicalAction();
  const [creating, setCreating] = useState(false);
  const [cancel, setCancel] = useState<Invitation>();
  const [inviteLink, setInviteLink] = useState("");
  const [copyMessage, setCopyMessage] = useState("");
  const [message, setMessage] = useState("");

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void action.run(signal => protectedRequest<{ invitation: Invitation; token: string }>(endpoint, {
      method: "POST", signal, body: JSON.stringify({ email: form.get("email"), role: form.get("role") }),
    }), result => {
      if (!result.invitation?.id || !result.token) {
        action.setError("The invitation could not be verified.");
        return;
      }
      const link = new URL("/staff-invitation", window.location.origin);
      link.hash = new URLSearchParams({ token: result.token }).toString();
      setInviteLink(link.toString());
      setCopyMessage("");
      setCreating(false);
      query.reload();
    });
  }

  function cancelInvite(invitation: Invitation) {
    void action.run(signal => protectedRequest<{ invitation: Invitation }>(endpoint + invitation.id + "/", {
      signal, method: "DELETE",
    }), result => {
      if (result.invitation?.state !== "CANCELLED") { action.setError("Cancellation could not be verified."); return; }
      setCancel(undefined);
      setMessage("Invitation cancelled.");
      query.reload();
    });
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(inviteLink);
      setCopyMessage("Invitation link copied.");
    } catch {
      setCopyMessage("Select the link and copy it from the field.");
    }
  }

  return <div className="clinical-stack">
    <ClinicalHeader title="Staff invitations" description={organization.name}
      actions={<Button onClick={() => { action.setError(""); setCreating(true); }}><MailPlus size={18} aria-hidden />Invite staff</Button>} />
    <Panel title="Invitations" icon={MailPlus}>
      <ClinicalResult {...query} label="Loading staff invitations…">
        {query.data?.invitations.length ? <ul className="clinical-list clinical-cards">{query.data.invitations.map(item =>
          <li className="ds-card clinical-item" key={item.id}>
            <div className="clinical-titlebar"><h3>{item.email}</h3><AdminStatus status={item.state} /></div>
            <p>{roles[item.role]} · Expires {displayDate(item.expires_at, true)}</p>
            {item.state === "PENDING" && <div><Button variant="outline" onClick={() => {
              action.setError(""); setCancel(item);
            }}>Cancel invitation</Button></div>}
          </li>)}</ul> : <ClinicalEmpty title="No staff invitations" />}
      </ClinicalResult>
    </Panel>
    <StaffMemberships organizationId={organization.id} />
    {creating && <Dialog title="Invite staff" busy={action.busy} onDismiss={() => setCreating(false)}>
      <form className="ds-dialog-form" onSubmit={create}>
        <label>Work email<input className="ds-control" type="email" name="email" required maxLength={254} disabled={action.busy} /></label>
        <label>Role<select className="ds-control" name="role" required defaultValue="" disabled={action.busy}>
          <option value="">Choose a role</option>
          {Object.entries(roles).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <Feedback error={action.error} />
        <div className="ds-dialog-actions"><Button variant="outline" onClick={() => setCreating(false)} disabled={action.busy}>Cancel</Button>
          <Button type="submit" busy={action.busy}>Create invitation</Button></div>
      </form>
    </Dialog>}
    {inviteLink && <Dialog title="Share staff invitation" onDismiss={() => setInviteLink("")}>
      <p>Send this single-use link privately to the invited staff member. It is displayed only here.</p>
      <label className="clinical-stack">Invitation link<input className="ds-control" value={inviteLink} readOnly spellCheck={false}
        autoComplete="off" onFocus={event => event.currentTarget.select()} /></label>
      <Feedback message={copyMessage} />
      <div className="ds-dialog-actions"><Button variant="outline" onClick={() => setInviteLink("")}>Done</Button>
        <Button onClick={() => void copyLink()}>Copy invitation link</Button></div>
    </Dialog>}
    {cancel && <ConfirmAction title="Cancel invitation?" label="Cancel invitation" destructive
      onCancel={() => setCancel(undefined)} onConfirm={() => cancelInvite(cancel)} busy={action.busy} error={action.error}>
      The invitation for {cancel.email} will expire immediately.
    </ConfirmAction>}
    <OrganizationToast message={message} onDismiss={() => setMessage("")} />
  </div>;
}

function StaffMemberships({ organizationId }: { organizationId: number }) {
  const endpoint = organizationEndpoint(organizationId, "staff-memberships/");
  const departments = useProtectedResource<{ departments: Department[] }>(organizationEndpoint(organizationId, "departments/"));
  const location = useLocation();
  const [department, setDepartment] = useState(() => {
    const value = new URL(location, window.location.origin).searchParams.get("department") ?? "";
    return /^[1-9]\d{0,15}$/.test(value) ? value : "";
  });
  const [role, setRole] = useState("");
  const [editing, setEditing] = useState<Membership>();
  const [changing, setChanging] = useState<Membership>();
  const [message, setMessage] = useState("");
  const filter = new URLSearchParams({ ...(role ? { role } : {}), ...(department ? { department_id: department } : {}) });
  const query = useProtectedResource<{ memberships: Membership[] }>(endpoint + "?" + filter);
  const action = useClinicalAction();
  const departmentRows = departments.data?.departments ?? [];

  function update(person: Membership, change: { is_active: boolean } | { department_ids: number[] }) {
    void action.run(signal => protectedRequest<{ membership: Membership }>(endpoint + person.id + "/", {
      method: "PATCH", signal, body: JSON.stringify(change),
    }), result => {
      if (result.membership?.id !== person.id) { action.setError("Membership update could not be verified."); return; }
      setChanging(undefined);
      setEditing(undefined);
      setMessage("Staff membership updated.");
      query.reload();
    });
  }

  return <div id="staff-memberships"><Panel title="Staff memberships" icon={UsersRound}>
    <Feedback message={message} />
    <div className="clinical-filter">
      <label>Staff role<select className="ds-control" value={role} onChange={event => setRole(event.target.value)}>
        <option value="">All roles</option>
        {Object.entries(roles).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label>Department<select className="ds-control" value={department} disabled={departments.loading}
        onChange={event => setDepartment(event.target.value)}>
        <option value="">All departments</option>
        {departmentRows.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
    </div>
    {departments.error && <div className="clinical-actions"><Feedback error={departments.error} />
      <Button variant="outline" onClick={departments.reload}>Retry departments</Button></div>}
    <ClinicalResult {...query} label="Loading staff memberships…">
      {query.data?.memberships.length ? <ul className="clinical-list clinical-cards">{query.data.memberships.map(person =>
        <li className="ds-card clinical-item" key={person.id}>
          <div className="clinical-titlebar"><h3>{person.name}</h3><AdminStatus status={person.is_active ? "ACTIVE" : "INACTIVE"} /></div>
          <p>{roles[person.role]} · {person.email}</p>
          {person.role !== "RECEPTIONIST" && <p>{person.is_verified ? "Professionally verified" : "Verification pending"}</p>}
          <p>{departmentRows.filter(item => person.department_ids.includes(item.id)).map(item => item.name).join(", ") || "No departments assigned"}</p>
          <div className="clinical-actions">
            <Button variant="outline" disabled={!departments.data} onClick={() => { action.setError(""); setEditing(person); }}>Assign departments</Button>
            <Button variant="ghost" onClick={() => { action.setError(""); setChanging(person); }}>
              {person.membership_active ? "Deactivate membership" : "Reactivate membership"}
            </Button>
          </div>
        </li>)}</ul> : <ClinicalEmpty title="No staff memberships match this view" />}
    </ClinicalResult>
    {editing && <Dialog title="Assign departments" busy={action.busy} onDismiss={() => setEditing(undefined)}>
      <form className="ds-dialog-form" onSubmit={event => {
        event.preventDefault();
        update(editing, { department_ids: new FormData(event.currentTarget).getAll("department").map(Number) });
      }}>
        <p>{editing.name}</p>
        <fieldset className="clinical-stack" disabled={action.busy}><legend>Active departments</legend>
          {departmentRows.filter(item => item.is_active).map(item => <label key={item.id}>
            <input type="checkbox" name="department" value={item.id} defaultChecked={editing.department_ids.includes(item.id)} /> {item.name}
          </label>)}
        </fieldset>
        <Feedback error={action.error} />
        <div className="ds-dialog-actions"><Button variant="outline" disabled={action.busy} onClick={() => setEditing(undefined)}>Cancel</Button>
          <Button type="submit" busy={action.busy}>Save department assignments</Button></div>
      </form>
    </Dialog>}
    {changing && <ConfirmAction title={changing.membership_active ? "Deactivate membership?" : "Reactivate membership?"}
      label={changing.membership_active ? "Deactivate" : "Reactivate"} destructive={changing.membership_active}
      onCancel={() => setChanging(undefined)} onConfirm={() => update(changing, { is_active: !changing.membership_active })}
      busy={action.busy} error={action.error}>
      {changing.membership_active ? `${changing.name} will lose access to this organization.` : `${changing.name} can access this organization again.`}
    </ConfirmAction>}
  </Panel></div>;
}
