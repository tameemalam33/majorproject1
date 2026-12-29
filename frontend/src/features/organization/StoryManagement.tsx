import { useEffect, useRef, useState } from "react";
import { FileText, Plus } from "lucide-react";
import { Button, Dialog } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { ClinicalEmpty, ClinicalHeader, ClinicalLink, ClinicalResult, FactGrid, Feedback, Panel, useClinicalAction } from "../clinical/ClinicalUI";
import { labelStatus } from "../clinical/clinicalData";
import { displayDate } from "../patient/patientData";
import { safeImageUrl } from "../public/data";
import { AdminStatus, ConfirmAction, OrganizationToast } from "./OrganizationUI";
import { organizationEndpoint } from "./organizationData";
import { useUnsavedChanges } from "../../lib/useUnsavedChanges";

type Story = {
  id: number; organization: number; title: string; description: string; category: string; cover_image_url: string;
  status: "DRAFT" | "PENDING_REVIEW" | "PUBLISHED" | "REJECTED" | "ARCHIVED";
  author_name: string; patient_consent_confirmed: boolean; published_at: string | null;
  updated_at: string; expires_at: string | null; moderation_notes: string; moderated_by: number | null;
};
type StoryAction = "submit" | "draft" | "withdraw" | "archive";
const consentCategory = "PATIENT_SUCCESS_STORY";
const categories = [
  ["HEALTH_AWARENESS", "Health awareness and education"],
  ["MEDICAL_CAMP", "Medical camp or outreach"],
  ["HOSPITAL_ANNOUNCEMENT", "Hospital announcement"],
  ["DOCTOR_INTRODUCTION", "Doctor introduction"],
  ["NEW_FACILITY", "New facility or service"],
  ["HEALTHCARE_ACHIEVEMENT", "Healthcare achievement"],
  [consentCategory, "Patient success story"],
];
const statuses = ["DRAFT", "PENDING_REVIEW", "PUBLISHED", "REJECTED", "ARCHIVED"];
const actions: Record<StoryAction, { title: string; label: string; message: string; destructive?: boolean }> = {
  submit: { title: "Submit for moderation?", label: "Submit for review", message: "Platform reviewers will review the current version before it can appear publicly." },
  draft: { title: "Return to draft?", label: "Return to draft", message: "This will remove the story from review or public visibility until an updated draft is approved." },
  withdraw: { title: "Withdraw patient consent?", label: "Withdraw consent", message: "Withdrawing consent archives the story immediately and removes it from public view.", destructive: true },
  archive: { title: "Archive story?", label: "Archive", message: "Archiving removes public visibility. Archived stories cannot be edited or resubmitted.", destructive: true },
};
const categoryName = (value: string) => categories.find(([key]) => key === value)?.[1] ?? labelStatus(value);
const canSubmit = (story: Story) => story.status === "DRAFT" || story.status === "REJECTED"
  || story.status === "PUBLISHED" && story.moderated_by == null;

type StoryDraft = Pick<Story, "title" | "description" | "cover_image_url" | "category" | "patient_consent_confirmed">;
function StoryEditor({ story, endpoint, onCancel, onSave, onSaved }: {
  story?: Story; onCancel: () => void; onSave: (fields: StoryDraft, current?: Story) => Promise<Story>;
  endpoint: string; onSaved: (story: Story) => void;
}) {
  const [draft, setDraft] = useState<StoryDraft>(() => ({
    title: story?.title ?? "", description: story?.description ?? "", cover_image_url: story?.cover_image_url ?? "",
    category: story?.category ?? categories[0][0], patient_consent_confirmed: story?.patient_consent_confirmed ?? false,
  }));
  const [status, setStatus] = useState<"saved" | "editing" | "saving" | "error" | "conflict">("saved");
  const [error, setError] = useState("");
  const [hasPendingEdits, setHasPendingEdits] = useState(false);
  const savedRef = useRef(story);
  const onSaveRef = useRef(onSave);
  const onSavedRef = useRef(onSaved);
  useEffect(() => { onSaveRef.current = onSave; onSavedRef.current = onSaved; }, [onSave, onSaved]);
  const persistRef = useRef<(fields?: StoryDraft) => Promise<void>>(async () => {});
  const draftRef = useRef(draft);
  const dirtyRef = useRef(false);
  const writingRef = useRef(false);
  const conflictRef = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  const dirty = hasPendingEdits;
  useUnsavedChanges(dirty, "Your story draft has changes that are not saved. Leave this editor?");

  async function persist(fields: StoryDraft = draftRef.current) {
    if (writingRef.current || conflictRef.current) return;
    if (!fields.title.trim() || !fields.description.trim() ||
      (fields.category === consentCategory && !fields.patient_consent_confirmed)) return;
    writingRef.current = true; setStatus("saving"); setError("");
    const snapshot = { ...fields };
    try {
      const latest = await onSaveRef.current(snapshot, savedRef.current);
      savedRef.current = latest;
      onSavedRef.current(latest);
      if (JSON.stringify(draftRef.current) === JSON.stringify(snapshot)) {
        dirtyRef.current = false; setHasPendingEdits(false); setStatus("saved");
      } else {
        dirtyRef.current = true; setStatus("editing");
      }
    } catch (failure) {
      const statusCode = typeof failure === "object" && failure !== null && "status" in failure
        ? Number((failure as { status: unknown }).status) : 0;
      setError(failure instanceof Error ? failure.message : "Draft could not be saved.");
      conflictRef.current = statusCode === 409;
      setStatus(statusCode === 409 ? "conflict" : "error");
      dirtyRef.current = true;
    } finally {
      writingRef.current = false;
      if (JSON.stringify(draftRef.current) !== JSON.stringify(snapshot) && !conflictRef.current) {
        timer.current = window.setTimeout(() => void persist(draftRef.current), 800);
      }
    }
  }

  useEffect(() => { persistRef.current = persist; });

  useEffect(() => {
    if (!dirtyRef.current || status === "conflict" || status === "error") return;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void persistRef.current(draftRef.current), 900);
    return () => window.clearTimeout(timer.current);
  }, [draft, status]);

  function change<K extends keyof StoryDraft>(key: K, value: StoryDraft[K]) {
    const next = { ...draftRef.current, [key]: value };
    const conflicted = conflictRef.current;
    draftRef.current = next; dirtyRef.current = true; setHasPendingEdits(true); setDraft(next);
    if (!conflicted) { setStatus("editing"); setError(""); }
  }

  async function reloadVersion() {
    if (!savedRef.current) return;
    try {
      const current = await protectedRequest<{ story: Story }>(endpoint + savedRef.current.id + "/");
      savedRef.current = current.story;
      const next = { title: current.story.title, description: current.story.description,
        cover_image_url: current.story.cover_image_url, category: current.story.category,
        patient_consent_confirmed: current.story.patient_consent_confirmed };
      draftRef.current = next; setDraft(next); onSaved(current.story); dirtyRef.current = false; setHasPendingEdits(false); conflictRef.current = false; setStatus("saved"); setError("");
    } catch (failure) { setError(failure instanceof Error ? failure.message : "The latest draft could not be loaded."); }
  }

  function close() {
    if (dirtyRef.current && !window.confirm("Discard unsaved story changes?")) return;
    onCancel();
  }
  const consentRequired = draft.category === consentCategory;
  const cover = draft.cover_image_url && safeImageUrl(draft.cover_image_url);
  return <Dialog title={story ? "Edit story" : "New story"} onDismiss={close}>
    <div className="organization-dialog-form clinical-dialog-content story-editor-layout">
      <p>{story && (story.status === "PUBLISHED" || story.status === "PENDING_REVIEW")
        ? "Saving edits creates a new draft version. Submit it for moderation before it appears publicly again."
        : "Draft changes save automatically after a short pause. Public visitors see only approved published versions."}</p>
      <form className="clinical-field-grid" onSubmit={event => { event.preventDefault(); void persist(); }}>
        <label className="clinical-wide">Title<input className="ds-control" name="title" maxLength={255} value={draft.title}
          onChange={event => change("title", event.target.value)} required /></label>
        <label>Category<select className="ds-control" value={draft.category} disabled={story?.category === consentCategory}
          onChange={event => change("category", event.target.value)}>
          {categories.map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select></label>
        <label>Cover image URL<input className="ds-control" name="cover_image_url" type="url" maxLength={1000} value={draft.cover_image_url}
          onChange={event => change("cover_image_url", event.target.value)} /></label>
        <label className="clinical-wide">Story content<textarea name="description" rows={8} className="ds-control" value={draft.description}
          onChange={event => change("description", event.target.value)} required /></label>
        {consentRequired && <label className="clinical-wide organization-check">
          <input type="checkbox" name="consent" checked={draft.patient_consent_confirmed}
            onChange={event => change("patient_consent_confirmed", event.target.checked)} />
          <span>I have documented informed patient consent for this version and have protected personal health identifiers.</span>
        </label>}
        <div className="clinical-wide story-preview"><strong>Live draft preview</strong>
          <article className="ds-card story-preview-card">{cover && <img src={cover} alt="" referrerPolicy="no-referrer" />}
            <p className="public-card-category">{draft.category.replaceAll("_", " ")}</p>
            <h3>{draft.title || "Story title"}</h3><p>{draft.description || "Your story preview appears here as you write."}</p>
          </article>
        </div>
      </form>
      <Feedback error={error} message={status === "saved" ? "Draft saved." : status === "saving" ? "Saving draft…" : status === "editing" ? "Unsaved changes" : undefined} />
      {status === "conflict" && <div className="ds-dialog-actions"><Button variant="outline" onClick={() => void reloadVersion()}>Load latest version</Button></div>}
      <div className="ds-dialog-actions"><Button variant="outline" onClick={close}>Close</Button>
        <Button onClick={() => void persist()} busy={status === "saving"}>{status === "saved" ? "Save draft" : "Save now"}</Button></div>
    </div>
  </Dialog>;
}

export default function StoryManagement({ organizationId }: { organizationId: number }) {
  const [renderedAt] = useState(() => Date.now());
  const endpoint = organizationEndpoint(organizationId, "stories/");
  const resource = useProtectedResource<{ stories: Story[] }>(endpoint);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [editor, setEditor] = useState<Story | "new">();
  const [reading, setReading] = useState<Story>();
  const [confirming, setConfirming] = useState<{ story: Story; operation: StoryAction }>();
  const [patched, setPatched] = useState<Record<number, Story>>({});
  const [message, setMessage] = useState("");
  const action = useClinicalAction();
  const all = [
    ...Object.values(patched),
    ...(resource.data?.stories ?? []).filter(story => !patched[story.id]),
  ].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const visible = all.filter(story => (!status || story.status === status)
    && [story.title, story.description, categoryName(story.category)].join(" ").toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));

  function refresh() { setPatched({}); resource.reload(); }

  function confirmed(story: Story, text: string) {
    setPatched(previous => ({ ...previous, [story.id]: story }));
    setEditor(undefined); setConfirming(undefined); setMessage(text);
  }

  async function save(data: StoryDraft, current?: Story): Promise<Story> {
    const cover = data.cover_image_url;
    if (cover && !safeImageUrl(cover)) throw new Error("Use a public HTTPS image URL.");
    const body = { ...data, status: "DRAFT", ...(current ? { expected_version: current.updated_at } : {}) };
    const result = await protectedRequest<{ story: Story; message: string }>(current ? endpoint + current.id + "/" : endpoint, {
      method: current ? "PATCH" : "POST", body: JSON.stringify(body),
    });
    return result.story;
  }

  function perform() {
    if (!confirming) return;
    const { story, operation } = confirming;
    setMessage("");
    const path = endpoint + story.id + "/";
    if (operation === "archive") {
      const params = new URLSearchParams({ expected_version: story.updated_at });
      void action.run(signal => protectedRequest<{ message: string }>(path + "?" + params, { method: "DELETE", signal }),
        result => confirmed({ ...story, status: "ARCHIVED" }, result.message));
      return;
    }
    const fields = operation === "withdraw" ? { patient_consent_confirmed: false }
      : { status: operation === "submit" ? "PENDING_REVIEW" : "DRAFT" };
    void action.run(signal => protectedRequest<{ story: Story; message: string }>(path, {
      method: "PATCH", signal, body: JSON.stringify({ ...fields, expected_version: story.updated_at }),
    }), result => confirmed(result.story, operation === "submit" ? "Story submitted for review." : result.message));
  }

  function begin(story: Story, operation: StoryAction) {
    action.setError(""); setConfirming({ story, operation });
  }
  const config = confirming && actions[confirming.operation];

  return <>
    <ClinicalHeader title="Healthcare stories" description="Manage drafts, patient consent and platform moderation."
      actions={<div className="clinical-actions">
        <Button variant="outline" busy={resource.loading} onClick={refresh}>Refresh</Button>
        <Button onClick={() => { action.setError(""); setEditor("new"); }}><Plus size={18} aria-hidden />New story</Button>
      </div>} />
    <div className="ds-card clinical-filter">
      <label>Search stories<input className="ds-control" type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
      <label>Publication status<select className="ds-control" value={status} onChange={event => setStatus(event.target.value)}>
        <option value="">All statuses</option>{statuses.map(value => <option value={value} key={value}>{labelStatus(value)}</option>)}
      </select></label>
    </div>
    <ClinicalResult {...resource} reload={refresh} label="Loading healthcare stories…">
      <Panel title="Story library" icon={FileText}>
        {visible.length ? <ul className="clinical-list clinical-cards">{visible.map(story => {
          const archived = story.status === "ARCHIVED";
          const publiclyVisible = story.status === "PUBLISHED" && story.moderated_by != null
            && !!story.published_at && new Date(story.published_at).getTime() <= renderedAt
            && (!story.expires_at || new Date(story.expires_at).getTime() > renderedAt)
            && (story.category !== consentCategory || story.patient_consent_confirmed);
          return <li className="ds-card clinical-item" key={story.id}>
            <div className="clinical-titlebar">
              <AdminStatus status={story.status === "PUBLISHED" && !publiclyVisible ? "NOT_PUBLIC" : story.status} />
              <small className="clinical-muted">{categoryName(story.category)}</small>
            </div>
            <h3>{story.title}</h3>
            <p className="organization-card-description">{story.description}</p>
            {story.status === "REJECTED" && story.moderation_notes && <p><strong>Review feedback</strong> · {story.moderation_notes}</p>}
            {story.category === consentCategory && <p>Patient consent {story.patient_consent_confirmed ? "attested" : "not active"}</p>}
            <div className="clinical-actions">
              <Button variant="ghost" onClick={() => setReading(story)}>Details</Button>
              {!archived && <Button variant="outline" onClick={() => { action.setError(""); setEditor(story); }}>Edit</Button>}
              {canSubmit(story) && <Button variant="secondary" onClick={() => begin(story, "submit")}>Submit for review</Button>}
              {(story.status === "PENDING_REVIEW" || publiclyVisible) && <Button variant="outline" onClick={() => begin(story, "draft")}>Return to draft</Button>}
              {!archived && story.category === consentCategory && story.patient_consent_confirmed
                && <Button variant="outline" onClick={() => begin(story, "withdraw")}>Withdraw consent</Button>}
              {!archived && <Button variant="destructive" onClick={() => begin(story, "archive")}>Archive</Button>}
              {publiclyVisible && <ClinicalLink href={"/stories/" + story.id} secondary>View published story</ClinicalLink>}
            </div>
          </li>;
        })}</ul> : <ClinicalEmpty title={all.length ? "No matching stories" : "No healthcare stories yet"} />}
      </Panel>
    </ClinicalResult>
    {reading && <Dialog title={reading.title} onDismiss={() => setReading(undefined)}>
      <div className="clinical-stack">
        <FactGrid values={[
          ["Category", categoryName(reading.category)], ["Author", reading.author_name], ["Status", <AdminStatus status={reading.status} />],
          ["Updated", displayDate(reading.updated_at, true)], ["Published", reading.published_at && displayDate(reading.published_at, true)],
          ["Patient consent", reading.category === consentCategory ? (reading.patient_consent_confirmed ? "Attested" : "Inactive") : undefined],
          ["Review feedback", reading.moderation_notes],
        ]} />
        <p className="organization-story-body">{reading.description}</p>
        <div className="ds-dialog-actions"><Button variant="outline" onClick={() => setReading(undefined)}>Close</Button></div>
      </div>
    </Dialog>}
    {editor && <StoryEditor endpoint={endpoint} story={editor === "new" ? undefined : editor} onSave={save}
      onSaved={story => setPatched(previous => ({ ...previous, [story.id]: story }))} onCancel={() => setEditor(undefined)} />}
    {confirming && config && <ConfirmAction title={config.title} label={config.label} busy={action.busy} error={action.error}
      destructive={config.destructive} onCancel={() => setConfirming(undefined)} onConfirm={perform}>{config.message}</ConfirmAction>}
    <OrganizationToast message={message} onDismiss={() => setMessage("")} />
  </>;
}
