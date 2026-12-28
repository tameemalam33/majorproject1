import { CalendarClock } from "lucide-react";
import { useState, type FormEvent } from "react";
import type { Role } from "../../app/routes";
import { Button, Dialog, WorkspaceToast } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { Badge, ClinicalEmpty, ClinicalResult, FactGrid, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import { displayDate } from "../patient/patientData";

const url = "/home-care/plans/";
const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const actions = { CONFIRM: "Confirm recurring plan", PAUSE: "Pause plan", RESUME: "Resume plan", CANCEL: "Cancel plan" };
type Action = keyof typeof actions;
type Occurrence = { id: number; preferred_start: string; status: string; visit_id: number | null; visit_state: string | null; block_reason: string };
type Estimate = { currency: string; service_fee: string; professional_fee: string; travel_fee: string; additional_fee: string; total: string };
type Plan = {
  id: number; version: number; status: string; service_name: string; organization_name: string;
  source_visit_id: number; start_date: string; end_date: string; timezone: string; weekdays: number[];
  visit_times: string[]; estimate: Estimate; occurrences: Occurrence[];
};
const blocked: Record<string, string> = {
  CLINICAL_REVIEW: "Clinical review required", NO_AVAILABLE_STAFF: "No eligible staff for preferred time",
  ESTIMATE_CHANGED: "Estimate changed", SERVICE_UNAVAILABLE: "Service currently unavailable",
};

function permitted(status: string, role: Role): Action[] {
  if (role !== "PATIENT" && role !== "DOCTOR") return [];
  if (status === "PROPOSED") return role === "PATIENT" ? ["CONFIRM", "CANCEL"] : ["CANCEL"];
  if (status === "ACTIVE") return ["PAUSE", "CANCEL"];
  if (status === "PAUSED") return role === "PATIENT" ? ["RESUME", "CANCEL"] : ["CANCEL"];
  return [];
}

export default function HomeCareRecurring({ role, organizationId, sourceVisitId, onOpenVisit }: {
  role: Role; organizationId?: number; sourceVisitId?: number; onOpenVisit?: (visitId: number) => void;
}) {
  const [proposal, setProposal] = useState(false);
  const [view, setView] = useState<Plan>();
  const [decision, setDecision] = useState<{ plan: Plan; action: Action }>();
  const [message, setMessage] = useState("");
  const [pages, setPages] = useState<number[]>([]);
  const action = useClinicalAction();
  const params = new URLSearchParams();
  if (organizationId) params.set("organization_id", String(organizationId));
  if (pages.length) params.set("before", String(pages[pages.length - 1]));
  const path = url + "?" + params;
  const query = useProtectedResource<{ plans: Plan[]; has_more: boolean }>(path);

  function change() {
    if (!decision) return;
    void action.run(signal => protectedRequest<{ plan: Plan }>(url + decision.plan.id + "/", {
      signal, method: "PATCH", body: JSON.stringify({ action: decision.action, version: decision.plan.version }),
    }), ({ plan }) => {
      if (plan.id !== decision.plan.id || plan.version <= decision.plan.version) {
        action.setError("The recurring plan change could not be verified.");
        return;
      }
      setDecision(undefined);
      setMessage("Recurring plan updated.");
      query.reload();
    });
  }

  return <Panel title="Recurring Home Care" icon={CalendarClock}
    action={role === "DOCTOR" && !!sourceVisitId && <Button onClick={() => setProposal(true)}>Propose recurring plan</Button>}>
    <div className="clinical-stack">
      <ClinicalResult {...query} label="Loading recurring care…">
        {query.data?.plans.length ? <ul className="clinical-list clinical-history">{query.data.plans.map(plan => (
          <li key={plan.id} className="clinical-stack">
            <div className="clinical-titlebar"><strong>{plan.service_name}</strong><Badge status={plan.status} /></div>
            <PlanFacts plan={plan} />
            <div className="clinical-actions">
              <Button variant="ghost" onClick={() => setView(plan)}>View occurrences</Button>
              {permitted(plan.status, role).map(option => <Button key={option} variant={option === "CONFIRM" ? "primary" : "outline"}
                onClick={() => { action.setError(""); setDecision({ plan, action: option }); }}>{actions[option]}</Button>)}
            </div>
          </li>
        ))}</ul> : <ClinicalEmpty title="No recurring plans" />}
        <div className="clinical-actions">
          {pages.length > 0 && <Button variant="outline" onClick={() => setPages(values => values.slice(0, -1))}>Previous page</Button>}
          {query.data?.has_more && <Button variant="outline" onClick={() => {
            const last = query.data?.plans.at(-1);
            if (last) setPages(values => [...values, last.id]);
          }}>Next page</Button>}
        </div>
      </ClinicalResult>
    </div>
    {proposal && sourceVisitId && <Proposal sourceVisitId={sourceVisitId} path={path} onClose={() => setProposal(false)}
      onSaved={() => { setProposal(false); setPages([]); query.reload(); setMessage("Plan proposed for patient confirmation."); }} />}
    {view && <OccurrenceDialog plan={view} onClose={() => setView(undefined)} onOpenVisit={onOpenVisit} />}
    {decision && <Dialog title={actions[decision.action]} busy={action.busy} onDismiss={() => setDecision(undefined)}>
      <div className="clinical-stack">
        <PlanFacts plan={decision.plan} />
        {decision.action === "CONFIRM" || decision.action === "RESUME"
          ? <p>Each visit still needs professional acceptance and your confirmation of the visit and charges.</p>
          : <p>Future requests from this plan will stop. Existing visits can be managed separately.</p>}
        <Feedback error={action.error} />
        <div className="ds-dialog-actions">
          <Button variant="outline" disabled={action.busy} onClick={() => setDecision(undefined)}>Back</Button>
          <Button busy={action.busy} variant={decision.action === "CANCEL" ? "destructive" : "primary"} onClick={change}>
            {actions[decision.action]}
          </Button>
        </div>
      </div>
    </Dialog>}
    <WorkspaceToast message={message} onDismiss={() => setMessage("")} />
  </Panel>;
}

function PlanFacts({ plan }: { plan: Plan }) {
  const estimate = plan.estimate;
  return <FactGrid values={[
    ["Organization", plan.organization_name], ["Treatment dates", displayDate(plan.start_date) + " to " + displayDate(plan.end_date)],
    ["Preferred days", plan.weekdays.map(day => days[day - 1]).join(", ")],
    ["Facility times", plan.visit_times.join(", ") + " · " + plan.timezone],
    ["Estimate per visit", estimate.currency + " " + estimate.total],
  ]} />;
}

function OccurrenceDialog({ plan, onClose, onOpenVisit }: { plan: Plan; onClose: () => void; onOpenVisit?: (id: number) => void }) {
  const query = useProtectedResource<{ plan: Plan }>(url + plan.id + "/");
  const zone = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: plan.timezone });
  return <Dialog title="Recurring visits" onDismiss={onClose}>
    <ClinicalResult {...query} label="Loading preferred visit times…">
      <div className="clinical-stack">
        <PlanFacts plan={plan} />
        <ul className="clinical-list clinical-history">{query.data?.plan.occurrences.map(row => (
          <li key={row.id} className="clinical-stack">
            <div className="clinical-titlebar"><strong>{zone.format(new Date(row.preferred_start))}</strong><Badge status={row.visit_state ?? row.status} /></div>
            {row.block_reason && <p>{blocked[row.block_reason] ?? "Awaiting availability"}</p>}
            {row.visit_id && onOpenVisit && <div><Button variant="outline" onClick={() => {
              if (row.visit_id) { onClose(); onOpenVisit(row.visit_id); }
            }}>View visit</Button></div>}
          </li>
        ))}</ul>
      </div>
    </ClinicalResult>
    <div className="ds-dialog-actions"><Button variant="outline" onClick={onClose}>Close</Button></div>
  </Dialog>;
}

function Proposal({ sourceVisitId, path, onClose, onSaved }: {
  sourceVisitId: number; path: string; onClose: () => void; onSaved: () => void;
}) {
  const [times, setTimes] = useState([""]);
  const action = useClinicalAction();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void action.run(signal => protectedRequest<{ plan: Plan }>(path, {
      signal, method: "POST", body: JSON.stringify({
        source_visit_id: sourceVisitId, start_date: fields.get("start_date"), end_date: fields.get("end_date"),
        weekdays: fields.getAll("day").map(Number), visit_times: times,
      }),
    }), ({ plan }) => plan.id ? onSaved() : action.setError("The recurring proposal could not be verified."));
  }

  return <Dialog title="Propose recurring Home Care" busy={action.busy} onDismiss={onClose}>
    <form className="ds-dialog-form" onSubmit={submit}>
      <p>Choose explicit days and times within the assessed treatment period.</p>
      <fieldset className="clinical-field-grid" disabled={action.busy}>
        <label>First visit date<input className="ds-control" type="date" name="start_date" required /></label>
        <label>Treatment end date<input className="ds-control" type="date" name="end_date" required /></label>
      </fieldset>
      <fieldset className="clinical-field-grid" disabled={action.busy}><legend>Preferred days</legend>
        {days.map((day, index) => <label className="clinical-checkbox" key={day}><input type="checkbox" name="day" value={index + 1} />{day}</label>)}
      </fieldset>
      <fieldset className="clinical-field-grid" disabled={action.busy}><legend>Preferred facility times</legend>
        {times.map((value, index) => <label key={index}>Time {index + 1}<input className="ds-control" type="time" value={value} required
          onChange={event => setTimes(existing => existing.map((old, position) => position === index ? event.target.value : old))} /></label>)}
        <div className="clinical-actions">
          <Button variant="outline" disabled={times.length >= 8} onClick={() => setTimes(existing => [...existing, ""])}>Add time</Button>
          {times.length > 1 && <Button variant="ghost" onClick={() => setTimes(existing => existing.slice(0, -1))}>Remove last time</Button>}
        </div>
      </fieldset>
      <Feedback error={action.error} />
      <div className="ds-dialog-actions">
        <Button variant="outline" onClick={onClose} disabled={action.busy}>Cancel</Button>
        <Button type="submit" busy={action.busy}>Send recurring proposal</Button>
      </div>
    </form>
  </Dialog>;
}
