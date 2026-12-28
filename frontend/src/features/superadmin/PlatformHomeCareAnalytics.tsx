import { Activity, CalendarCheck, HeartHandshake, MapPin } from "lucide-react";
import { useProtectedResource } from "../../lib/protectedResource";
import { FactGrid, Header, Panel, ResourceState } from "./AdminUI";
import { enumLabel, adminDate } from "./adminData";

interface HomeCareAnalytics {
  from: string;
  to: string;
  timezone: string;
  request_count: number;
  requests_by_state: Record<string, number>;
  daily_requests: { date: string; count: number }[];
  service_demand: { id: number; name: string; count: number }[];
  scheduled_visits: number;
  completed_visits: number;
  cancelled_visits: number;
  missed_visits: number;
  cancellation_rate: number | null;
  missed_rate: number | null;
  recurring_plans: Record<string, number>;
  recurring_requests: number;
  organizations_by_status: Record<string, number>;
}

export default function PlatformHomeCareAnalytics() {
  const query = useProtectedResource<HomeCareAnalytics>("/superadmin/home-care/analytics/");
  const data = query.data;
  return <div className="sa-stack">
    <Header title="Home Care oversight">Aggregated activity and service demand. This view does not include patient or visit narratives.</Header>
    <ResourceState loading={query.loading} error={query.error} reload={query.reload} label="Loading Home Care analytics…">
      {data && <>
        <p className="sa-muted">{adminDate(data.from, true)} to {adminDate(data.to, true)} · {data.timezone}</p>
        <div className="sa-panels">
          <Panel title="Requests" icon={Activity}><FactGrid values={[
            ["Total requests", data.request_count], ["Recurring requests", data.recurring_requests],
            ...Object.entries(data.requests_by_state).map(([state, count]) => [enumLabel(state), count] as [string, number]),
          ]} /></Panel>
          <Panel title="Visit outcomes" icon={CalendarCheck}><FactGrid values={[
            ["Scheduled visits", data.scheduled_visits], ["Completed visits", data.completed_visits],
            ["Cancelled visits", data.cancelled_visits], ["Missed visits", data.missed_visits],
            ["Cancellation rate", data.cancellation_rate === null ? "Unavailable" : `${data.cancellation_rate}%`],
            ["Missed rate", data.missed_rate === null ? "Unavailable" : `${data.missed_rate}%`],
          ]} /></Panel>
          <Panel title="Recurring plan status" icon={HeartHandshake}><FactGrid values={
            Object.entries(data.recurring_plans).map(([status, count]) => [enumLabel(status), count])
          } /></Panel>
          <Panel title="Organizations by status" icon={MapPin}><FactGrid values={
            Object.entries(data.organizations_by_status).map(([status, count]) => [enumLabel(status), count])
          } /></Panel>
        </div>
        <div className="sa-panels">
          <Panel title="Service demand" icon={HeartHandshake}>
            {data.service_demand.length ? <ul className="clinical-list">{data.service_demand.map(service =>
              <li className="sa-account-row" key={service.id}><strong>{service.name}</strong><span>{service.count}</span></li>
            )}</ul> : <p>No Home Care requests in this period.</p>}
          </Panel>
          <Panel title="Daily requests" icon={CalendarCheck}>
            {data.daily_requests.length ? <ul className="clinical-list">{data.daily_requests.map(day =>
              <li className="sa-account-row" key={day.date}><time dateTime={day.date}>{adminDate(day.date, true)}</time><span>{day.count}</span></li>
            )}</ul> : <p>No daily request activity.</p>}
          </Panel>
        </div>
      </>}
    </ResourceState>
  </div>;
}
