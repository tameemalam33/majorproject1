import { lazy, useState, type FormEvent } from "react";
import { ClipboardCheck, HeartPulse, MessageSquareWarning, Pill } from "lucide-react";
import type { OrganizationSummary } from "../../app/useAccount";
import { Button, Dialog } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { Badge, ClinicalEmpty, ClinicalResult, FactGrid, Feedback, Panel, useClinicalAction, VitalHistory } from "../clinical/ClinicalUI";
import type { CareTask, TaskStatus, Vitals } from "../clinical/clinicalData";
import type { MedicationOrder, MedicationStatus } from "../clinical/encounterData";
import type { ConsultationResult } from "../doctors/ConsultationDraft";
import type { CarePatient, Encounter } from "../doctors/DoctorPeople";
import { visitStamp, visitsPath, type HomeVisit } from "./homeCareData";

const ConnectedEncounter = lazy(() => import("../doctors/ConnectedEncounter"));
const NurseTaskDetail = lazy(() => import("../nurse/NurseTaskDetail"));
const outcomeLabels: Record<MedicationStatus, string> = {
  ADMINISTERED: "Administered", NOT_GIVEN: "Not given", REFUSED: "Refused", HELD: "Held",
};
type Escalation = {
  id: number; reason: string; observations: string; response_type: string; response: string;
  created_at: string; responded_at: string | null; can_respond: boolean;
};
type ClinicalVisit = {
  appointment_id: number; patient_id: number; patient_age: number; patient_gender: string;
  appointment_date: string; start_time: string; doctor_name: string; can_consult: boolean;
  nursing_task: null | { id: number; status: TaskStatus; notes: string; instructions: string; vitals: Record<string, unknown>; recorded_by: string };
  medication: MedicationOrder | null; escalations: Escalation[];
};

export default function HomeCareClinical({ visit, role, organization, complete }: {
  visit: HomeVisit; role: "PATIENT" | "DOCTOR" | "NURSE"; organization?: OrganizationSummary;
  complete: (draftVersion: number, signal: AbortSignal) => Promise<ConsultationResult>;
}) {
  const path = visitsPath + visit.id + "/";
  const query = useProtectedResource<ClinicalVisit>(path + "clinical/");
  return <ClinicalResult {...query} label="Loading authorized visit records…">
    {query.data && <VisitClinicalPanels visit={visit} role={role} organization={organization}
      complete={complete} data={query.data} path={path} refresh={query.reload} />}
  </ClinicalResult>;
}

function VisitClinicalPanels({ visit, role, organization, complete, data, path, refresh }: {
  visit: HomeVisit; role: "PATIENT" | "DOCTOR" | "NURSE"; organization?: OrganizationSummary;
  complete: (draftVersion: number, signal: AbortSignal) => Promise<ConsultationResult>;
  data: ClinicalVisit; path: string; refresh: () => void;
}) {
  const active = visit.state === "IN_PROGRESS";
  const [taskChanges, setTaskChanges] = useState<Partial<CareTask>>({});
  const patientName = visit.patient_name ?? "";
  const encounter: Encounter = {
    id: data.appointment_id, date: data.appointment_date, time: data.start_time, status: active ? "CONFIRMED" : "COMPLETED",
    reason: visit.reason ?? visit.service_name, organization_id: visit.organization_id, organization_name: visit.organization_name,
  };
  const patient: CarePatient = {
    patient_id: data.patient_id, name: patientName, age: data.patient_age, gender: data.patient_gender,
    phone: visit.contact_phone ?? "", last_visit_date: data.appointment_date, appointments: [encounter],
  };
  const task: CareTask | undefined = data.nursing_task ? {
    ...data.nursing_task, patient_id: data.patient_id, patient_name: patientName,
    organization_id: visit.organization_id, organization_name: visit.organization_name, appointment_id: data.appointment_id,
    appointment_date: data.appointment_date, appointment_time: data.start_time, doctor_name: data.doctor_name,
    department_name: "", task_description: "Authorized Home Care", ...taskChanges,
  } : undefined;

  return <div className="clinical-stack">
    {role === "DOCTOR" && data.can_consult && organization && <ConnectedEncounter patient={patient}
      appointment={encounter} organization={organization} managedCompletion={complete} />}
    {role === "NURSE" && active && task && organization &&
      <NurseTaskDetail task={task} organization={organization} openVitals={false} managed
        onTaskUpdated={updates => setTaskChanges(value => ({ ...value, ...updates }))} />}
    {role === "PATIENT" && <CompletedVisitRecords data={data} visit={visit} />}
    {data.nursing_task && !(role === "NURSE" && active) && <Panel title="Nursing observations" icon={ClipboardCheck}>
      <FactGrid values={[["Recorded by", data.nursing_task.recorded_by], ["Care task", data.nursing_task.status]]} />
      <p className="clinical-observations">{data.nursing_task.notes}</p>
    </Panel>}
    {data.medication && <HomeMedication path={path} order={data.medication} timezone={visit.timezone}
      canRecord={role === "NURSE" && active} />}
    {role !== "PATIENT" && <Escalations path={path} rows={data.escalations}
      canRaise={role === "NURSE" && active} refresh={refresh} />}
  </div>;
}

function CompletedVisitRecords({ data, visit }: { data: ClinicalVisit; visit: HomeVisit }) {
  const query = useProtectedResource<{ vitals: Vitals[] }>("/vitals/?appointment_id=" + data.appointment_id);
  return <Panel title="Recorded visit measurements" icon={HeartPulse}>
    <p>{visit.organization_name} · {visit.assignment?.professional_name ?? data.doctor_name}</p>
    <ClinicalResult {...query} label="Loading visit measurements…"><VitalHistory readings={query.data?.vitals ?? []} /></ClinicalResult>
  </Panel>;
}

function HomeMedication({ path, order, timezone, canRecord }: {
  path: string; order: MedicationOrder; timezone: string; canRecord: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<MedicationStatus>("ADMINISTERED");
  const [saved, setSaved] = useState(order.administration);
  const action = useClinicalAction();
  const browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const raw = String(data.get("administered_at") ?? "");
    const timestamp = new Date(raw);
    if (status === "ADMINISTERED" && !Number.isFinite(timestamp.getTime())) {
      action.setError("Enter the actual administration time."); return;
    }
    void action.run(signal => protectedRequest<{ administration: NonNullable<MedicationOrder["administration"]> }>(path + "administration/", {
      signal, method: "POST", body: JSON.stringify({
        status, ...(status === "ADMINISTERED" ? { administered_at: timestamp.toISOString() } : {}),
        observations: data.get("observations"),
      }),
    }), response => {
      if (!response.administration?.id) { action.setError("The administration outcome could not be verified."); return; }
      setSaved(response.administration); setOpen(false);
    });
  }

  return <Panel title="Authorized medication order" icon={Pill}>
    <FactGrid values={[
      ["Medicine", order.medicine_name], ["Authorized dose", order.dose], ["Route", order.route],
      ["Scheduled", order.scheduled_at && visitStamp(order.scheduled_at, timezone)],
      ["Outcome", saved && outcomeLabels[saved.status]],
      ["Administration time", saved?.administered_at && visitStamp(saved.administered_at, timezone)],
      ["Recorded by", saved?.recorded_by_name], ["Notes", saved?.observations],
    ]} />
    {canRecord && !saved && <Button variant="outline" onClick={() => { action.setError(""); setOpen(true); }}>Record medication outcome</Button>}
    {open && <Dialog title="Record medication outcome" busy={action.busy} onDismiss={() => setOpen(false)}>
      <form className="ds-dialog-form" onSubmit={submit}>
        <p>{order.medicine_name} · {order.dose} · {order.route}</p>
        <label>Outcome<select className="ds-control" value={status} onChange={event => setStatus(event.target.value as MedicationStatus)}>
          {Object.entries(outcomeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></label>
        {status === "ADMINISTERED" && <label>Actual administration time ({browserZone})
          <input type="datetime-local" name="administered_at" className="ds-control" required step={1} /></label>}
        <label>Observations (optional)<textarea className="ds-control" name="observations" rows={3} maxLength={4000} /></label>
        <Feedback error={action.error} />
        <div className="ds-dialog-actions"><Button variant="outline" onClick={() => setOpen(false)} disabled={action.busy}>Close</Button>
          <Button type="submit" busy={action.busy}>Save outcome</Button></div>
      </form>
    </Dialog>}
  </Panel>;
}

function Escalations({ path, rows, canRaise, refresh }: { path: string; rows: Escalation[]; canRaise: boolean; refresh: () => void }) {
  const [open, setOpen] = useState<Escalation | "new">();
  const action = useClinicalAction();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!open) return;
    const raising = open === "new";
    const form = new FormData(event.currentTarget);
    void action.run(signal => protectedRequest<{ escalation: Escalation }>(path + "escalations/" + (raising ? "" : open.id + "/"), {
      signal, method: raising ? "POST" : "PATCH", body: JSON.stringify(Object.fromEntries(form)),
    }), result => {
      if (!result.escalation?.id) { action.setError("The escalation update could not be verified."); return; }
      setOpen(undefined); refresh();
    });
  }

  return <Panel title="Clinical escalation" icon={MessageSquareWarning}
    action={canRaise && <Button variant="outline" onClick={() => { action.setError(""); setOpen("new"); }}>Escalate clinical concern</Button>}>
    {rows.length ? <ul className="clinical-list clinical-history">{rows.map(row => <li key={row.id}>
      <div className="clinical-titlebar"><strong>{row.reason}</strong><Badge status={row.responded_at ? "Answered" : "Awaiting response"} /></div>
      <p className="clinical-observations">{row.observations}</p>
      {row.responded_at && <p className="clinical-observations">{row.response}</p>}
      {row.can_respond && <Button variant="outline" onClick={() => { action.setError(""); setOpen(row); }}>Respond to escalation</Button>}
    </li>)}</ul> : <ClinicalEmpty title="No escalations recorded" />}
    {open && <Dialog title={open === "new" ? "Escalate clinical concern" : "Respond to clinical escalation"} busy={action.busy} onDismiss={() => setOpen(undefined)}>
      <form className="ds-dialog-form" onSubmit={submit}>
        {open === "new" ? <>
          <p>For an emergency, contact local emergency services immediately.</p>
          <label>Reason for escalation<textarea className="ds-control" name="reason" required maxLength={1500} rows={3} /></label>
          <label>Observations (optional)<textarea className="ds-control" name="observations" maxLength={4000} rows={3} /></label>
        </> : <>
          <p>{open.reason}</p>
          <label>Response type<select className="ds-control" name="response_type" required defaultValue="">
            <option value="">Choose</option><option value="INSTRUCTIONS">Clinical instructions</option>
            <option value="FACILITY_REFERRAL">Recommend facility care</option><option value="FOLLOW_UP">Recommend additional consultation</option>
          </select></label>
          <label>Clinical response<textarea className="ds-control" name="response" required maxLength={4000} rows={4} /></label>
        </>}
        <Feedback error={action.error} />
        <div className="ds-dialog-actions"><Button variant="outline" onClick={() => setOpen(undefined)} disabled={action.busy}>Close</Button>
          <Button type="submit" busy={action.busy}>Send to care team</Button></div>
      </form>
    </Dialog>}
  </Panel>;
}
