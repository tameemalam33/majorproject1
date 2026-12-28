import { useState, type FormEvent } from "react";
import { API_URL } from "../../lib/api";
import { Button } from "../../components/ui";
import { PublicLink } from "./PublicLayout";

export default function OrganizationClarification({ applicationId }: { applicationId: number }) {
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");

  async function respond(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const token = String(form.get("token") ?? "").trim();
    const message = String(form.get("message") ?? "").trim();
    if (!token || !message || message.length > 2000) {
      setError("Enter the one-time token from the email and a response up to 2,000 characters.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/organization/applications/${applicationId}/clarification/`, {
        method: "POST", credentials: "omit", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, message }),
      });
      const result = await response.json().catch(() => null);
      if (!response.ok) throw new Error(result?.error || "The response could not be submitted. Check that the token has not expired.");
      setSubmitted(true);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The response could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <section className="public-intro"><div className="public-container">
      <nav className="public-breadcrumb" aria-label="Breadcrumb"><PublicLink href="/">Home</PublicLink><span aria-hidden="true">/</span><span aria-current="page">Application clarification</span></nav>
      <h1>Organization application clarification</h1>
      <p>Enter the one-time token from the Mediqo email to submit the requested information.</p>
    </div></section>
    <section className="public-container public-section application-layout" aria-label="Organization clarification response">
      {submitted ? <section className="public-status ds-card"><h2>Response received</h2><p role="status">Your clarification response was received by Mediqo.</p>
        <PublicLink href="/" className="public-text-link">Return to Mediqo</PublicLink></section> :
        <form className="ds-card application-form" onSubmit={respond}>
          <label>One-time response token<input className="ds-control" name="token" type="password" autoComplete="off" required maxLength={200} /></label>
          <label>Response<textarea className="ds-control" name="message" required maxLength={2000} rows={6} /></label>
          <p>The token expires after seven days and works once. Submit only the information requested for this application.</p>
          {error && <p className="public-form-error" role="alert">{error}</p>}
          <Button type="submit" busy={busy}>Submit response</Button>
        </form>}
    </section>
  </>;
}
