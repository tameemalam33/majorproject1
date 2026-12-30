import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Session } from "@supabase/supabase-js";
import { Button } from "../../components/ui";
import { workspacePath, isRole } from "../../app/routes";
import { API_URL } from "../../lib/api";
import { responseError } from "../../lib/protectedResource";
import { supabase } from "../../lib/supabase";
import { authenticationDiagnostics, authenticationFailure } from "../../lib/authErrors.mjs";
import { ClinicalHeader, Feedback } from "../clinical/ClinicalUI";

export default function StaffInvitation() {
  const [token, setToken] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get("token") ?? "");
  const [session, setSession] = useState<Session | null>();
  const [creating, setCreating] = useState(false);
  const [professional, setProfessional] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [confirmationEmail, setConfirmationEmail] = useState("");
  const [resending, setResending] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const controller = useRef<AbortController>(null);

  useEffect(() => {
    const abort = new AbortController();
    controller.current = abort;
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => { abort.abort(); subscription.unsubscribe(); };
  }, []);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = window.setTimeout(() => setResendCooldown(value => Math.max(0, value - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [resendCooldown]);

  async function resendConfirmation() {
    if (!confirmationEmail || busy || resending || resendCooldown > 0) return;
    setResending(true);
    setError("");
    try {
      const { error: failure } = await supabase.auth.resend({
        type: "signup",
        email: confirmationEmail,
        options: { emailRedirectTo: window.location.origin + "/staff-invitation" },
      });
      if (failure) throw failure;
      setMessage("If this address can receive the invitation confirmation email, a new link will arrive shortly.");
    } catch (failure) {
      console.warn("Mediqo staff invitation confirmation resend failed", authenticationDiagnostics(failure, "resend"));
      const safe = authenticationFailure(failure, "resend");
      setError(`${safe.message} (Reference: ${safe.reference})`);
    } finally {
      setResending(false);
      setResendCooldown(60);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const signal = controller.current?.signal;
    if (!signal || busy || !token.trim()) return;
    const form = new FormData(event.currentTarget);
    const get = (name: string) => String(form.get(name) ?? "").trim();
    setBusy(true);
    setMessage("");
    setError("");
    setConfirmationEmail("");
    let authOperation: "signup" | "login" | undefined;
    try {
      if (session) {
        const response = await fetch(API_URL + "/staff-invitations/accept/", {
          method: "POST", signal, cache: "no-store",
          headers: { Authorization: "Bearer " + session.access_token, "Content-Type": "application/json" },
          body: JSON.stringify({
            token: token.trim(), full_name: get("full_name"), ...(professional ? {
              qualification: get("qualification"), license_number: get("license_number"), specialization: get("specialization"),
            } : {}),
          }),
        });
        const data = await response.json().catch(() => null);
        if (!response.ok) throw new Error(responseError(data, "The invitation could not be accepted."));
        if (!isRole(data?.role) || !Number.isSafeInteger(data?.organization_id)) throw new Error("Membership could not be verified.");
        signal.throwIfAborted();
        window.location.replace(workspacePath(data.role, "overview", data.organization_id));
        return;
      }
      const credentials = { email: get("email"), password: String(form.get("password") ?? "") };
      if (creating) {
        authOperation = "signup";
        const { data, error: failure } = await supabase.auth.signUp({
          ...credentials,
          options: { emailRedirectTo: window.location.origin + "/staff-invitation" },
        });
        if (failure) throw failure;
        if (!signal.aborted && !data.session) {
          setConfirmationEmail(credentials.email);
          setMessage("Confirm your email, then reopen your original invitation link.");
        }
      } else {
        authOperation = "login";
        const { error: failure } = await supabase.auth.signInWithPassword(credentials);
        if (failure) throw failure;
      }
    } catch (failure) {
      if (!signal.aborted && authOperation) {
        console.warn("Mediqo staff invitation authentication failed", authenticationDiagnostics(failure, authOperation));
        const safe = authenticationFailure(failure, authOperation);
        if (safe.canResendConfirmation && authOperation === "signup") setConfirmationEmail(get("email"));
        setError(`${safe.message} (Reference: ${safe.reference})`);
      } else if (!signal.aborted) {
        setError(failure instanceof Error ? failure.message : "Could not continue with the invitation.");
      }
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  return <section className="ds-card clinical clinical-panel clinical-stack" style={{ width: "min(100%, 38rem)" }}>
    <ClinicalHeader title="Join an organization" description="Use the email address that received your staff invitation." />
    {session === undefined ? <p role="status">Checking your sessionâ€¦</p> : <form className="clinical-stack" onSubmit={submit}>
      <label>Invitation code<input className="ds-control" value={token} onChange={event => setToken(event.target.value)}
        required maxLength={512} autoComplete="off" spellCheck={false} disabled={busy} /></label>
      {session ? <>
        <p>Signed in as {session.user.email}</p>
        <label>Full name<input className="ds-control" name="full_name" maxLength={150} autoComplete="name" disabled={busy} /></label>
        <label className="clinical-checkbox"><input type="checkbox" checked={professional} disabled={busy}
          onChange={event => setProfessional(event.target.checked)} />Add credentials for a new doctor or nurse account</label>
        {professional && <>
          <label>Qualification<input className="ds-control" name="qualification" required maxLength={150} disabled={busy} /></label>
          <label>License number<input className="ds-control" name="license_number" required maxLength={100} disabled={busy} /></label>
          <label>Specialization (for doctors)<input className="ds-control" name="specialization" maxLength={100} disabled={busy} /></label>
        </>}
      </> : <>
        <label>Email address<input className="ds-control" name="email" type="email" required autoComplete="email" disabled={busy} /></label>
        <label>Password<input className="ds-control" name="password" type="password" required minLength={6}
          autoComplete={creating ? "new-password" : "current-password"} disabled={busy} /></label>
      </>}
      <Feedback error={error} message={message} />
      {!session && confirmationEmail && <Button type="button" variant="outline" disabled={busy || resending || resendCooldown > 0}
        onClick={() => void resendConfirmation()}>
        {resending ? "Sending confirmation email..." : resendCooldown > 0
          ? `Request another confirmation email in ${resendCooldown}s` : "Resend confirmation email"}
      </Button>}
      <div className="clinical-actions">
        <Button type="submit" busy={busy}>{session ? "Accept invitation" : creating ? "Create account" : "Sign in"}</Button>
        {session ? <Button variant="outline" disabled={busy} onClick={() => {
          void supabase.auth.signOut({ scope: "local" }).then(({ error: failure }) => {
            if (failure) setError("Could not sign out. Check your connection and try again.");
          });
        }}>Use a different account</Button> : <Button variant="outline" disabled={busy}
          onClick={() => { setError(""); setMessage(""); setConfirmationEmail(""); setResendCooldown(0); setCreating(value => !value); }}>
          {creating ? "Sign in to an existing account" : "Create an account for this invitation"}
        </Button>}
      </div>
    </form>}
  </section>;
}
