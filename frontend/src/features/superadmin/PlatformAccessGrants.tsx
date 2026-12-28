import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { Button, Dialog } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { useClinicalAction } from "../clinical/ClinicalUI";
import { enumLabel } from "./adminData";
import { Header, Panel, ResourceState } from "./AdminUI";

interface EligibleUser { id: number; username: string; name: string }
interface Grant { id: number; user_id: number; username: string; permission: string; active: boolean }
interface GrantsData { grants: Grant[]; eligible_users: EligibleUser[] }

const permissions = ["OWNER", "VERIFICATION", "ACCOUNTS", "MODERATION", "CASES", "AUDIT", "SETTINGS", "ANALYTICS"];

export default function PlatformAccessGrants() {
  const query = useProtectedResource<GrantsData>("/superadmin/platform/grants/");
  const action = useClinicalAction();
  const [userId, setUserId] = useState("");
  const [permission, setPermission] = useState("VERIFICATION");
  const [removing, setRemoving] = useState<Grant>();
  const [notice, setNotice] = useState("");

  async function addGrant(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await action.run(signal => protectedRequest("/superadmin/platform/grants/", {
      method: "POST", signal, body: JSON.stringify({ user_id: Number(userId), permission }),
    }), () => {
      setNotice("Platform permission saved.");
      setUserId("");
      query.reload();
    });
  }

  async function removeGrant() {
    if (!removing) return;
    await action.run(signal => protectedRequest(`/superadmin/platform/grants/${removing.id}/`, {
      method: "DELETE", signal,
    }), () => {
      setNotice("Platform permission removed.");
      setRemoving(undefined);
      query.reload();
    });
  }

  return <div className="sa-stack">
    <Header title="Platform access">Grant narrowly scoped platform work to active Super Admin accounts. The final active platform owner cannot be removed.</Header>
    <ResourceState loading={query.loading} error={query.error} reload={query.reload} label="Loading platform access…">
      {query.data && <div className="sa-panels">
        <Panel title="Grant a permission" icon={ShieldCheck}>
          <form className="sa-stack" onSubmit={addGrant}>
            <label className="sa-field">Super Admin account<select className="ds-control" required value={userId} onChange={event => setUserId(event.target.value)}>
              <option value="">Choose an active Super Admin</option>{query.data.eligible_users.map(user =>
                <option key={user.id} value={user.id}>{user.name} ({user.username})</option>
              )}
            </select></label>
            <label className="sa-field">Permission<select className="ds-control" value={permission} onChange={event => setPermission(event.target.value)}>
              {permissions.map(value => <option key={value} value={value}>{enumLabel(value)}</option>)}
            </select></label>
            <Button type="submit" busy={action.busy} disabled={!userId}>Save permission</Button>
          </form>
        </Panel>
        <Panel title="Current grants" icon={ShieldCheck}>
          {query.data.grants.length ? <ul className="clinical-list">{query.data.grants.map(grant => <li className="sa-account-row" key={grant.id}>
            <span><strong>{grant.username}</strong><br />{enumLabel(grant.permission)} · {grant.active ? "Active account" : "Inactive account"}</span>
            <Button variant="destructive" disabled={action.busy} onClick={() => setRemoving(grant)}>Remove</Button>
          </li>)}</ul> : <p>No platform permissions are assigned.</p>}
        </Panel>
      </div>}
    </ResourceState>
    {notice && <p role="status">{notice}</p>}{action.error && <p role="alert">{action.error}</p>}
    {removing && <Dialog title="Remove platform permission" onDismiss={() => setRemoving(undefined)} busy={action.busy}>
      <div className="sa-stack sa-dialog-body">
        <p>Remove {enumLabel(removing.permission)} from {removing.username}? The server will keep the final active owner grant protected.</p>
        {action.error && <p role="alert">{action.error}</p>}
        <div className="ds-dialog-actions">
          <Button variant="outline" disabled={action.busy} onClick={() => setRemoving(undefined)}>Cancel</Button>
          <Button variant="destructive" busy={action.busy} onClick={() => void removeGrant()}>Remove permission</Button>
        </div>
      </div>
    </Dialog>}
  </div>;
}
