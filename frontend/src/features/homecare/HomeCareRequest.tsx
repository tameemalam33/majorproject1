import { useState, type FormEvent } from "react";
import { HousePlus } from "lucide-react";
import { Button } from "../../components/ui";
import { protectedRequest } from "../../lib/protectedResource";
import { ClinicalEmpty, ClinicalLink, FactGrid, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import { usePublicResource } from "../public/usePublicResource";
import type { DiscoverableService } from "./catalogueData";
import { facilityInstant, visitStamp, visitsPath, type HomeVisit } from "./homeCareData";
import HomeCarePricing from "./HomeCarePricing";

const keys = ["patient_name", "patient_age", "patient_gender", "contact_phone", "address", "locality", "postal_code", "reason"] as const;
type PatientInput = Record<(typeof keys)[number], string>;
const emptyPatient: PatientInput = {
  patient_name: "", patient_age: "", patient_gender: "", contact_phone: "", address: "", locality: "", postal_code: "", reason: "",
};

export default function HomeCareRequest({ initialService, onCancel, onSaved }: {
  initialService?: number; onCancel: () => void; onSaved: (visit: HomeVisit) => void;
}) {
  const [step, setStep] = useState(initialService ? 1 : 0);
  const [search, setSearch] = useState("");
  const [serviceId, setServiceId] = useState(initialService ?? 0);
  const [patient, setPatient] = useState(emptyPatient);
  const [preferred, setPreferred] = useState("");
  const [recurring, setRecurring] = useState(false);
  const [page, setPage] = useState(1);
  const action = useClinicalAction();
  const services = usePublicResource<{ services: DiscoverableService[]; has_more: boolean }>(
    "home-care/?" + new URLSearchParams({ ...(search ? { service: search } : {}), page: String(page) }),
  );
  const match = usePublicResource<{ services: DiscoverableService[] }>(serviceId && patient.locality && patient.postal_code ?
    "home-care/?" + new URLSearchParams({ service_id: String(serviceId), locality: patient.locality, postal_code: patient.postal_code }) : null);
  const service = match.data?.services.find(row => row.id === serviceId);
  const area = service?.coverage.find(row =>
    row.locality.toLocaleLowerCase() === patient.locality.trim().replace(/\s+/g, " ").toLocaleLowerCase() &&
    row.postal_code.toUpperCase() === patient.postal_code.replace(/\s/g, "").toUpperCase());

  function next(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    action.setError("");
    if (step === 0) {
      if (serviceId) setStep(1);
    } else if (step === 1) {
      setPatient(Object.fromEntries(keys.map(key => [key, String(fields.get(key) ?? "").trim()])) as PatientInput);
      setStep(2);
    } else if (step === 2 && service && area) {
      try {
        const startsAt = facilityInstant(String(fields.get("preferred") ?? ""), service.organization.timezone);
        setPreferred(startsAt);
        setRecurring(fields.get("recurring") === "on");
        setStep(3);
      } catch (error) {
        action.setError(error instanceof Error ? error.message : "Choose a valid facility time.");
      }
    } else if (step === 3 && service && area && fields.get("routine") === "on") {
      void action.run(signal => protectedRequest<{ visit: HomeVisit }>(visitsPath, {
        signal, method: "POST", body: JSON.stringify({
          ...patient, patient_age: Number(patient.patient_age), service_id: serviceId,
          preferred_start: preferred, recurring_requested: recurring, emergency_confirmed: true,
        }),
      }), result => {
        if (!result.visit?.id || result.visit.service_id !== serviceId) {
          action.setError("The request could not be verified. Check your Home Care requests before trying again.");
          return;
        }
        onSaved(result.visit);
      });
    }
  }

  return <Panel title={["Choose a service", "Service address and contact", "Organization and visit preference", "Review your Home Care request"][step]} icon={HousePlus}>
    <p role="status">Step {step + 1} of 4</p>
    {step === 0 && <form className="clinical-filter" onSubmit={event => {
      event.preventDefault(); setSearch(String(new FormData(event.currentTarget).get("service") ?? "").trim()); setPage(1); setServiceId(0);
    }}><label>Service search<input className="ds-control" name="service" type="search" maxLength={120} /></label>
      <Button type="submit" variant="outline">Search services</Button>
    </form>}
    <form className="clinical-stack clinical-form" onSubmit={next} key={step}>
      {step === 0 && <>
        {services.loading && <p role="status">Finding services…</p>}
        <Feedback error={services.error} />
        {services.data?.services.length ? <label>Requested service<select className="ds-control" value={serviceId || ""} required
          onChange={event => setServiceId(Number(event.target.value))}>
          <option value="">Choose a service</option>{services.data.services.map(row =>
            <option key={row.id} value={row.id}>{row.name} · {row.organization.name}</option>)}
        </select></label> : !services.loading && <ClinicalEmpty title="No active services match this search" />}
        <div className="clinical-actions">
          {page > 1 && <Button variant="outline" onClick={() => { setPage(page - 1); setServiceId(0); }}>Previous services</Button>}
          {services.data?.has_more && <Button variant="outline" onClick={() => { setPage(page + 1); setServiceId(0); }}>More services</Button>}
        </div>
      </>}
      {step === 1 && <fieldset className="clinical-field-grid">
        <label>Patient name<input className="ds-control" name="patient_name" maxLength={150} required defaultValue={patient.patient_name} /></label>
        <label>Age<input className="ds-control" name="patient_age" type="number" min={0} max={120} required defaultValue={patient.patient_age} /></label>
        <label>Gender<select name="patient_gender" className="ds-control" required defaultValue={patient.patient_gender}>
          <option value="">Choose</option><option value="FEMALE">Female</option><option value="MALE">Male</option>
          <option value="OTHER">Other</option><option value="UNSPECIFIED">Prefer not to say</option>
        </select></label>
        <label>Contact phone<input className="ds-control" name="contact_phone" type="tel" maxLength={20} required defaultValue={patient.contact_phone} /></label>
        <label className="clinical-wide">Visit address<textarea className="ds-control" name="address" rows={2} maxLength={350} required defaultValue={patient.address} /></label>
        <label>Locality<input className="ds-control" name="locality" maxLength={100} required defaultValue={patient.locality} /></label>
        <label>Postal code<input className="ds-control" name="postal_code" autoComplete="postal-code" maxLength={20} required defaultValue={patient.postal_code} /></label>
        <label className="clinical-wide">Reason for requesting care<textarea className="ds-control" name="reason" rows={3} maxLength={4000} required defaultValue={patient.reason} /></label>
      </fieldset>}
      {step === 2 && (match.loading ? <p role="status">Checking service coverage…</p> : match.error ? <Feedback error={match.error} />
        : service && area ? <>
          <FactGrid values={[["Organization", service.organization.name], ["Service", service.name], ["Coverage", `${area.locality} · ${area.postal_code}`]]} />
          <label>Preferred visit date and time ({service.organization.timezone})<input className="ds-control" type="datetime-local" name="preferred" required /></label>
          {service.recurring_eligible && <label className="clinical-checkbox"><input type="checkbox" name="recurring" defaultChecked={recurring} />Request a clinical review for recurring visits</label>}
          <p>The organization will review the request and propose an eligible professional and visit time.</p>
        </> : <ClinicalEmpty title="This service does not cover the address entered">
          Edit the address or browse other organizations. <ClinicalLink href="/home-care" secondary>Browse coverage</ClinicalLink>
        </ClinicalEmpty>)}
      {step === 3 && service && area && <>
        <FactGrid values={[["Organization", service.organization.name], ["Service", service.name],
          ["Preferred time", visitStamp(preferred, service.organization.timezone)], ["Address", patient.address], ["Contact", patient.contact_phone]]} />
        <h3>Estimated charges</h3><HomeCarePricing estimate={area.estimate} />
        <p>Review the final proposal and its charges before confirming a visit.</p>
        <p><strong>For urgent or life-threatening situations, contact local emergency services immediately.</strong></p>
        <label className="clinical-checkbox"><input type="checkbox" name="routine" required />I am requesting routine care and do not need emergency assistance.</label>
      </>}
      <Feedback error={action.error} />
      <div className="clinical-actions">
        <Button variant="outline" disabled={action.busy} onClick={() => step > 0 ? setStep(step - 1) : onCancel()}>{step ? "Back" : "Cancel"}</Button>
        <Button type="submit" busy={action.busy} disabled={(step === 0 && !serviceId) || (step >= 2 && (!service || !area))}>
          {step === 3 ? "Submit Home Care request" : "Continue"}
        </Button>
      </div>
    </form>
  </Panel>;
}
