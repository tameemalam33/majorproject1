import test from "node:test";
import assert from "node:assert/strict";
import { authRedirectUrl, authenticationDiagnostics, authenticationFailure } from "../src/lib/authErrors.mjs";

test("auth callbacks preserve localhost and 127.0.0.1 origins", () => {
  assert.equal(authRedirectUrl("http://localhost:5173"), "http://localhost:5173/");
  assert.equal(authRedirectUrl("http://127.0.0.1:5173"), "http://127.0.0.1:5173/");
});

test("signup email delivery errors are safe and offer an explicit resend", () => {
  const result = authenticationFailure({
    message: "Error sending confirmation email",
    status: 500,
    code: "unexpected_failure",
  }, "signup");

  assert.equal(result.canResendConfirmation, true);
  assert.match(result.message, /Don’t register again/);
  assert.doesNotMatch(result.message, /unexpected_failure|500/);
});

test("rate limits do not offer an immediate resend", () => {
  const result = authenticationFailure({ message: "provider detail", status: 429 }, "signup");
  assert.equal(result.canResendConfirmation, false);
  assert.match(result.message, /Wait a little/);
  assert.doesNotMatch(result.message, /provider detail/);
});

test("login distinguishes unconfirmed email from invalid credentials", () => {
  const unconfirmed = authenticationFailure({ code: "email_not_confirmed", status: 400 }, "login");
  assert.equal(unconfirmed.canResendConfirmation, true);
  assert.equal(unconfirmed.reference, "AUTH-EMAIL-UNCONFIRMED");
  const invalid = authenticationFailure({ code: "invalid_credentials", status: 400 }, "login");
  assert.equal(invalid.canResendConfirmation, false);
  assert.equal(invalid.reference, "AUTH-CREDENTIALS");
});

test("authentication service errors do not fall through to the generic request reference", () => {
  const result = authenticationFailure({ status: 503, code: "unexpected_failure" }, "login");
  assert.equal(result.reference, "AUTH-SERVICE");
  assert.match(result.message, /temporarily unavailable/);
});

test("network and account-exists failures are classified without provider text", () => {
  assert.equal(authenticationFailure({ status: 0 }, "login").reference, "AUTH-NETWORK");
  const existing = authenticationFailure({ message: "User already exists" }, "signup");
  assert.match(existing.message, /signing in or request a password reset/);
  assert.doesNotMatch(existing.message, /User already exists/);
});

test("diagnostics retain only safe status and error code fields", () => {
  const result = authenticationDiagnostics({
    status: 500,
    code: "unexpected_failure",
    message: "private email and provider response",
  }, "signup");
  assert.deepEqual(result, { operation: "signup", status: 500, code: "unexpected_failure" });
  assert.equal(authenticationDiagnostics({ code: "email@example.com" }, "signup").code, undefined);
});
