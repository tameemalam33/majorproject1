import { Activity, BriefcaseMedical, CalendarCheck, ClipboardList, House, UsersRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui";
import { useProtectedResource } from "../../lib/protectedResource";
import { ClinicalEmpty, ClinicalHeader, ClinicalResult, FactGrid, Metrics, Panel } from "../clinical/ClinicalUI";
import { displayDate } from "../patient/patientData";

type Counts = Record<string, number>;
type Analytics = {
  from: string; to: string; timezone: string; request_count: number; requests_by_state: Counts;
  daily_requests: { date: string; count: number }[]; service_demand: { id: number; name: string; count: number }[];
  scheduled_visits: number; completed_visits: number; cancelled_visits: number; missed_visits: number;
  cancellation_rate: number | null; missed_rate: number | null; recurring_plans: Counts; recurring_requests: number;
  staff_workload?: { id: number; name: string; role: string; scheduled: number; completed: number; missed: number }[];
  organizations_by_status?: Counts;
};
const name = (value: string) => value.toLowerCase().split("_").map(word => word.slice(0, 1).toUpperCase() + word.slice(1)).join(" ");
const percent = (value: number | null) => value === null ? "No recorded outcomes" : value + "%";

export default function HomeCareAnalytics({ organizationId }: { organizationId?: number }) {
  const endpoint = organizationId ? `/organization/${organizationId}/home-care/analytics/` : "/superadmin/home-care/analytics/";
  const [filter, setFilter] = useState("");
  const query = useProtectedResource<Analytics>(endpoint + "?" + filter);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    for (const field of ["from", "to"]) {
      const value = fields.get(field);
      if (value) params.set(field, String(value));
    }
    if (filter === params.toString()) query.reload(); else setFilter(params.toString());
  }

  return <div className="clinical clinical-stack">
    <ClinicalHeader title={organizationId ? "Home Care analytics" : "Home Care oversight"} />
    <form className="ds-card clinical-filter" onSubmit={apply}>
      <label>Start date<input className="ds-control" name="from" type="date" /></label>
      <label>End date<input className="ds-control" name="to" type="date" /></label>
      <Button type="submit" variant="outline">Apply date range</Button>
    </form>
    <ClinicalResult {...query} label="Loading Home Care activity…">
      {query.data && <AnalyticsPanels data={query.data} />}
    </ClinicalResult>
  </div>;
}

function Breakdown({ counts }: { counts: Counts }) {
  const total = Object.values(counts).reduce((sum, value) => sum + value, 0);
  if (!total) return <ClinicalEmpty title="No activity in this period" />;
  return <ul className="clinical-list clinical-history">{Object.entries(counts).filter(([, count]) => count > 0).map(([label, count]) => (
    <li key={label}><div className="clinical-titlebar"><span>{name(label)}</span><strong>{count}</strong></div>
      <progress aria-label={name(label)} value={count} max={total} style={{ width: "100%" }} /></li>
  ))}</ul>;
}

function AnalyticsPanels({ data }: { data: Analytics }) {
  return <div className="clinical-stack">
    <p>{displayDate(data.from)} to {displayDate(data.to)} · {data.timezone}</p>
    <Metrics items={[
      { label: "Requests", value: data.request_count, icon: ClipboardList },
      { label: "Scheduled visits", value: data.scheduled_visits, icon: CalendarCheck },
      { label: "Completed visits", value: data.completed_visits, icon: BriefcaseMedical },
      { label: "Recurring requests", value: data.recurring_requests, icon: House },
    ]} />
    <div className="clinical-columns">
      <Panel title="Request status distribution" icon={Activity}><Breakdown counts={data.requests_by_state} /></Panel>
      <Panel title="Service demand" icon={BriefcaseMedical}>
        {data.service_demand.length ? <ul className="clinical-list clinical-history">{data.service_demand.map(service =>
          <li className="clinical-titlebar" key={service.id}><span>{service.name}</span><strong>{service.count}</strong></li>
        )}</ul> : <ClinicalEmpty title="No requested services in this period" />}
      </Panel>
    </div>
    <div className="clinical-columns">
      <Panel title="Visit outcomes" icon={CalendarCheck}><FactGrid values={[
        ["Cancelled visits", data.cancelled_visits], ["Missed visits", data.missed_visits],
        ["Cancellation rate", percent(data.cancellation_rate)], ["Missed rate", percent(data.missed_rate)],
      ]} /></Panel>
      <Panel title="Recurring plans" icon={CalendarCheck}><Breakdown counts={data.recurring_plans} /></Panel>
    </div>
    <Panel title="Daily requests" icon={Activity}><Breakdown counts={Object.fromEntries(
      data.daily_requests.map(row => [displayDate(row.date), row.count]),
    )} /></Panel>
    {data.staff_workload && <Panel title="Staff workload" icon={UsersRound}>
      {data.staff_workload.length ? <ul className="clinical-list clinical-history">{data.staff_workload.map(person => (
        <li key={person.id}><strong>{person.name} · {name(person.role)}</strong>
          <FactGrid values={[["Scheduled", person.scheduled], ["Completed", person.completed], ["Missed", person.missed]]} /></li>
      ))}</ul> : <ClinicalEmpty title="No assigned visits in this period" />}
    </Panel>}
    {data.organizations_by_status && <Panel title="Organizations with active services" icon={House}>
      <Breakdown counts={data.organizations_by_status} />
    </Panel>}
  </div>;
}
