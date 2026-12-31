import { useState, type FormEvent } from "react";
import { Bell } from "lucide-react";
import { workspacePath, type Role } from "../../app/routes";
import { Button } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { displayDate } from "../patient/patientData";
import { ClinicalEmpty, ClinicalHeader, ClinicalLink, ClinicalResult, Feedback, Panel, useClinicalAction } from "./ClinicalUI";
import { clinicalHref } from "./clinicalData";
import { notificationDetailQuery, notificationSection } from "./notificationDestination.mjs";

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
  PLATFORM_CASE_UPDATE: "Platform case updated",
};
const preferenceFields = [
  ["medication_reminders", "Medication reminders"], ["follow_up_reminders", "Follow-up reminders"],
  ["medical_record_events", "Medical record updates"], ["vault_permission_events", "Health Vault permission changes"],
] as const;
const preferencesPath = "/notifications/preferences/";
type Preferences = Record<(typeof preferenceFields)[number][0], boolean>;
type Notice = { id: number; kind: string; subject_id: number; organization_id?: number; event_key: string; created_at: string; read_at: string | null };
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
    const section = notificationSection(item.kind, role, item.event_key);
    if (!section) return;
    const activeOrganizationId = item.organization_id ?? organizationId;
    const base = role === "DOCTOR" || role === "NURSE"
      ? clinicalHref(role, section, activeOrganizationId)
      : workspacePath(role, section, activeOrganizationId);
    const query = notificationDetailQuery(item.kind, role, item.subject_id, item.event_key);
    return query ? `${base}${base.includes("?") ? "&" : "?"}${query}` : base;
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
              <div><strong>{noticeLabel(item) ?? "Care update"}</strong>
                <p>{displayDate(item.created_at, true)} · {item.read_at ? "Read" : "Unread"}</p></div>
              <div className="clinical-actions">
                {href && <ClinicalLink href={href} secondary>Open related care</ClinicalLink>}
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

function noticeLabel(item: Notice) {
  if (item.event_key.startsWith("appointment-requested:")) return "New appointment request";
  if (item.event_key.startsWith("appointment-confirmed:")) return "Appointment confirmed";
  if (item.event_key.startsWith("appointment-rejected:")) return "Appointment declined";
  if (item.event_key.startsWith("appointment-completed:")) return "Appointment completed";
  if (item.event_key.startsWith("appointment-rescheduled:")) return "Appointment rescheduled";
  if (item.event_key.startsWith("appointment-cancelled:")) return "Appointment cancelled";
  return labels[item.kind];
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
