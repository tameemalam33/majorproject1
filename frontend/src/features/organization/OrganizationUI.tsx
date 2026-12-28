import type { ReactNode } from "react";
import { Button, Dialog } from "../../components/ui";
import { labelStatus } from "../clinical/clinicalData";
import { Feedback } from "../clinical/ClinicalUI";

export function AdminStatus({ status }: { status: string }) {
  return <span className="clinical-badge organization-badge" data-status={status}>{labelStatus(status)}</span>;
}

export function CountRows({ entries }: { entries: [string, number][] }) {
  return <dl className="organization-counts">{entries.map(([label, count]) =>
    <div key={label}><dt>{label}</dt><dd>{count}</dd></div>,
  )}</dl>;
}

export { WorkspaceToast as OrganizationToast } from "../../components/ui";

export function ConfirmAction({ title, label, onCancel, onConfirm, busy, error, destructive, children }: {
  title: string; label: string; onCancel: () => void; onConfirm: () => void;
  busy: boolean; error: string; destructive?: boolean; children: ReactNode;
}) {
  return <Dialog title={title} onDismiss={onCancel} busy={busy}>
    <div className="clinical-stack">
      <p>{children}</p><Feedback error={error} />
      <div className="ds-dialog-actions">
        <Button variant="outline" autoFocus disabled={busy} onClick={onCancel}>Cancel</Button>
        <Button variant={destructive ? "destructive" : "primary"} busy={busy} onClick={onConfirm}>{label}</Button>
      </div>
    </div>
  </Dialog>;
}
