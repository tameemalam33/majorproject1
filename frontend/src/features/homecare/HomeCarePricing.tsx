import { FactGrid } from "../clinical/ClinicalUI";
import { charge, type CatalogueEstimate } from "./catalogueData";

export default function HomeCarePricing({ estimate }: { estimate: CatalogueEstimate }) {
  const money = (value: string) => charge(value, estimate.currency);
  return <FactGrid values={[
    ["Service fee", money(estimate.service_fee)], ["Professional fee", money(estimate.professional_fee)],
    ["Travel fee", money(estimate.travel_fee)], ["Additional authorized charges", money(estimate.additional_fee)],
    ["Total", <strong key="charge-total">{money(estimate.total)}</strong>],
  ]} />;
}
