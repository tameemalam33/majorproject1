import { useState, type FormEvent } from "react";
import { FileText, Plus } from "lucide-react";
import { Button, WorkspaceToast } from "../../components/ui";
import { protectedRequest, useProtectedResource } from "../../lib/protectedResource";
import { ClinicalEmpty, ClinicalHeader, ClinicalResult, Feedback, Panel, useClinicalAction } from "./ClinicalUI";
import { useUnsavedChanges } from "../../lib/useUnsavedChanges";

type Article = { id: number; title: string; description: string; category: string; status: string; moderation_notes: string; updated_at: string; published_at: string | null };
type Draft = { id?: number; title: string; description: string; updated_at?: string };
const endpoint = "/community/articles/";

export default function ProfessionalArticles() {
  const query = useProtectedResource<{ articles: Article[] }>(endpoint);
  const [selected, setSelected] = useState<number>();
  const [draft, setDraft] = useState<Draft>();
  const [message, setMessage] = useState("");
  const action = useClinicalAction();
  const saved = selected ? query.data?.articles.find(item => item.id === selected) : undefined;
  const dirty = Boolean(draft && (draft.id
    ? draft.title !== saved?.title || draft.description !== saved?.description
    : draft.title.trim() || draft.description.trim()));
  useUnsavedChanges(dirty, "Your educational article has unsaved edits. Leave this page?");

  function startNew() { setSelected(undefined); setDraft({ title: "", description: "" }); action.setError(""); setMessage(""); }
  function choose(article: Article) { setSelected(article.id); setDraft({ id: article.id, title: article.title, description: article.description, updated_at: article.updated_at }); action.setError(""); setMessage(""); }
  async function save(submitForReview: boolean) {
    if (!draft) return;
    const body = { title: draft.title.trim(), description: draft.description.trim(), category: "EDUCATIONAL_CONTENT", status: submitForReview ? "PENDING_REVIEW" : "DRAFT", ...(draft.id && draft.updated_at ? { expected_version: draft.updated_at } : {}) };
    await action.run(signal => protectedRequest<{ story: Article; message: string }>(draft.id ? `${endpoint}${draft.id}/` : endpoint, {
      signal, method: draft.id ? "PATCH" : "POST", body: JSON.stringify(body),
    }), result => {
      const article = result.story;
      setSelected(article.id); setDraft({ id: article.id, title: article.title, description: article.description, updated_at: article.updated_at });
      query.reload(); setMessage(result.message);
    });
  }
  function submit(event: FormEvent) { event.preventDefault(); void save(false); }
  async function archive() {
    if (!draft?.id) return;
    await action.run(signal => protectedRequest(`${endpoint}${draft.id}/`, { signal, method: "DELETE" }), () => {
      setDraft(undefined); setSelected(undefined); query.reload(); setMessage("Draft archived.");
    });
  }

  return <div className="clinical clinical-stack">
    <ClinicalHeader title="Community articles" description="Create and manage educational articles under your verified professional profile." />
    <WorkspaceToast message={message} onDismiss={() => setMessage("")} />
    <ClinicalResult {...query} label="Loading your articles…">
      <div className="clinical-columns professional-article-layout">
        <Panel title="Your articles" icon={FileText} action={<Button onClick={startNew}><Plus size={16} />New article</Button>}>
          {query.data?.articles.length ? <ul className="clinical-list clinical-history">{query.data.articles.map(article => <li key={article.id}>
            <div className="clinical-titlebar"><strong>{article.title}</strong><span className="clinical-badge">{article.status.replaceAll("_", " ")}</span></div>
            {article.moderation_notes && <p className="clinical-observations">Moderator feedback: {article.moderation_notes}</p>}
            <Button variant="outline" onClick={() => choose(article)}>{article.status === "PUBLISHED" ? "View status" : "Edit draft"}</Button>
          </li>)}</ul> : <ClinicalEmpty title="No articles yet">Create an educational article to share it after platform moderation.</ClinicalEmpty>}
        </Panel>
        {draft ? <Panel title="Article editor and preview" icon={FileText}>
          {saved?.status === "PUBLISHED" || saved?.status === "ARCHIVED" ? <><p>This article is {saved.status.toLowerCase()} and can no longer be edited.</p>
            {saved.moderation_notes && <p className="clinical-observations">Moderator feedback: {saved.moderation_notes}</p>}
          </> : <form className="clinical-stack clinical-form" onSubmit={submit}>
            <label>Article title<input className="ds-control" required maxLength={255} value={draft.title} onChange={event => setDraft({ ...draft, title: event.currentTarget.value })} /></label>
            <label>Educational article<textarea className="ds-control" required minLength={10} maxLength={20000} rows={12} value={draft.description} onChange={event => setDraft({ ...draft, description: event.currentTarget.value })} /></label>
            {saved?.moderation_notes && <p className="clinical-observations">Moderator feedback: {saved.moderation_notes}</p>}
            <Feedback error={action.error} />
            <div className="clinical-actions"><Button type="submit" busy={action.busy}>Save draft</Button>
              <Button type="button" variant="secondary" disabled={action.busy || !draft.title.trim() || draft.description.trim().length < 10} onClick={() => void save(true)}>Submit for review</Button>
              {draft.id && <Button type="button" variant="ghost" disabled={action.busy} onClick={() => void archive()}>Archive draft</Button>}
            </div>
          </form>}
          <div className="professional-article-preview"><h3>Live preview</h3><article><p className="public-card-category">Educational article · {draft.title.trim() || "Untitled draft"}</p><p>{draft.description || "Your article preview will appear here as you write."}</p></article></div>
        </Panel> : <Panel title="Draft and review process" icon={FileText}><ClinicalEmpty title="Choose an article or start a draft">Your draft remains private until a moderator approves it. Feedback appears here if changes are requested.</ClinicalEmpty></Panel>}
      </div>
    </ClinicalResult>
  </div>;
}
