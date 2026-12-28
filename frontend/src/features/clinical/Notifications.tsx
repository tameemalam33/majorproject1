import { useState, type FormEvent } from "react";
import { Bell } from "lucide-react";
import { workspacePath, type Role } from "../../app/routes";
import { Button } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { displayDate } from "../patient/patientData";
import { ClinicalEmpty, ClinicalHeader, ClinicalLink, ClinicalResult, Feedback, Panel, useClinicalAction } from "./ClinicalUI";
import { clinicalHref } from "./clinicalData";

const labels: Record<string, string> = {
  APPOINTMENT_CONFIRMED: "Appointment confirmed", APPOINTMENT_CANCELLED: "Appointment cancelled",
  APPOINTMENT_RESCHEDULED: "Appointment rescheduled", QUEUE_CHANGED: "Visit status updated",
  TASK_ASSIGNED: "Care task assigned", TASK_COMPLETED: "Care task completed", PRESCRIPTION_ISSUED: "New prescription",
  FOLLOW_UP: "Follow-up recommendation", CLINICAL_MESSAGE: "New encounter message",
  MEDICATION_REMINDER: "Medication reminder", FOLLOW_UP_REMINDER: "Follow-up reminder",
  MEDICAL_RECORD_UPDATED: "New or updated medical record", VAULT_PERMISSION_CHANGED: "Health Vault access changed",
  COMPLAINT_UPDATED: "Complaint updated",
  HOME_CARE_UPDATE: "Home Care visit updated", HOME_CARE_ESCALATION: "Home Care clinical escalation",
  HOME_CARE_PLAN: "Recurring Home Care plan updated", HOME_CARE_REMINDER: "Upcoming Home Care visit",
};
const preferenceFields = [
  ["medication_reminders", "Medication reminders"], ["follow_up_reminders", "Follow-up reminders"],
  ["medical_record_events", "Medical record updates"], ["vault_permission_events", "Health Vault permission changes"],
] as const;
const preferencesPath = "/notifications/preferences/";
type Preferences = Record<(typeof preferenceFields)[number][0], boolean>;
type Notice = { id: number; kind: string; subject_id: number; created_at: string; read_at: string | null };
type Inbox = { notifications: Notice[]; unread_count: number; has_more: boolean };

export default function Notifications({ role, organizationId }: { role: Role; organizationId?: number }) {
  const [filter, setFilter] = useState("all");
  const [showPreferences, setShowPreferences] = useState(false);
  const [pages, setPages] = useState<number[]>([]);
  const query = new URLSearchParams();
  if (filter !== "all") query.set("filter", filter);
  if (pages.length) query.set("before", String(pages.at(-1)));
  const resource = useProtectedResource<Inbox>("/notifications/?" + query.toString());
  const action = useClinicalAction();
  const [message, setMessage] = useState("");
  const data = resource.data;
  const notices = data?.notifications ?? [];

  function markRead(id: number, all = false) {
    setMessage("");
    void action.run(signal => protectedRequest<{ unread_count: number }>(
      all ? "/notifications/" : `/notifications/${id}/`,
      { signal, method: "PATCH", ...(all ? { body: JSON.stringify({ through_id: id }) } : {}) },
    ), () => { setMessage(all ? "Notifications marked read." : "Notification marked read."); resource.reload(); });
  }

  function destination(item: Notice) {
    if (item.kind.startsWith("HOME_CARE_")) {
      if (!(role === "PATIENT" || role === "DOCTOR" || role === "NURSE" || role === "ORGANIZATION_ADMIN" || role === "RECEPTIONIST")) return;
      const path = workspacePath(role, "home-care", organizationId);
      const key = item.kind === "HOME_CARE_PLAN" ? "plans" : `visit=${item.subject_id}`;
      return path + (path.includes("?") ? "&" : "?") + key;
    }
    if (role === "PATIENT") {
      if (item.kind === "PRESCRIPTION_ISSUED") return workspacePath(role, "prescriptions");
      if (item.kind === "FOLLOW_UP" || item.kind === "FOLLOW_UP_REMINDER") return workspacePath(role, "follow-ups");
      if (item.kind === "MEDICATION_REMINDER") return workspacePath(role, "medication-reminders");
      if (item.kind === "MEDICAL_RECORD_UPDATED") return workspacePath(role, "records");
      if (item.kind === "VAULT_PERMISSION_CHANGED") return workspacePath(role, "access-control");
      if (item.kind === "COMPLAINT_UPDATED") return workspacePath(role, "feedback");
      return workspacePath(role, "appointments") + "?appointment=" + item.subject_id;
    }
    // Inboxes are user-scoped. The clinician selects the care organization before opening any record.
    if (role === "DOCTOR") return clinicalHref(role, "appointments", organizationId);
    if (role === "NURSE") return clinicalHref(role, "assignments", organizationId);
  }

  return <div className="clinical clinical-stack">
    <ClinicalHeader title="Notifications" description="Updates about appointments and care."
      actions={role === "PATIENT" && <Button variant="outline" onClick={() => setShowPreferences(value => !value)}
        aria-expanded={showPreferences}>Notification preferences</Button>} />
    {showPreferences && role === "PATIENT" && <NotificationPreferences />}
    <Panel title="Inbox" icon={Bell}>
      <div className="clinical-actions">
        {[["all", "All"], ["unread", "Unread only"], ["read", "Read only"]].map(([value, label]) =>
          <Button key={value} variant="outline" aria-pressed={filter === value} onClick={() => { setFilter(value); setPages([]); }}>{label}</Button>)}
        <Button variant="outline" busy={resource.loading} onClick={resource.reload}>Refresh inbox</Button>
        {filter !== "read" && !pages.length && data?.unread_count && notices[0] ? <Button variant="ghost" busy={action.busy}
          onClick={() => markRead(notices[0].id, true)}>Mark all listed and earlier as read</Button> : null}
      </div>
      <Feedback error={action.error} message={message} />
      <ClinicalResult {...resource} label="Loading notifications…">
        {data && <><p role="status">{data.unread_count} unread</p>
          {notices.length ? <ul className="clinical-list clinical-history">{notices.map(item => {
            const href = destination(item);
            return <li className="clinical-titlebar" key={item.id}>
              <div><strong>{labels[item.kind] ?? "Care update"}</strong>
                <p>{displayDate(item.created_at, true)} · {item.read_at ? "Read" : "Unread"}</p></div>
              <div className="clinical-actions">
                {href && <ClinicalLink href={href} secondary>Open workspace section</ClinicalLink>}
                {!item.read_at && <Button variant="ghost" disabled={action.busy} onClick={() => markRead(item.id)}>Mark read</Button>}
              </div>
            </li>;
          })}</ul> : <ClinicalEmpty title={filter === "unread" ? "No unread notifications" : filter === "read" ? "No read notifications" : "No notifications yet"} />}
          <div className="clinical-actions">
            {pages.length > 0 && <Button variant="outline" onClick={() => setPages(history => history.slice(0, -1))}>Previous page</Button>}
            {data.has_more && notices.length > 0 && <Button variant="outline" onClick={() =>
              setPages(history => [...history, notices[notices.length - 1].id])}>Next page</Button>}
          </div>
        </>}
      </ClinicalResult>
    </Panel>
  </div>;
}

function NotificationPreferences() {
  const query = useProtectedResource<{ preferences: Preferences }>(preferencesPath);
  const [saved, setSaved] = useState<Preferences>();
  const action = useClinicalAction();
  const preferences = saved ?? query.data?.preferences;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = Object.fromEntries(preferenceFields.map(([field]) => [field, form.get(field) === "on"]));
    void action.run(signal => protectedRequest<{ preferences: Preferences }>(preferencesPath, {
      signal, method: "PATCH", body: JSON.stringify(body),
    }), result => setSaved(result.preferences));
  }

  return <Panel title="In-app notification preferences" icon={Bell}>
    <ClinicalResult {...query} label="Loading notification preferences…">
      {preferences && <form className="clinical-stack" onSubmit={submit}>
        {preferenceFields.map(([field, label]) => <label className="clinical-checkbox" key={field}>
          <input name={field} type="checkbox" defaultChecked={preferences[field]} disabled={action.busy} />{label}
        </label>)}
        <Feedback error={action.error} message={saved && "Preferences saved."} />
        <div><Button type="submit" busy={action.busy}>Save preferences</Button></div>
      </form>}
    </ClinicalResult>
  </Panel>;
}
