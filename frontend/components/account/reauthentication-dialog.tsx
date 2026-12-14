"use client";

import * as React from "react";
import { AlertCircle, Eye, EyeOff, Loader2, ShieldCheck, X } from "lucide-react";

import { GoogleIcon } from "@/components/google-icon";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { type VerificationMethod } from "@/lib/account/eligibility";
import {
  reauthenticateWithPassword,
  startOAuthReauthentication,
} from "@/lib/api/account";
import { ApiClientError } from "@/lib/api/client";
import type {
  ReauthenticateResponse,
  ReauthPurpose,
  SupportedProvider,
} from "@/lib/types/account";

export const PENDING_REAUTH_INTENT_KEY = "codeatlas-pending-reauth";

export interface PendingReauthIntent {
  purpose: ReauthPurpose;
  target: SupportedProvider | null;
}

export function savePendingReauthIntent(intent: PendingReauthIntent): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(
      PENDING_REAUTH_INTENT_KEY,
      JSON.stringify(intent),
    );
  } catch {
    // Ignore storage unavailability; callback still handles status cleanly.
  }
}

export function consumePendingReauthIntent(): PendingReauthIntent | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(PENDING_REAUTH_INTENT_KEY);
    window.sessionStorage.removeItem(PENDING_REAUTH_INTENT_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PendingReauthIntent>;
    if (
      (parsed.purpose === "set_password" ||
        parsed.purpose === "link_identity" ||
        parsed.purpose === "unlink_identity") &&
      (parsed.target === "google" ||
        parsed.target === "github" ||
        parsed.target === null ||
        parsed.target === undefined)
    ) {
      return { purpose: parsed.purpose, target: parsed.target ?? null };
    }
    return null;
  } catch {
    return null;
  }
}

interface ReauthenticationDialogProps {
  open: boolean;
  purpose: ReauthPurpose;
  target: SupportedProvider | null;
  availableMethods: VerificationMethod[];
  title?: string;
  description?: string;
  onSuccess: (proof: ReauthenticateResponse) => void;
  onCancel: () => void;
}

const PURPOSE_LABELS: Record<ReauthPurpose, string> = {
  set_password: "Verify your identity to set a password",
  link_identity: "Verify your identity to connect a provider",
  unlink_identity: "Verify your identity to disconnect a provider",
};

export function ReauthenticationDialog(props: ReauthenticationDialogProps) {
  if (!props.open) return null;
  return <ReauthenticationDialogInner {...props} />;
}

function ReauthenticationDialogInner({
  purpose,
  target,
  availableMethods,
  title,
  description,
  onSuccess,
  onCancel,
}: ReauthenticationDialogProps) {
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [isStartingGoogle, setIsStartingGoogle] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const passwordInputRef = React.useRef<HTMLInputElement | null>(null);
  const closeButtonRef = React.useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = React.useRef<HTMLElement | null>(null);

  const hasPasswordMethod = availableMethods.includes("password");
  const hasGoogleMethod = availableMethods.includes("google");

  React.useEffect(() => {
    previousFocusRef.current = document.activeElement as HTMLElement | null;

    const timer = window.setTimeout(() => {
      if (hasPasswordMethod && passwordInputRef.current) {
        passwordInputRef.current.focus();
      } else {
        closeButtonRef.current?.focus();
      }
    }, 0);

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting && !isStartingGoogle) {
        event.preventDefault();
        onCancel();
      }
    };
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", handleKeyDown);
      previousFocusRef.current?.focus?.();
    };
  }, [hasPasswordMethod, isSubmitting, isStartingGoogle, onCancel]);

  const heading = title ?? PURPOSE_LABELS[purpose];
  const subtitle =
    description ??
    "This sensitive account action requires recent authentication within the last 5 minutes.";

  async function handlePasswordSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!password) {
      setError("Please enter your current password.");
      return;
    }

    setError(null);
    setIsSubmitting(true);
    try {
      const proof = await reauthenticateWithPassword({
        password,
        purpose,
        target,
      });
      setPassword("");
      onSuccess(proof);
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 429 && err.retryAfterSeconds) {
          setError(
            `${err.message} Please wait ${err.retryAfterSeconds} seconds before trying again.`,
          );
        } else {
          setError(err.message);
        }
      } else {
        setError("Unable to verify password. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleGoogleReauth() {
    setError(null);
    setIsStartingGoogle(true);
    try {
      savePendingReauthIntent({ purpose, target });
      const res = await startOAuthReauthentication("google", {
        purpose,
        target,
      });
      window.location.assign(res.authorization_url);
    } catch (err) {
      consumePendingReauthIntent();
      setIsStartingGoogle(false);
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("Unable to start Google verification. Please try again.");
      }
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      role="presentation"
      onClick={(event) => {
        if (
          event.target === event.currentTarget &&
          !isSubmitting &&
          !isStartingGoogle
        ) {
          onCancel();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="reauth-dialog-title"
        aria-describedby="reauth-dialog-description"
        className="w-full max-w-md rounded-xl border border-border bg-card p-6 text-card-foreground shadow-lg"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h2
                id="reauth-dialog-title"
                className="text-base font-semibold tracking-tight"
              >
                {heading}
              </h2>
            </div>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onCancel}
            disabled={isSubmitting || isStartingGoogle}
            aria-label="Close verification dialog"
            className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:opacity-50"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <p
          id="reauth-dialog-description"
          className="mt-2.5 text-sm text-muted-foreground"
        >
          {subtitle}
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2.5 text-sm text-destructive"
          >
            <AlertCircle
              className="mt-0.5 h-4 w-4 shrink-0"
              aria-hidden="true"
            />
            <span>{error}</span>
          </div>
        )}

        {availableMethods.length === 0 ? (
          <div className="mt-4 rounded-lg border border-border bg-muted/40 p-3 text-sm text-muted-foreground">
            No eligible recent-authentication method is available for this
            operation.
          </div>
        ) : (
          <div className="mt-5 space-y-4">
            {hasPasswordMethod && (
              <form onSubmit={handlePasswordSubmit} className="space-y-3">
                <div className="space-y-1.5">
                  <label
                    htmlFor="reauth-password-input"
                    className="block text-[13px] font-medium text-foreground"
                  >
                    Current password
                  </label>
                  <div className="relative">
                    <Input
                      ref={passwordInputRef}
                      id="reauth-password-input"
                      type={showPassword ? "text" : "password"}
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      autoComplete="current-password"
                      placeholder="Enter your password"
                      disabled={isSubmitting || isStartingGoogle}
                      className="h-10 pr-10 text-sm"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={
                        showPassword ? "Hide password" : "Show password"
                      }
                      className="absolute inset-y-0 right-0 flex items-center px-3 text-muted-foreground hover:text-foreground"
                    >
                      {showPassword ? (
                        <EyeOff className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Eye className="h-4 w-4" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                </div>
                <Button
                  type="submit"
                  className="h-10 w-full"
                  disabled={isSubmitting || isStartingGoogle}
                >
                  {isSubmitting ? (
                    <>
                      <Loader2
                        className="h-4 w-4 animate-spin"
                        aria-hidden="true"
                      />
                      Verifying...
                    </>
                  ) : (
                    "Verify with password"
                  )}
                </Button>
              </form>
            )}

            {hasPasswordMethod && hasGoogleMethod && (
              <div className="relative flex items-center py-1">
                <div className="grow border-t border-border" />
                <span className="mx-3 shrink text-xs uppercase tracking-wider text-muted-foreground">
                  or
                </span>
                <div className="grow border-t border-border" />
              </div>
            )}

            {hasGoogleMethod && (
              <Button
                type="button"
                variant="outline"
                className="h-10 w-full gap-2"
                onClick={handleGoogleReauth}
                disabled={isSubmitting || isStartingGoogle}
              >
                {isStartingGoogle ? (
                  <>
                    <Loader2
                      className="h-4 w-4 animate-spin"
                      aria-hidden="true"
                    />
                    Redirecting to Google...
                  </>
                ) : (
                  <>
                    <GoogleIcon className="h-4 w-4" />
                    Verify with Google
                  </>
                )}
              </Button>
            )}
          </div>
        )}

        <div className="mt-5 flex justify-end">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onCancel}
            disabled={isSubmitting || isStartingGoogle}
          >
            Cancel
          </Button>
        </div>
      </div>
    </div>
  );
}
