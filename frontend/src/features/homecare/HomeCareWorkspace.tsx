import { lazy, useState } from "react";
import { House } from "lucide-react";
import { navigate, useLocation } from "../../app/navigation";
import { workspacePath, type Role } from "../../app/routes";
import type { OrganizationSummary } from "../../app/useAccount";
import { Button, WorkspaceToast } from "../../components/ui";
import { useProtectedResource } from "../../lib/protectedResource";
import { Badge, ClinicalEmpty, ClinicalHeader, ClinicalLink, ClinicalResult, Panel } from "../clinical/ClinicalUI";
import { idFromQuery } from "../clinical/clinicalData";
import HomeCareRequest from "./HomeCareRequest";
import { stateLabels, visitStamp, visitsPath, type HomeVisit } from "./homeCareData";

const HomeCareVisitDetails = lazy(() => import("./HomeCareVisitDetails"));
const HomeCareRecurring = lazy(() => import("./HomeCareRecurring"));

export default function HomeCareWorkspace({ role, organization }: { role: Role; organization?: OrganizationSummary }) {
  const params = new URL(useLocation(), window.location.origin).searchParams;
  const selected = idFromQuery(params.get("visit"));
  const directService = idFromQuery(params.get("service") ?? params.get("service_id"));
  const [requesting, setRequesting] = useState(false);
  const [state, setState] = useState("");
  const [page, setPage] = useState(1);
  const [plans, setPlans] = useState(params.has("plans"));
  const [message, setMessage] = useState("");
  const home = workspacePath(role, "home-care", organization?.id);
  const open = (id: number) => navigate(home + (home.includes("?") ? "&" : "?") + "visit=" + id);
  const coordinator = role === "ORGANIZATION_ADMIN" || role === "RECEPTIONIST";
  const filters = new URLSearchParams({ page: String(page), ...(state ? { state } : {}),
    ...(organization ? { organization_id: String(organization.id) } : {}) });
  const visits = useProtectedResource<{ visits: HomeVisit[]; has_more: boolean }>(visitsPath + "?" + filters);
  const showRequest = role === "PATIENT" && (requesting || directService) && !selected;

  function closeRequest() { setRequesting(false); navigate(home); }

  return <div className="clinical clinical-stack">
    <ClinicalHeader title={coordinator ? "Home Care dispatch" : "Home Care"} description={organization?.name}
      actions={role === "PATIENT" && !showRequest && !selected && <Button onClick={() => { setPlans(false); setRequesting(true); }}>Request Home Care</Button>} />
    <WorkspaceToast message={message} onDismiss={() => setMessage("")} />
    {selected ? <HomeCareVisitDetails key={selected} id={selected} role={role} organization={organization}
      onClose={() => { navigate(home); visits.reload(); }} onUpdated={text => { setMessage(text); visits.reload(); }} />
      : showRequest ? <HomeCareRequest key={directService ?? "new"} initialService={directService} onCancel={closeRequest}
        onSaved={visit => { setRequesting(false); setMessage("Home Care request submitted."); visits.reload(); open(visit.id); }} />
        : <>
          <div className="clinical-actions">
            <Button variant="outline" aria-pressed={!plans} onClick={() => setPlans(false)}>Visits and requests</Button>
            <Button variant="outline" aria-pressed={plans} onClick={() => setPlans(true)}>Recurring care plans</Button>
            {role === "PATIENT" && <ClinicalLink href="/home-care" secondary>Browse services</ClinicalLink>}
          </div>
          {plans ? <HomeCareRecurring role={role} organizationId={organization?.id} onOpenVisit={open} />
            : <Panel title={coordinator ? "Organization visits and requests" : "Visits and requests"} icon={House}>
              <div className="clinical-filter">
                <label>Visit status<select className="ds-control" value={state} onChange={event => { setState(event.target.value); setPage(1); }}>
                  <option value="">All visit states</option>{Object.entries(stateLabels).map(([value, label]) =>
                    <option key={value} value={value}>{label}</option>)}
                </select></label>
                <Button variant="outline" onClick={visits.reload}>Refresh visits</Button>
              </div>
              <ClinicalResult {...visits} label="Loading Home Care visits…">
                {visits.data?.visits.length ? <ul className="clinical-list clinical-cards">{visits.data.visits.map(visit => <li
                  key={visit.id} className="ds-card clinical-item">
                  <div className="clinical-titlebar"><h3>{visit.service_name}</h3><Badge status={stateLabels[visit.state] ?? visit.state} /></div>
                  <p>{visit.organization_name} · {visit.locality}</p>
                  {role !== "PATIENT" && visit.patient_name && <p>{visit.patient_name}</p>}
                  <p>{visit.assignment && visit.assignment.status === "CONFIRMED" ? "Confirmed" : "Preferred"} ·{" "}
                    {visitStamp(visit.assignment?.starts_at ?? visit.preferred_start, visit.timezone)}</p>
                  <div><Button variant="outline" onClick={() => open(visit.id)}>Open visit</Button></div>
                </li>)}</ul> : <ClinicalEmpty title="No Home Care visits match this view" />}
                <div className="clinical-actions">
                  {page > 1 && <Button variant="outline" onClick={() => setPage(page - 1)}>Previous page</Button>}
                  {visits.data?.has_more && <Button variant="outline" onClick={() => setPage(page + 1)}>Next page</Button>}
                </div>
              </ClinicalResult>
            </Panel>}
        </>}
  </div>;
}
