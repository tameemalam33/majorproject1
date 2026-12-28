import { useState } from "react";
import { Activity, Bell, Flag, Wrench } from "lucide-react";
import { Button } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { useClinicalAction } from "../clinical/ClinicalUI";
import { Header, Panel, ResourceState } from "./AdminUI";

interface Controls {
  version: number;
  maintenance_enabled: boolean;
  maintenance_message: string;
  start_at: string | null;
  end_at: string | null;
  blocked_operations: string[];
  features: { id: number; key: string; organization_id: number | null; organization_name: string; enabled: boolean; version: number }[];
}
interface Category { id: number; name: string; is_active: boolean }
interface Announcement { id: number; title: string; message: string; audience: string; publish_at: string; expires_at: string | null; archived_at: string | null }
interface WorkerState {
  name: string;
  interval_seconds: number;
  state: "never_run" | "running" | "healthy" | "failed" | "stale";
  last_started_at: string | null;
  last_succeeded_at: string | null;
  last_failed_at: string | null;
  last_failure: string;
}

function workerTime(value: string | null) {
  return value ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value)) : "Not recorded";
}

export default function PlatformControls() {
  const controls = useProtectedResource<Controls>("/superadmin/platform/controls/");
  const categories = useProtectedResource<{ categories: Category[] }>("/superadmin/platform/categories/");
  const announcements = useProtectedResource<{ announcements: Announcement[] }>("/superadmin/platform/announcements/");
  const workers = useProtectedResource<{ workers: WorkerState[] }>("/superadmin/platform/system-health/");
  const action = useClinicalAction();
  const [notice, setNotice] = useState("");
  const [categoryName, setCategoryName] = useState("");
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");

  async function saveMaintenance(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = controls.data;
    if (!data) return;
    const form = new FormData(event.currentTarget);
    await action.run(signal => protectedRequest("/superadmin/platform/controls/", { method: "PUT", signal, body: JSON.stringify({
      version: data.version, enabled: form.has("enabled"), message: String(form.get("message") ?? ""),
      blocked_operations: form.getAll("operation"),
      start_at: form.get("start_at") ? new Date(String(form.get("start_at"))).toISOString() : null,
      end_at: form.get("end_at") ? new Date(String(form.get("end_at"))).toISOString() : null,
    }) }), () => { setNotice("Maintenance settings saved."); controls.reload(); });
  }

  async function addCategory(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await action.run(signal => protectedRequest("/superadmin/platform/categories/", {
      method: "POST", signal, body: JSON.stringify({ name: categoryName }),
    }), () => { setCategoryName(""); setNotice("Service category added."); categories.reload(); });
  }

  async function addAnnouncement(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await action.run(signal => protectedRequest("/superadmin/platform/announcements/", {
      method: "POST", signal, body: JSON.stringify({ title, message, audience: "ALL", publish_at: new Date().toISOString() }),
    }), () => { setTitle(""); setMessage(""); setNotice("Platform announcement published."); announcements.reload(); });
  }

  async function changeFeature(feature: Controls["features"][number]) {
    await action.run(signal => protectedRequest("/superadmin/platform/features/", { method: "POST", signal,
      body: JSON.stringify({ key: feature.key, organization_id: feature.organization_id, enabled: !feature.enabled, version: feature.version }),
    }), () => { setNotice("Feature control updated."); controls.reload(); });
  }

  return <div className="sa-stack">
    <Header title="Platform controls">Manage service taxonomy, announcements, feature rollout and planned maintenance.</Header>
    <ResourceState loading={controls.loading || categories.loading || announcements.loading}
      error={controls.error || categories.error || announcements.error} reload={() => { controls.reload(); categories.reload(); announcements.reload(); }} label="Loading platform controls…">
      <div className="sa-panels">
        <Panel title="Maintenance window" icon={Wrench}>
          <form className="sa-stack" onSubmit={saveMaintenance}>
            <label className="clinical-checkbox"><input name="enabled" type="checkbox" defaultChecked={controls.data?.maintenance_enabled} />Enable selected restrictions</label>
            <label className="sa-field">Message<input className="ds-control" name="message" maxLength={240} defaultValue={controls.data?.maintenance_message} /></label>
            <label className="sa-field">Planned start<input className="ds-control" type="datetime-local" name="start_at" defaultValue={controls.data?.start_at?.slice(0, 16)} /></label>
            <label className="sa-field">Planned end<input className="ds-control" type="datetime-local" name="end_at" defaultValue={controls.data?.end_at?.slice(0, 16)} /></label>
            <fieldset className="sa-stack"><legend>Restricted operations</legend>
              {["public_discovery", "new_booking", "new_home_care_request", "story_submission"].map(value => <label className="clinical-checkbox" key={value}>
                <input type="checkbox" name="operation" value={value} defaultChecked={controls.data?.blocked_operations.includes(value)} />{value.replaceAll("_", " ")}
              </label>)}
            </fieldset>
            <p>Clinical documentation, medication administration and active Home Care visits remain available.</p>
            <Button type="submit" busy={action.busy}>Save maintenance settings</Button>
          </form>
        </Panel>
        <Panel title="Service categories" icon={Flag}>
          <form className="sa-account-row" onSubmit={addCategory}>
            <label className="sa-field">Category name<input className="ds-control" required minLength={2} maxLength={100} value={categoryName} onChange={event => setCategoryName(event.target.value)} /></label>
            <Button type="submit" busy={action.busy}>Add category</Button>
          </form>
          <ul className="clinical-list">{categories.data?.categories.map(row => <li key={row.id} className="sa-account-row">
            <strong>{row.name}</strong><Button variant="outline" disabled={!row.is_active || action.busy} onClick={() => void action.run(signal => protectedRequest(`/superadmin/platform/categories/${row.id}/`, {
              method: "PATCH", signal, body: JSON.stringify({ is_active: false }),
            }), () => { setNotice("Category deactivated."); categories.reload(); })}>Deactivate</Button>
          </li>)}</ul>
        </Panel>
        <Panel title="Feature rollout" icon={Flag}>
          {controls.data?.features.length ? <ul className="clinical-list">{controls.data.features.map(row => <li className="sa-account-row" key={row.id}>
            <span><strong>{row.key}</strong><br />{row.organization_name}</span>
            <Button variant="outline" disabled={action.busy} onClick={() => void changeFeature(row)}>{row.enabled ? "Disable" : "Enable"}</Button>
          </li>)}</ul> : <p>No feature overrides are configured. Features use their application defaults.</p>}
        </Panel>
        <Panel title="Worker system health" icon={Activity}>
          <ResourceState loading={workers.loading} error={workers.error} reload={workers.reload} label="Loading worker health…">
            <ul className="clinical-list">{workers.data?.workers.map(worker => <li key={worker.name} className="sa-account-row">
              <span><strong>{worker.name.replaceAll("_", " ")}</strong><br />
                <span className="sa-muted">Every {worker.interval_seconds} seconds · Last started {workerTime(worker.last_started_at)}</span><br />
                <span className="sa-muted">Last succeeded {workerTime(worker.last_succeeded_at)}</span>
                {worker.last_failure && <><br /><span className="sa-error">Last failure: {worker.last_failure}</span></>}
              </span>
              <span className="sa-badge" data-status={worker.state}>{worker.state.replaceAll("_", " ")}</span>
            </li>)}</ul>
          </ResourceState>
          <p className="sa-muted">A stale or failed state needs operational review. A status row does not prove a hosted scheduler is running.</p>
        </Panel>
        <Panel title="Platform announcements" icon={Bell}>
          <form className="sa-stack" onSubmit={addAnnouncement}>
            <label className="sa-field">Title<input className="ds-control" required maxLength={160} value={title} onChange={event => setTitle(event.target.value)} /></label>
            <label className="sa-field">Message<textarea className="ds-control" required maxLength={3000} value={message} onChange={event => setMessage(event.target.value)} /></label>
            <Button type="submit" busy={action.busy}>Publish to everyone</Button>
          </form>
          <ul className="clinical-list">{announcements.data?.announcements.map(row => <li key={row.id}>
            <strong>{row.title}</strong><p>{row.message}</p>{row.archived_at ? <span>Archived</span> : <Button variant="outline" disabled={action.busy} onClick={() => void action.run(signal => protectedRequest(`/superadmin/platform/announcements/${row.id}/archive/`, { method: "POST", signal }), () => { announcements.reload(); setNotice("Announcement archived."); })}>Archive</Button>}
          </li>)}</ul>
        </Panel>
      </div>
    </ResourceState>
    {notice && <p role="status">{notice}</p>}{action.error && <p role="alert">{action.error}</p>}
  </div>;
}
