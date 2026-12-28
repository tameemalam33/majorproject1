const confirmationDeliveryText = /error sending confirmation email|could not send (?:the )?confirmation email/i;

export function authRedirectUrl(origin) {
  return `${new URL(origin).origin}/`;
}

export function authenticationDiagnostics(error, operation) {
  const status = Number.isInteger(error?.status) ? error.status : undefined;
  const rawCode = typeof error?.code === "string" ? error.code : "";
  const code = /^[a-z0-9_-]{1,64}$/i.test(rawCode) ? rawCode : undefined;
  return { operation, status, code };
}

export function authenticationFailure(error, operation) {
  const message = typeof error?.message === "string" ? error.message : "";
  const code = typeof error?.code === "string" ? error.code : "";
  const status = Number.isInteger(error?.status) ? error.status : undefined;

  if (operation === "signup" && confirmationDeliveryText.test(message)) {
    return {
      message: "Mediqo couldn’t send your confirmation email. Your account may have been created without confirmation. Don’t register again; request another confirmation email below.",
      reference: "AUTH-SIGNUP-EMAIL",
      canResendConfirmation: true,
    };
  }
  if (status === 429 || code === "over_email_send_rate_limit" || code === "over_request_rate_limit") {
    return {
      message: "Too many requests were made. Wait a little before trying again.",
      reference: "AUTH-RATE-LIMIT",
      canResendConfirmation: false,
    };
  }
  if (status >= 500) {
    return {
      message: "The authentication service is temporarily unavailable. Please try again later.",
      reference: "AUTH-SERVICE",
      canResendConfirmation: false,
    };
  }
  if (status === 0 || code === "network_error") {
    return {
      message: "Mediqo couldn’t reach the authentication service. Check your connection and try again.",
      reference: "AUTH-NETWORK",
      canResendConfirmation: false,
    };
  }
  if (operation === "login" && code === "email_not_confirmed") {
    return {
      message: "Confirm your email before signing in. Check your inbox or request another confirmation email.",
      reference: "AUTH-EMAIL-UNCONFIRMED",
      canResendConfirmation: true,
    };
  }
  if (operation === "login" && (code === "invalid_credentials" || code === "invalid_grant")) {
    return {
      message: "The email or password is incorrect. Check your details and try again.",
      reference: "AUTH-CREDENTIALS",
      canResendConfirmation: false,
    };
  }
  if (operation === "signup" && /already registered|user already exists/i.test(message)) {
    return {
      message: "An account may already exist for this address. Try signing in or request a password reset.",
      reference: "AUTH-ACCOUNT-EXISTS",
      canResendConfirmation: false,
    };
  }
  return {
    message: operation === "login"
      ? "We couldn’t sign you in. Check your details and try again."
      : "Mediqo couldn’t complete this request. Please try again later or contact support.",
    reference: "AUTH-REQUEST-FAILED",
    canResendConfirmation: false,
  };
}
