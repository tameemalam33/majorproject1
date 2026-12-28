import mark from "../assets/mediqo-mark.svg";

export function BrandLogo({ className }: { className: string }) {
  return <img className={className} src={mark} alt="" aria-hidden="true" />;
}
