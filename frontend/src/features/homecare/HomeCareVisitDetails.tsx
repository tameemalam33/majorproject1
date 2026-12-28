import { lazy, useState, type FormEvent } from "react";
import { Calendar, ClipboardList, House } from "lucide-react";
import { workspacePath, type Role } from "../../app/routes";
import type { OrganizationSummary } from "../../app/useAccount";
import { Button, Dialog } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { Badge, ClinicalEmpty, ClinicalLink, ClinicalResult, FactGrid, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import type { ClinicalNote, Draft } from "../clinical/encounterData";
import { facilityInstant, localVisitTime, stateLabels, visitStamp, visitsPath, type HomeVisit } from "./homeCareData";
import HomeCarePricing from "./HomeCarePricing";

const HomeCareClinical = lazy(() => import("./HomeCareClinical"));
const HomeCareRecurring = lazy(() => import("./HomeCareRecurring"));

type ClinicalResultData = { draft: Draft; note: ClinicalNote; status: string };
type VisitMutation = { visit: HomeVisit; clinical_result?: ClinicalResultData };
const actionLabels: Record<string, string> = {
  CLAIM: "Start assessment", CLARIFY: "Request clarification", RESPOND: "Send clarification", APPROVE: "Approve Home Care",
  REJECT: "Reject Home Care", PROPOSE: "Propose professional", ACCEPT: "Accept assignment", DECLINE: "Decline assignment",
  CONFIRM: "Confirm visit and charges", REJECT_PROPOSAL: "Decline proposal", EN_ROUTE: "Mark en route", ARRIVE: "Mark arrived",
  START: "Verify identity and start care", COMPLETE: "Complete Home Care visit", CANCEL: "Cancel visit",
  MISS: "Mark missed", UNAVAILABLE: "Report unavailable", RETURN_FOR_ASSESSMENT: "Return for assessment",
};
const proposalActions = new Set(["ACCEPT", "DECLINE", "CONFIRM", "REJECT_PROPOSAL"]);

export default function HomeCareVisitDetails({ id, role, organization, onClose, onUpdated }: {
  id: number; role: Role; organization?: OrganizationSummary; onClose: () => void; onUpdated: (text: string) => void;
}) {
  const path = visitsPath + id + "/" + (organization ? "?organization_id=" + organization.id : "");
  const query = useProtectedResource<{ visit: HomeVisit }>(path);
  const [latest, setLatest] = useState<HomeVisit>();
  const [selectedAction, setSelectedAction] = useState("");
  const [showPlans, setShowPlans] = useState(false);
  const mutation = useClinicalAction();
  const visit = latest ?? query.data?.visit;

  async function change(action: string, fields: Record<string, unknown>, signal: AbortSignal) {
    if (!visit) throw new Error("Refresh Home Care before continuing.");
    const response = await protectedRequest<VisitMutation>(path, {
      signal, method: "PATCH", body: JSON.stringify({ action, version: visit.version, ...fields }),
    });
    if (response.visit?.id !== visit.id || response.visit.organization_id !== visit.organization_id ||
        response.visit.version <= visit.version) throw new Error("The visit update could not be verified.");
    signal.throwIfAborted();
    setLatest(response.visit);
    onUpdated("Home Care visit updated.");
    return response.clinical_result;
  }

  function refresh() { setLatest(undefined); query.reload(); mutation.setError(""); }

  function apply(fields: Record<string, unknown>) {
    void mutation.run(signal => change(selectedAction, fields, signal), () => setSelectedAction(""));
  }

  return <div className="clinical-stack">
    <div className="clinical-actions"><Button variant="outline" onClick={onClose}>Back to Home Care</Button>
      <Button variant="ghost" onClick={refresh}>Refresh visit</Button></div>
    <ClinicalResult {...query} label="Loading Home Care visit…">
      {visit && <>
        <Panel title={visit.service_name} icon={House}>
          <Badge status={stateLabels[visit.state] ?? visit.state} />
          <FactGrid values={[
            ["Organization", visit.organization_name], ["Patient", visit.patient_name],
            ["Coverage", `${visit.locality} · ${visit.postal_code}`],
            ["Preferred visit", visitStamp(visit.preferred_start, visit.timezone)], ["Visit address", visit.address],
            ["Contact phone", visit.contact_phone], ["Reason for requesting care", visit.reason],
            ["Care instructions", visit.clinical_instructions], ["Clinical assessment", visit.assessment_notes],
          ]} />
          {visit.identity_code && <div className="clinical-encounter">
            <strong>Visit verification code</strong><p>{visit.identity_code}</p>
            <p>Give this code to the confirmed professional when they arrive and you have checked their identity.</p>
          </div>}
          <div className="clinical-actions">{visit.allowed_actions.filter(action =>
            !!actionLabels[action] && !(action === "COMPLETE" && role === "DOCTOR"),
          ).map(action => <Button key={action} variant={action === "CANCEL" ? "destructive" : "outline"}
            onClick={() => { mutation.setError(""); setSelectedAction(action); }}>
            {action === "PROPOSE" && visit.assignment ? "Replace current proposal" : actionLabels[action]}
          </Button>)}</div>
        </Panel>
        {(visit.assignment || visit.estimate) && <Panel title={visit.final_charges ? "Final charge summary" : "Visit schedule and charges"} icon={Calendar}>
          {visit.assignment && <FactGrid values={[
            ["Professional", visit.assignment.professional_name],
            ["Visit starts", visitStamp(visit.assignment.starts_at, visit.assignment.timezone)],
            ["Visit ends", visitStamp(visit.assignment.ends_at, visit.assignment.timezone)],
            ["Time zone", visit.assignment.timezone],
            ["Proposal expires", ["AWAITING_PROFESSIONAL", "AWAITING_PATIENT"].includes(visit.state) ?
              visitStamp(visit.assignment.expires_at, visit.assignment.timezone) : undefined],
          ]} />}
          {(visit.final_charges ?? visit.estimate) && <HomeCarePricing estimate={(visit.final_charges ?? visit.estimate)!} />}
          {visit.assignment_history && visit.assignment_history.length > 1 && <details><summary>Assignment history</summary>
            <ul className="clinical-list clinical-history">{visit.assignment_history.map(row => <li key={row.id}>
              <strong>{row.professional_name}</strong> · {row.status.toLowerCase()} · {visitStamp(row.starts_at, row.timezone)}
            </li>)}</ul>
          </details>}
        </Panel>}
        {!!visit.clarifications?.length && <Panel title="Clarification" icon={ClipboardList}>
          <ul className="clinical-list clinical-history">{visit.clarifications.map((row, index) => <li key={row.id ?? index}>
            <p className="clinical-observations">{row.message}</p><small>{visitStamp(row.created_at, visit.timezone)}</small>
          </li>)}</ul>
        </Panel>}
        {(visit.state === "COMPLETED" || (visit.state === "IN_PROGRESS" && role !== "PATIENT")) &&
          (role === "DOCTOR" || role === "NURSE" || role === "PATIENT") &&
          <HomeCareClinical visit={visit} role={role} organization={organization}
            complete={async (draftVersion, signal) => {
              const result = await change("COMPLETE", { draft_version: draftVersion }, signal);
              if (!result) throw new Error("Reload Home Care to verify the completed visit.");
              return result;
            }} />}
        {role === "PATIENT" && visit.state === "COMPLETED" && <div className="clinical-actions">
          <ClinicalLink href={workspacePath("PATIENT", "records")} secondary>Open medical records</ClinicalLink>
          <ClinicalLink href={workspacePath("PATIENT", "feedback")} secondary>Leave feedback or submit a complaint</ClinicalLink>
        </div>}
        {role === "DOCTOR" && organization && visit.assessment_by_me && visit.authorization_until && <div className="clinical-stack">
          <div><Button variant="outline" aria-expanded={showPlans} onClick={() => setShowPlans(value => !value)}>
            {showPlans ? "Hide recurring care" : "Manage recurring care"}
          </Button></div>
          {showPlans && <HomeCareRecurring role={role} organizationId={organization.id} sourceVisitId={visit.id} />}
        </div>}
        {selectedAction && <VisitAction key={selectedAction} visit={visit} name={selectedAction} busy={mutation.busy} error={mutation.error}
          onClose={() => setSelectedAction("")} onSubmit={apply} />}
      </>}
    </ClinicalResult>
  </div>;
}

function VisitAction({ visit, name, busy, error, onClose, onSubmit }: {
  visit: HomeVisit; name: string; busy: boolean; error: string; onClose: () => void; onSubmit: (fields: Record<string, unknown>) => void;
}) {
  const [localError, setLocalError] = useState("");
  const base = visitsPath + visit.id + "/";
  const proposal = visit.assignment;
  const assessment = name === "APPROVE" || name === "REJECT";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (key: string) => String(form.get(key) ?? "").trim();
    if (proposalActions.has(name) && proposal) onSubmit({ proposal_id: proposal.id });
    else if (name === "START") onSubmit({ identity_code: read("identity_code") });
    else if (name === "CLARIFY" || name === "RESPOND") onSubmit({ message: read("message") });
    else if (assessment) {
      const medication = Number(read("medication_order_id")) || undefined;
      onSubmit({ assessment_notes: read("assessment_notes"), clinical_instructions: read("clinical_instructions"),
        ...(name === "APPROVE" ? { medication_order_id: medication, authorization_until: read("authorization_until") || undefined } : {}) });
    } else onSubmit({});
  }

  return <Dialog title={actionLabels[name]} busy={busy} onDismiss={onClose}>
    {name === "PROPOSE" ? <AssignmentForm visit={visit} path={base} busy={busy} error={error} onClose={onClose} onSubmit={onSubmit} />
      : <form className="ds-dialog-form" onSubmit={submit}>
        <p>{visit.service_name} · {visit.organization_name}</p>
        {proposal && proposalActions.has(name) && <>
          <p>{proposal.professional_name} · {visitStamp(proposal.starts_at, proposal.timezone)} · {proposal.timezone}</p>
          <HomeCarePricing estimate={proposal.estimate} />
          {name === "CONFIRM" && <label className="clinical-checkbox"><input type="checkbox" required />I confirm the professional, visit time and charges shown above.</label>}
        </>}
        {name === "START" && <>
          <p>Check the patient’s identity and ask them for the code shown in their Home Care visit.</p>
          <label>Patient verification code<input className="ds-control" name="identity_code" required
            inputMode="numeric" autoComplete="one-time-code" maxLength={6} pattern="[0-9]{6}" /></label>
        </>}
        {(name === "CLARIFY" || name === "RESPOND") &&
          <label>{name === "CLARIFY" ? "Question for the patient" : "Your response"}<textarea className="ds-control" name="message" required maxLength={4000} rows={4} /></label>}
        {assessment && <>
          <label>Clinical assessment<textarea className="ds-control" rows={4} name="assessment_notes" required maxLength={6000} /></label>
          <label>{name === "REJECT" ? "Instructions to the patient" : "Authorized care instructions"}
            <textarea className="ds-control" rows={3} name="clinical_instructions" required maxLength={4000} /></label>
          {name === "APPROVE" && visit.professional_role === "NURSE" && <OrderChoice path={base} required={!!visit.requires_medication_order} />}
          {name === "APPROVE" && visit.recurring_requested && <label>Clinical authorization ends (optional)
            <input className="ds-control" type="date" name="authorization_until" /></label>}
        </>}
        {name === "CANCEL" && <p>This releases any reserved professional time.</p>}
        <Feedback error={localError || error} />
        <div className="ds-dialog-actions">
          <Button variant="outline" disabled={busy} onClick={() => { setLocalError(""); onClose(); }}>Close</Button>
          <Button type="submit" busy={busy} variant={name === "CANCEL" ? "destructive" : "primary"}>{actionLabels[name]}</Button>
        </div>
      </form>}
  </Dialog>;
}

function AssignmentForm({ visit, path, busy, error, onClose, onSubmit }: {
  visit: HomeVisit; path: string; busy: boolean; error: string; onClose: () => void; onSubmit: (fields: Record<string, unknown>) => void;
}) {
  const [local, setLocal] = useState(localVisitTime(visit.assignment?.starts_at ?? visit.preferred_start, visit.timezone));
  const [instant, setInstant] = useState("");
  const [professional, setProfessional] = useState("");
  const action = useClinicalAction();
  const [options, setOptions] = useState<{ id: number; name: string }[]>();

  function find() {
    let selected: string;
    try { selected = facilityInstant(local, visit.timezone); }
    catch (failure) { action.setError((failure as Error).message); return; }
    setOptions(undefined); setProfessional("");
    void action.run(signal => protectedRequest<{ candidates: { id: number; name: string }[] }>(
      path + "candidates/?" + new URLSearchParams({ starts_at: selected }), { signal },
    ), result => { setInstant(selected); setOptions(result.candidates); });
  }

  return <form className="ds-dialog-form" onSubmit={event => {
    event.preventDefault();
    if (professional && instant) onSubmit({ professional_id: Number(professional), starts_at: instant });
  }}>
    <label>Proposed date and time ({visit.timezone})<input className="ds-control" type="datetime-local" required value={local}
      disabled={busy || action.busy} onChange={event => { setLocal(event.target.value); setProfessional(""); setOptions(undefined); }} /></label>
    <div><Button variant="outline" onClick={find} busy={action.busy} disabled={busy || !local}>Find eligible professionals</Button></div>
    {options?.length ? <label>Eligible professional<select className="ds-control" required value={professional}
      onChange={event => setProfessional(event.target.value)}>
      <option value="">Choose a professional</option>{options.map(row => <option value={row.id} key={row.id}>{row.name}</option>)}
    </select></label> : options && <ClinicalEmpty title="No eligible professionals are available at this time" />}
    {visit.assignment && <p>A replacement requires acceptance by the new professional and confirmation by the patient.</p>}
    <Feedback error={action.error || error} />
    <div className="ds-dialog-actions"><Button variant="outline" disabled={busy} onClick={onClose}>Close</Button>
      <Button type="submit" busy={busy} disabled={!professional}>Send proposal</Button></div>
  </form>;
}

function OrderChoice({ path, required }: { path: string; required: boolean }) {
  const query = useProtectedResource<{ orders: { id: number; medicine_name: string; dose: string; route: string }[] }>(path + "assessment-orders/");
  return <ClinicalResult {...query} label="Loading eligible medication orders…">
    <label>Authorized medication order{required ? "" : " (optional)"}<select className="ds-control" name="medication_order_id" required={required} defaultValue="">
      <option value="">Choose an existing order</option>{query.data?.orders.map(row => <option value={row.id} key={row.id}>
        {row.medicine_name} · {row.dose} · {row.route}
      </option>)}
    </select></label>
  </ClinicalResult>;
}
