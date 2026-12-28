import { useState, type FormEvent } from "react";
import { HousePlus, Search } from "lucide-react";
import { Button } from "../../components/ui";
import { FactGrid } from "../clinical/ClinicalUI";
import { PublicLink, PublicLoading, PublicStatus } from "../public/PublicLayout";
import { usePublicResource } from "../public/usePublicResource";
import { charge, roleLabels, weekdays, type DiscoverableService } from "./catalogueData";
import "./homeCatalogue.css";

export default function HomeCareCatalogue({ onRequest, workspace = false }: {
  onRequest?: (serviceId: number) => void;
  workspace?: boolean;
}) {
  const [filters, setFilters] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams(filters);
  params.set("page", String(page));
  const query = usePublicResource<{ services: DiscoverableService[]; has_more: boolean }>("home-care/?" + params);

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const entries = [...new FormData(event.currentTarget)].map(([key, value]): [string, string] => [key, String(value).trim()]);
    const next = new URLSearchParams(entries.filter(([, value]) => value)).toString();
    if (next === filters && page === 1) query.retry();
    else { setFilters(next); setPage(1); }
  }

  return <div className="home-catalogue">
    <section className="public-intro">
      <div className="public-container">
        {!workspace && <nav className="public-breadcrumb" aria-label="Breadcrumb">
          <PublicLink href="/">Home</PublicLink><span aria-hidden="true">/</span><span aria-current="page">Home Care</span>
        </nav>}
        <h1>Home Care</h1>
        <p>Find home visits coordinated by approved healthcare organizations.</p>
      </div>
    </section>
    <section className="public-container public-section home-catalogue-results" aria-label="Home Care service search">
      <p className="home-catalogue-emergency"><strong>Need emergency help?</strong> For urgent or life-threatening symptoms, contact your local emergency services immediately.</p>
      <form className="ds-card public-filter" role="search" aria-label="Find Home Care services" onSubmit={search} onReset={() => {
        setFilters(""); setPage(1);
      }}>
        <label>Service<input className="ds-control" type="search" name="service" maxLength={140} placeholder="Search service names" /></label>
        <label>Locality<input className="ds-control" name="locality" maxLength={120} /></label>
        <label>Postal code<input className="ds-control" name="postal_code" maxLength={20} autoComplete="postal-code" /></label>
        <div className="public-filter-actions"><Button type="submit"><Search size={17} aria-hidden="true" />Search</Button>
          {filters && <Button type="reset" variant="ghost">Clear filters</Button>}
        </div>
      </form>
      {query.loading ? <PublicLoading label="Loading Home Care services…" />
        : query.error ? <PublicStatus title="Could not load Home Care services" message={query.error} retry={query.retry} />
        : query.data?.services.length ? <>
          <div className="home-catalogue-grid">
            {query.data.services.map(service => <ServiceCard key={service.id} service={service} onRequest={onRequest} />)}
          </div>
          {(page > 1 || query.data.has_more) && <nav className="clinical-actions" aria-label="Home Care search pages">
            {page > 1 && <Button variant="outline" onClick={() => setPage(value => value - 1)}>Previous page</Button>}
            {query.data.has_more && <Button variant="outline" onClick={() => setPage(value => value + 1)}>Next page</Button>}
          </nav>}
        </> : <PublicStatus title={filters ? "No services match this search" : "No Home Care services are listed yet"}
          message={filters ? "Try a different service, locality or postal code." : "Active services from approved organizations appear here."} />}
    </section>
  </div>;
}

function ServiceCard({ service, onRequest }: { service: DiscoverableService; onRequest?: (serviceId: number) => void }) {
  const [areaId, setAreaId] = useState(service.coverage[0]?.id);
  const area = service.coverage.find(item => item.id === areaId) ?? service.coverage[0];
  const estimate = area?.estimate;
  return <article className="ds-card clinical clinical-panel clinical-stack">
    <header><span className="clinical-icon"><HousePlus size={20} aria-hidden="true" /></span><h2>{service.name}</h2></header>
    <div><PublicLink href={`/hospitals/${service.organization.id}`}>{service.organization.name}</PublicLink>
      <p>{[service.organization.city, service.organization.state].filter(Boolean).join(", ")}</p></div>
    <p>{service.description}</p>
    <FactGrid values={[
      ["Professional role", roleLabels[service.professional_role]],
      ["Estimated duration", `${service.duration_minutes} minutes`],
      ["Qualifications", service.qualification_requirements],
      ["Recurring care", service.recurring_eligible ? "Available after clinical approval" : ""],
    ]} />
    {area && estimate && <div className="clinical-stack">
      <label>Service area<select className="ds-control" value={area.id} onChange={event => setAreaId(Number(event.target.value))}>
        {service.coverage.map(item => <option value={item.id} key={item.id}>{item.locality} · {item.postal_code}</option>)}
      </select></label>
      {area.travel_notes && <p>{area.travel_notes}</p>}
      <details><summary>Operating hours · {service.organization.timezone}</summary>
        <FactGrid values={Object.entries(service.operating_hours).map(([day, windows]) => [
          weekdays[Number(day)], windows.map(window => `${window.start}–${window.end}`).join(", "),
        ])} />
      </details>
      <p><strong>Estimated total · {charge(estimate.total, estimate.currency)}</strong></p>
      <details><summary>Charge breakdown</summary>
        <FactGrid values={[
          ["Service fee", charge(estimate.service_fee, estimate.currency)], ["Professional fee", charge(estimate.professional_fee, estimate.currency)],
          ["Travel fee", charge(estimate.travel_fee, estimate.currency)], [
            service.additional_fee_description || "Additional fees", charge(estimate.additional_fee, estimate.currency),
          ],
        ]} />
      </details>
    </div>}
    <div className="clinical-actions">
      {onRequest ? <Button onClick={() => onRequest(service.id)}>Request Home Care</Button>
        : <PublicLink className="ds-button primary" href={`/workspace/patient/home-care?service=${service.id}`}>Request Home Care</PublicLink>}
    </div>
  </article>;
}
