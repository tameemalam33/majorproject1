import { useState, type FormEvent, type ReactNode } from "react";
import { ClipboardList, MapPin, ShieldCheck } from "lucide-react";
import type { OrganizationSummary } from "../../app/useAccount";
import { Button, Dialog, WorkspaceToast } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { Badge, ClinicalEmpty, ClinicalHeader, ClinicalResult, FactGrid, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import {
  charge, roleLabels, weekdays, type CatalogueOrganization, type CatalogueService, type CatalogueStaff, type CoverageArea, type Eligibility, type Hours,
} from "./catalogueData";
import "./homeCatalogue.css";

interface Catalogue {
  organization: CatalogueOrganization;
  services: CatalogueService[];
  coverage: CoverageArea[];
  staff: CatalogueStaff[];
  eligibility: Eligibility[];
}

type Editor = { type: "service"; value?: CatalogueService }
  | { type: "coverage"; value?: CoverageArea }
  | { type: "eligibility"; value?: Eligibility };

export default function HomeCareConfig({ organization }: { organization: OrganizationSummary }) {
  return <Configuration key={organization.id} organization={organization} />;
}

function Configuration({ organization }: { organization: OrganizationSummary }) {
  const base = `/organizations/${organization.id}/home-care/`;
  const resource = useProtectedResource<Catalogue>(base + "catalogue/");
  const [editor, setEditor] = useState<Editor>();
  const [notice, setNotice] = useState("");
  const data = resource.data;

  function saved(message: string) {
    setEditor(undefined);
    setNotice(message);
    resource.reload();
  }

  return <div className="clinical clinical-stack">
    <ClinicalHeader title="Home Care configuration" description={organization.name} />
    <ClinicalResult {...resource} label="Loading Home Care configuration…">
      {data && <>
        <Panel title="Service catalogue" icon={ClipboardList} action={<Button onClick={() => setEditor({ type: "service" })}>Add service</Button>}>
          {data.services.length ? <ul className="clinical-list clinical-cards">
            {data.services.map(service => <li className="ds-card clinical-item" key={service.id}>
              <div className="clinical-titlebar"><h3>{service.name}</h3><Badge status={service.is_active ? "Active" : "Inactive"} /></div>
              <p>{service.description}</p>
              <FactGrid values={[
                ["Professional role", roleLabels[service.professional_role]], ["Duration", `${service.duration_minutes} minutes`],
                ["Service fee", charge(service.service_fee, service.currency)], ["Professional fee", charge(service.professional_fee, service.currency)],
              ]} />
              <div><Button variant="outline" onClick={() => setEditor({ type: "service", value: service })}>Edit service</Button></div>
            </li>)}
          </ul> : <ClinicalEmpty title="No services configured" />}
        </Panel>
        <Panel title="Coverage and travel" icon={MapPin} action={<Button onClick={() => setEditor({ type: "coverage" })}>Add coverage area</Button>}>
          {data.coverage.length ? <ul className="clinical-list clinical-cards">
            {data.coverage.map(area => <li className="ds-card clinical-item" key={area.id}>
              <div className="clinical-titlebar"><h3>{area.locality}</h3><Badge status={area.is_active ? "Active" : "Inactive"} /></div>
              <FactGrid values={[
                ["Postal code", area.postal_code], ["Travel buffer", `${area.travel_buffer_minutes} minutes`],
                ["Travel fee", data.services[0] ? charge(area.travel_fee, data.services[0].currency) : area.travel_fee], ["Travel limitations", area.travel_notes],
              ]} />
              <div><Button variant="outline" onClick={() => setEditor({ type: "coverage", value: area })}>Edit coverage</Button></div>
            </li>)}
          </ul> : <ClinicalEmpty title="No coverage areas configured" />}
        </Panel>
        <Panel title="Professional eligibility" icon={ShieldCheck} action={<Button disabled={!data.services.length || !data.staff.length}
          onClick={() => setEditor({ type: "eligibility" })}>Approve a professional</Button>}>
          {data.eligibility.length ? <ul className="clinical-list clinical-history">
            {data.eligibility.map(entry => {
              const person = data.staff.find(member => member.id === entry.staff_id);
              const service = data.services.find(item => item.id === entry.service_id);
              return <li key={entry.id}>
                <div className="clinical-titlebar"><strong>{person?.name ?? "Staff member unavailable"}</strong>
                  <Badge status={entry.eligible ? "Eligible" : "Unavailable"} /></div>
                <p>{service?.name}</p>
                {entry.is_active && <Button variant="outline" onClick={() => setEditor({ type: "eligibility", value: entry })}>Withdraw approval</Button>}
              </li>;
            })}
          </ul> : <ClinicalEmpty title="No service approvals">Only verified members who meet a service’s requirements can be approved.</ClinicalEmpty>}
        </Panel>
      </>}
    </ClinicalResult>
    {editor && data && <CatalogueEditor key={editor.type + ":" + (editor.value?.id ?? "new")} editor={editor} base={base} data={data}
      onClose={() => setEditor(undefined)} onSaved={saved} />}
    <WorkspaceToast message={notice} onDismiss={() => setNotice("")} />
  </div>;
}

function CatalogueEditor({ editor, base, data, onClose, onSaved }: {
  editor: Editor; base: string; data: Catalogue; onClose: () => void; onSaved: (message: string) => void;
}) {
  const action = useClinicalAction();
  const [hours, setHours] = useState<Hours>(() => editor.type === "service" ? editor.value?.operating_hours ?? {} : {});
  const [serviceId, setServiceId] = useState("");
  const [staffId, setStaffId] = useState("");
  const service = data.services.find(item => item.id === Number(serviceId));
  const title = editor.type === "service" ? editor.value ? "Edit service" : "Add service"
    : editor.type === "coverage" ? editor.value ? "Edit coverage area" : "Add coverage area"
      : editor.value ? "Withdraw professional approval" : "Approve a professional";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const checked = (key: string) => form.get(key) === "on";
    const input = editor.type === "service" ? {
      ...Object.fromEntries(form), operating_hours: hours, recurring_eligible: checked("recurring_eligible"),
      requires_medication_order: checked("requires_medication_order"), is_active: checked("is_active"),
    } : editor.type === "coverage" ? { ...Object.fromEntries(form), is_active: checked("is_active") }
      : {
        service_id: editor.value?.service_id ?? Number(serviceId), staff_id: editor.value?.staff_id ?? Number(staffId),
        is_active: !editor.value, qualifications_confirmed: checked("qualifications_confirmed"),
      };
    if (editor.type === "service" && !Object.values(hours).some(windows => windows.length > 0)) {
      action.setError("Add at least one operating window.");
      return;
    }
    const path = editor.type === "service" ? "services/" : editor.type === "coverage" ? "coverage/" : "eligibility/";
    const item = editor.type !== "eligibility" && editor.value ? `${editor.value.id}/` : "";
    void action.run(
      signal => protectedRequest<{ service?: CatalogueService; coverage?: CoverageArea; eligibility?: Eligibility }>(base + path + item, {
        method: editor.value || editor.type === "eligibility" ? "PATCH" : "POST", body: JSON.stringify(input), signal,
      }),
      result => {
        if (!result[editor.type]?.id) {
          action.setError("The change could not be confirmed.");
          return;
        }
        onSaved(editor.type === "service" ? "Home Care service saved." : editor.type === "coverage" ? "Coverage area saved."
          : editor.value ? "Professional approval withdrawn." : "Professional approval saved.");
      },
    );
  }

  return <Dialog title={title} onDismiss={onClose} busy={action.busy}>
    <form className="clinical clinical-stack home-config-form" onSubmit={submit}>
      <fieldset className="clinical-stack" disabled={action.busy}>
        {editor.type === "service" ? <ServiceFields value={editor.value} hours={hours} setHours={setHours} data={data} />
          : editor.type === "coverage" ? <CoverageFields value={editor.value} currency={data.services[0]?.currency} />
            : editor.value ? <p>Withdrawing approval removes this professional from new assignments for the service.</p>
              : <>
                <label>Service<select className="ds-control" required value={serviceId} onChange={event => {
                  setServiceId(event.target.value); setStaffId("");
                }}><option value="">Select a service</option>
                  {data.services.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select></label>
                <label>Professional<select className="ds-control" required disabled={!service} value={staffId}
                  onChange={event => setStaffId(event.target.value)}><option value="">Select a verified professional</option>
                  {data.staff.filter(person => person.role === service?.professional_role).map(person =>
                    <option value={person.id} key={person.id}>{person.name} · {person.qualification}</option>)}
                </select></label>
                {service?.qualification_requirements && <p>Service requirements · {service.qualification_requirements}</p>}
                <Check name="qualifications_confirmed" required>I confirm that this professional meets the service requirements.</Check>
              </>}
      </fieldset>
      <Feedback error={action.error} />
      <div className="ds-dialog-actions">
        <Button variant="outline" onClick={onClose} disabled={action.busy}>Cancel</Button>
        <Button type="submit" busy={action.busy} variant={editor.type === "eligibility" && editor.value ? "destructive" : "primary"}>
          {editor.type === "service" ? "Save service" : editor.type === "coverage" ? "Save coverage" : editor.value ? "Withdraw approval" : "Save approval"}
        </Button>
      </div>
    </form>
  </Dialog>;
}

function Check({ name, value, required, children }: { name: string; value?: boolean; required?: boolean; children: ReactNode }) {
  return <label className="home-config-check"><input type="checkbox" name={name} defaultChecked={value} required={required} />{children}</label>;
}

function Amount({ name, value, children }: { name: string; value?: string; children: ReactNode }) {
  return <label>{children}<input className="ds-control" type="number" inputMode="decimal" required min="0" max="99999999.99"
    step="0.01" name={name} defaultValue={value ?? "0.00"} /></label>;
}

function ServiceFields({ value, hours, setHours, data }: {
  value?: CatalogueService; hours: Hours; setHours: (hours: Hours) => void; data: Catalogue;
}) {
  return <>
    <label>Service name<input className="ds-control" name="name" defaultValue={value?.name} required maxLength={140} /></label>
    <label>Description<textarea className="ds-control" name="description" rows={3} maxLength={3000} defaultValue={value?.description} required /></label>
    <div className="clinical-columns">
      <label>Professional role<select className="ds-control" name="professional_role" required defaultValue={value?.professional_role ?? ""}>
        <option value="">Select a role</option>{Object.entries(roleLabels).map(([role, label]) => <option value={role} key={role}>{label}</option>)}
      </select></label>
      <label>Duration (minutes)<input className="ds-control" name="duration_minutes" type="number" required min={10} max={720}
        defaultValue={value?.duration_minutes} /></label>
    </div>
    <label>Qualification requirements<input className="ds-control" name="qualification_requirements"
      maxLength={240} defaultValue={value?.qualification_requirements} /></label>
    <HoursEditor hours={hours} setHours={setHours} timezone={data.organization.timezone} />
    <div className="clinical-columns">
      <label>Currency code<input className="ds-control" name="currency" required pattern="[A-Z]{3}"
        maxLength={3} defaultValue={value?.currency ?? data.services[0]?.currency ?? "INR"} /></label>
      <Amount name="service_fee" value={value?.service_fee}>Service fee</Amount>
      <Amount name="professional_fee" value={value?.professional_fee}>Professional fee</Amount>
      <Amount name="additional_fee" value={value?.additional_fee}>Additional fee</Amount>
    </div>
    <label>Additional fee description<input className="ds-control" name="additional_fee_description"
      maxLength={140} defaultValue={value?.additional_fee_description} /></label>
    <Check name="recurring_eligible" value={value?.recurring_eligible}>Allow recurring care after clinical approval</Check>
    <Check name="requires_medication_order" value={value?.requires_medication_order}>Require a clinician-authorized medication order</Check>
    <Check name="is_active" value={value?.is_active}>Activate service</Check>
  </>;
}

function CoverageFields({ value, currency }: { value?: CoverageArea; currency?: string }) {
  return <>
    <label>Locality<input className="ds-control" name="locality" maxLength={120} defaultValue={value?.locality} required /></label>
    <label>Postal code<input className="ds-control" name="postal_code" maxLength={20} defaultValue={value?.postal_code} required /></label>
    <label>Travel buffer (minutes)<input className="ds-control" name="travel_buffer_minutes" required min={0} max={240} type="number"
      defaultValue={value?.travel_buffer_minutes} /></label>
    <Amount name="travel_fee" value={value?.travel_fee}>Travel fee{currency ? ` (${currency})` : " in Home Care currency"}</Amount>
    <label>Travel limitations<input className="ds-control" name="travel_notes" maxLength={240} defaultValue={value?.travel_notes} /></label>
    <Check name="is_active" value={value?.is_active}>Activate coverage area</Check>
  </>;
}

function HoursEditor({ hours, setHours, timezone }: { hours: Hours; setHours: (value: Hours) => void; timezone: string }) {
  function update(day: string, windows: Hours[string]) {
    const next = { ...hours };
    if (windows.length) next[day] = windows;
    else delete next[day];
    setHours(next);
  }
  return <fieldset className="home-config-hours">
    <legend>Operating hours · {timezone}</legend>
    {weekdays.map((label, index) => {
      const day = String(index);
      const windows = hours[day] ?? [];
      return <div className="home-config-day" key={label}>
        <strong>{label}</strong>
        <div className="clinical-stack">
          {windows.map((window, row) => <div className="home-config-window" key={row}>
            {(["start", "end"] as const).map(field => <label key={field}>{field === "start" ? "Start" : "End"}
              <input className="ds-control" aria-label={`${label} ${field} time ${row + 1}`} required value={window[field]}
                pattern={field === "start" ? "([01][0-9]|2[0-3]):[0-5][0-9]" : "(([01][0-9]|2[0-3]):[0-5][0-9]|24:00)"}
                maxLength={5} placeholder="HH:MM"
                onChange={event => update(day, windows.map((current, position) =>
                  position === row ? { ...current, [field]: event.target.value } : current))} />
            </label>)}
            <Button variant="ghost" aria-label={`Remove ${label} window ${row + 1}`}
              onClick={() => update(day, windows.filter((_, position) => position !== row))}>Remove</Button>
          </div>)}
          {windows.length < 4 && <div><Button variant="outline" aria-label={`Add ${label} window`}
            onClick={() => update(day, [...windows, { start: "", end: "" }])}>Add window</Button></div>}
        </div>
      </div>;
    })}
  </fieldset>;
}
