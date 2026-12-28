export interface AuthenticationFailure {
  message: string;
  reference: string;
  canResendConfirmation: boolean;
}

export function authRedirectUrl(origin: string): string;
export function authenticationDiagnostics(
  error: unknown,
  operation: "signup" | "login" | "recover" | "reset" | "resend"
): { operation: string; status?: number; code?: string };

export function authenticationFailure(
  error: unknown,
  operation: "signup" | "login" | "recover" | "reset" | "resend"
): AuthenticationFailure;
