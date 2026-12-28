import { useState, type FormEvent } from "react";
import { BarChart3, Building2, CalendarCheck, CalendarDays, Clock3, UsersRound } from "lucide-react";
import type { OrganizationSummary } from "../../app/useAccount";
import { Button } from "../../components/ui";
import { useProtectedResource } from "../../lib/protectedResource";
import { ClinicalEmpty, ClinicalHeader, ClinicalResult, FactGrid, Panel } from "../clinical/ClinicalUI";
import { displayDate } from "../patient/patientData";
import { organizationEndpoint } from "./organizationData";

type Activity = { id: number; name: string; appointments: number; tasks: number };
type Analytics = { from: string; to: string; timezone: string; total: number; completed: number;
  completion_rate: number | null; status_counts: Record<string, number>; daily: { date: string; total: number }[];
  departments: (Activity & { is_active: boolean })[]; staff: (Activity & { role: string })[];
  utilization: { reserved_slots: number; available_slots: number; total_slots: number; rate: number | null };
};

const labels: Record<string, string> = {
  PENDING: "Pending", CONFIRMED: "Confirmed", COMPLETED: "Completed", CANCELLED: "Cancelled", REJECTED: "Rejected",
  DOCTOR: "Doctor", NURSE: "Nurse", RECEPTIONIST: "Receptionist",
};

export default function OperationalAnalytics({ organization }: { organization: OrganizationSummary }) {
  const [from, setFrom] = useState<string>();
  const [to, setTo] = useState<string>();
  const [bounds, setBounds] = useState<{ from: string; to: string }>();
  const path = organizationEndpoint(organization.id, "operational-analytics/");
  const resource = useProtectedResource<Analytics>(bounds ? path + "?" + new URLSearchParams(bounds) : path);
  const data = resource.data;

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const selected = { from: String(fields.get("from") ?? ""), to: String(fields.get("to") ?? "") };
    setFrom(selected.from);
    setTo(selected.to);
    if (bounds?.from === selected.from && bounds.to === selected.to) resource.reload();
    else setBounds(selected);
  }

  return <div className="clinical-stack">
    <ClinicalHeader title="Operational analytics" description={organization.name} />
    <form className="ds-card clinical-filter" onSubmit={apply}>
      <label>Start date<input className="ds-control" type="date" name="from" required value={from ?? data?.from ?? ""}
        max={to} onChange={event => setFrom(event.target.value)} /></label>
      <label>End date<input className="ds-control" type="date" name="to" required value={to ?? data?.to ?? ""}
        min={from} onChange={event => setTo(event.target.value)} /></label>
      <Button type="submit" busy={resource.loading}>Apply dates</Button>
    </form>
    <ClinicalResult {...resource} label="Loading operational analytics…">
      {data && <>
        <p>{displayDate(data.from)} to {displayDate(data.to)} · {data.timezone}</p>
        <div className="clinical-columns">
          <Panel title="Appointment completion" icon={CalendarCheck}>
            <FactGrid values={[
              ["Total appointments", data.total], ["Completed appointments", data.completed],
              ["Completion rate", data.completion_rate === null ? "Unavailable" : `${data.completion_rate}%`],
            ]} />
          </Panel>
          <Panel title="Scheduling utilization" icon={Clock3}>
            <FactGrid values={[
              ["Reserved slots", data.utilization.reserved_slots], ["Open slots", data.utilization.available_slots],
              ["Current capacity used", data.utilization.rate === null ? "Unavailable" : `${data.utilization.rate}%`],
            ]} />
            <p>Capacity uses the currently configured working hours, breaks, exceptions and staff commitments for the selected dates.</p>
          </Panel>
        </div>
        <div className="clinical-columns">
          <Panel title="Daily appointment volume" icon={CalendarDays}><Volume data={data} /></Panel>
          <Panel title="Appointment status distribution" icon={BarChart3}>
            {data.total ? <ul className="clinical-list clinical-history">{Object.entries(data.status_counts).map(([status, count]) =>
              <li key={status}>
                <div className="clinical-titlebar"><strong>{labels[status] ?? status}</strong><span>{count}</span></div>
                <meter className="organization-analytics-meter" aria-label={labels[status] ?? status} value={count} min={0} max={data.total} />
              </li>)}</ul> : <ClinicalEmpty title="No appointment statuses in this period" />}
          </Panel>
        </div>
        <div className="clinical-columns">
          <Panel title="Department activity" icon={Building2}>
            <p>Appointments are attributed to the doctor’s department assignments. A visit may count toward more than one department.</p>
            <ActivityList items={data.departments.map(item => ({
              ...item, description: item.is_active ? "Active" : "Inactive",
            }))} empty="No departments" />
          </Panel>
          <Panel title="Staff workload" icon={UsersRound}>
            <ActivityList items={data.staff.map(item => ({
              ...item, description: labels[item.role] ?? item.role,
            }))} empty="No staff in this organization" />
          </Panel>
        </div>
      </>}
    </ClinicalResult>
  </div>;
}

function Volume({ data }: { data: Analytics }) {
  if (!data.total) return <ClinicalEmpty title="No appointments in this period" />;
  const maximum = Math.max(1, ...data.daily.map(day => day.total));
  return <>
    <div className="organization-analytics-bars" aria-hidden="true">
      {data.daily.map(day => <span key={day.date} title={`${displayDate(day.date)} · ${day.total}`}
        style={{ height: `${100 * day.total / maximum}%` }} />)}
    </div>
    <details className="clinical-form">
      <summary>View daily appointment counts</summary>
      <ul className="clinical-list clinical-history">{data.daily.map(day =>
        <li key={day.date} className="clinical-titlebar"><span>{displayDate(day.date)}</span><strong>{day.total}</strong></li>)}</ul>
    </details>
  </>;
}

function ActivityList({ items, empty }: { items: (Activity & { description: string })[]; empty: string }) {
  if (!items.length) return <ClinicalEmpty title={empty} />;
  return <ul className="clinical-list clinical-history">{items.map(row => <li key={row.id}>
    <div className="clinical-titlebar"><strong>{row.name}</strong><span>{row.description}</span></div>
    <FactGrid values={[["Appointments", row.appointments], ["Care tasks", row.tasks]]} />
  </li>)}</ul>;
}
