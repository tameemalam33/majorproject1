import { useEffect, useState, type FormEvent } from "react";
import { Building2, LockKeyhole, Moon, UserRound } from "lucide-react";
import { Button, Dialog } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { useUnsavedChanges } from "../../lib/useUnsavedChanges";
import { safeImageUrl } from "../public/data";
import { doctorPhotoError } from "./doctorPhoto.mjs";
import { ClinicalEmpty, ClinicalHeader, ClinicalLink, ClinicalResult, FactGrid, Feedback, Panel, useClinicalAction } from "./ClinicalUI";
import type { Clinician, ClinicianWorkspaceProps } from "./clinicalData";

type Profile = {
  id: number;
  name?: string; full_name?: string; email: string; phone_number: string; qualification: string;
  license_number: string; experience_years: number; is_verified: boolean; specialization?: string;
  consultation_fee?: string; bio?: string; profile_picture_url?: string;
  assigned_departments?: { id: number; name: string; organization_name: string }[];
};

function ProfileForm({ role, profile, endpoint, onNameChange }: {
  role: Clinician; profile: Profile; endpoint: string; onNameChange?: (name: string) => void;
}) {
  const doctor = role === "DOCTOR";
  const action = useClinicalAction();
  const [saved, setSaved] = useState(profile);
  const [message, setMessage] = useState("");
  const [imageFailed, setImageFailed] = useState(false);
  const [formDirty, setFormDirty] = useState(false);
  const [photo, setPhoto] = useState<File>();
  const [photoPreview, setPhotoPreview] = useState("");
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoError, setPhotoError] = useState("");
  const [photoMessage, setPhotoMessage] = useState("");
  useUnsavedChanges(formDirty || !!photo, "You have unsaved profile changes. Leave this page?");
  useEffect(() => () => { if (photoPreview) URL.revokeObjectURL(photoPreview); }, [photoPreview]);
  const image = safeImageUrl(saved.profile_picture_url);
  const displayName = saved.full_name ?? saved.name ?? saved.email;

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const data = Object.fromEntries([...form].map(([key, value]) => [key, String(value).trim()]));
    setMessage("");
    if (doctor && (!data.full_name || data.full_name.split(" ")[0].length > 150 || data.full_name.split(" ").slice(1).join(" ").length > 150)) {
      action.setError("Enter a valid professional name."); return;
    }
    void action.run(signal => protectedRequest<{ profile: Partial<Profile> }>(endpoint, {
      method: "PATCH", signal, body: JSON.stringify(data),
    }), result => {
      if (!result.profile) { action.setError("The profile update could not be confirmed."); return; }
      setSaved(previous => ({ ...previous, ...result.profile }));
      setFormDirty(false);
      if (result.profile.full_name) onNameChange?.(result.profile.full_name);
      setMessage("Profile updated.");
    });
  }

  function selectPhoto(file?: File) {
    if (photoPreview) URL.revokeObjectURL(photoPreview);
    setPhoto(file); setPhotoError(""); setPhotoMessage("");
    if (!file) { setPhotoPreview(""); return; }
    const validation = doctorPhotoError(file);
    if (validation) { setPhoto(undefined); setPhotoPreview(""); setPhotoError(validation); return; }
    setPhotoPreview(URL.createObjectURL(file));
  }

  async function savePhoto() {
    if (!photo || photoBusy) return;
    const validation = doctorPhotoError(photo);
    if (validation) { setPhotoError(validation); return; }
    setPhotoBusy(true); setPhotoError(""); setPhotoMessage("");
    try {
      const form = new FormData();
      form.set("photo", photo);
      const result = await protectedRequest<{ profile?: Partial<Profile>; cleanup_pending?: boolean }>("/doctor/profile/photo/", {
        method: "POST", body: form,
      });
      if (!result.profile?.profile_picture_url) throw new Error("The profile update could not be confirmed.");
      setSaved(previous => ({ ...previous, ...result.profile }));
      selectPhoto(undefined);
      setPhotoMessage(result.cleanup_pending ? "Profile photo updated. Previous-file cleanup could not be confirmed; contact support if the old image remains visible." : "Profile photo updated.");
    } catch (failure) {
      setPhotoError(failure instanceof Error ? failure.message : "Profile photo could not be updated.");
    } finally { setPhotoBusy(false); }
  }

  async function removePhoto() {
    if (photoBusy || !saved.profile_picture_url) return;
    setPhotoBusy(true); setPhotoError(""); setPhotoMessage("");
    try {
      const result = await protectedRequest<{ profile?: Partial<Profile>; cleanup_pending?: boolean }>("/doctor/profile/photo/", {
        method: "DELETE",
      });
      if (result.profile?.profile_picture_url !== "") throw new Error("The photo removal could not be confirmed.");
      setSaved(previous => ({ ...previous, ...result.profile })); setImageFailed(false);
      setPhotoMessage(result.cleanup_pending ? "Photo removed from your profile. Storage cleanup could not be confirmed; contact support if the old image remains visible." : "Profile photo removed.");
    } catch (failure) {
      setPhotoError(failure instanceof Error ? failure.message : "Profile photo could not be removed.");
    } finally { setPhotoBusy(false); }
  }

  return <Panel icon={UserRound} title={doctor ? "Professional information" : "Nursing profile"}>
    <div className="clinical-identity">
      <span className="clinical-avatar">{(photoPreview || (image && !imageFailed))
        ? <img src={photoPreview || image} alt="" referrerPolicy="no-referrer" onError={() => setImageFailed(true)} />
        : <UserRound size={29} aria-hidden />}</span>
      <div><strong>{displayName}</strong><p>{saved.email}</p></div>
    </div>
    {doctor && <div className="clinical-photo-controls">
      <label>Professional photo<input className="ds-control" type="file" accept="image/jpeg,image/png,image/webp" disabled={photoBusy}
        onChange={event => selectPhoto(event.target.files?.[0])} /><small>JPEG, PNG or WebP, up to 5 MiB. The public profile photo is visible to visitors.</small></label>
      {photo && <Button variant="outline" busy={photoBusy} onClick={() => void savePhoto()}>Upload and replace photo</Button>}
      {saved.profile_picture_url && <Button variant="ghost" disabled={photoBusy} onClick={() => void removePhoto()}>Remove photo</Button>}
      <Feedback error={photoError} message={photoMessage} />
    </div>}
    <FactGrid values={[
      ["License number", saved.license_number], ["Verification", saved.is_verified ? "Verified" : "Awaiting verification"],
      ["Specialization", saved.specialization], ...(doctor ? [["Qualification", saved.qualification] as [string, string]] : []),
    ]} />
    <form className="clinical-stack clinical-form" onSubmit={save} onInput={event => {
      const form = new FormData(event.currentTarget);
      const changed = doctor
        ? String(form.get("full_name") ?? "").trim() !== (saved.full_name ?? saved.name ?? saved.email)
          || String(form.get("phone_number") ?? "").trim() !== (saved.phone_number ?? "")
          || Number(form.get("experience_years")) !== saved.experience_years
          || String(form.get("consultation_fee") ?? "").trim() !== (saved.consultation_fee ?? "")
          || String(form.get("bio") ?? "").trim() !== (saved.bio ?? "")
        : String(form.get("qualification") ?? "").trim() !== saved.qualification
          || String(form.get("phone_number") ?? "").trim() !== (saved.phone_number ?? "")
          || Number(form.get("experience_years")) !== saved.experience_years;
      setFormDirty(changed);
    }}>
      <fieldset disabled={action.busy} className="clinical-field-grid">
        {doctor && <label>Professional name<input className="ds-control" name="full_name" defaultValue={displayName} autoComplete="name" required /></label>}
        {!doctor && <label>Qualification<input className="ds-control" name="qualification" defaultValue={saved.qualification} maxLength={200} /></label>}
        <label>Phone number<input className="ds-control" name="phone_number" type="tel" defaultValue={saved.phone_number ?? ""} autoComplete="tel" maxLength={20} /></label>
        <label>Experience (years)<input className="ds-control" name="experience_years" type="number" min="0" max={doctor ? 70 : undefined} step="1" defaultValue={saved.experience_years} required /></label>
        {doctor && <>
          <label>Consultation fee (₹)<input className="ds-control" name="consultation_fee" type="number" min="0" max="99999999.99" step=".01" defaultValue={saved.consultation_fee} required /></label>
          <label className="clinical-wide">Biography<textarea className="ds-control" name="bio" rows={4} defaultValue={saved.bio} /></label>
        </>}
      </fieldset>
      <Feedback error={action.error} message={message} />
      <div><Button type="submit" busy={action.busy}>Save profile</Button></div>
    </form>
    {doctor && <section className="ds-card doctor-public-preview">
      <h3>Public doctor profile preview</h3><p>Visitors see saved profile information. Save edits before sharing this page.</p>
      <div className="clinical-identity">
        <span className="clinical-avatar">{image && !imageFailed ? <img src={image} alt="" referrerPolicy="no-referrer" /> : <UserRound size={24} aria-hidden />}</span>
        <div><strong>Dr. {displayName}</strong><p>{saved.specialization} · {saved.qualification}</p></div>
      </div>
      {saved.bio && <p className="doctor-preview-bio">{saved.bio}</p>}
      <ClinicalLink href={`/doctors/${profile.id}`} secondary>View public profile</ClinicalLink>
    </section>}
  </Panel>;
}

export default function ClinicianAccount({ role, props, onNameChange }: {
  role: Clinician; props: ClinicianWorkspaceProps; onNameChange?: (name: string) => void;
}) {
  return props.section === "settings" ? <AccountSettings props={props} /> : <AccountProfile role={role} props={props} onNameChange={onNameChange} />;
}

function AccountProfile({ role, props, onNameChange }: { role: Clinician; props: ClinicianWorkspaceProps; onNameChange?: (name: string) => void }) {
  const endpoint = "/" + role.toLowerCase() + "/profile/";
  const query = useProtectedResource<Profile>(endpoint);
  return <div className="clinical-stack">
    <ClinicalHeader title={role === "DOCTOR" ? "Professional Profile" : "Profile"} description="Review your credentials and contact details." />
    <ClinicalResult {...query} label="Loading your profile…">
      {query.data && <div className="clinical-columns">
        <ProfileForm role={role} profile={query.data} endpoint={endpoint} onNameChange={onNameChange} />
        <Panel icon={Building2} title="Approved organizations">
          {props.organizations.length ? <ul className="clinical-list clinical-history">{props.organizations.map(org =>
            <li key={org.id}><strong>{org.name}</strong><p>{[org.city, org.state].filter(Boolean).join(", ")}</p>
              {!!org.departments?.length && <p>{org.departments.join(" · ")}</p>}</li>)}</ul>
            : <ClinicalEmpty title="No approved organizations" />}
        </Panel>
      </div>}
    </ClinicalResult>
  </div>;
}

function AccountSettings({ props }: { props: ClinicianWorkspaceProps }) {
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState("");
  const action = useClinicalAction();
  return <div className="clinical-stack">
    <ClinicalHeader title="Settings" description="Manage your workspace appearance and account security." />
    <Panel icon={Moon} title="Appearance">
      <div className="clinical-row"><p>{props.theme === "dark" ? "Dark mode" : "Light mode"}</p>
        <Button variant="outline" onClick={props.onToggleTheme}>Switch theme</Button></div>
    </Panel>
    <Panel icon={LockKeyhole} title="Account security">
      <div className="clinical-row"><p>Send a password reset link to {props.email}.</p>
        <Button variant="outline" busy={action.busy} onClick={() => {
          setMessage("");
          void action.run(async signal => {
            const { resetPassword } = await import("../../lib/auth");
            signal.throwIfAborted();
            return resetPassword(props.email);
          }, () => setMessage("Password reset email requested."));
        }}>Send reset email</Button></div>
      <Feedback error={action.error} message={message} />
      <div className="clinical-row"><p>End your Mediqo session.</p><Button variant="destructive" onClick={() => setConfirm(true)}>Log out</Button></div>
    </Panel>
    {confirm && <Dialog title="Log out of Mediqo?" onDismiss={() => setConfirm(false)}><div className="ds-dialog-actions">
      <Button variant="outline" onClick={() => setConfirm(false)} autoFocus>Stay signed in</Button>
      <Button variant="destructive" onClick={props.onLogout}>Log out</Button>
    </div></Dialog>}
  </div>;
}
