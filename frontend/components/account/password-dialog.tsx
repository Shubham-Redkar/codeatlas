"use client";

import * as React from "react";
import { AlertCircle, Eye, EyeOff, KeyRound, Loader2, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { changeAccountPassword, setInitialPassword } from "@/lib/api/account";
import { ApiClientError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth-context";
import type { ReauthenticateResponse } from "@/lib/types/account";

interface PasswordDialogProps {
  open: boolean;
  mode: "set" | "change";
  reauthProof: ReauthenticateResponse | null;
  onSuccess: (message: string) => void;
  onReauthRequired: () => void;
  onCancel: () => void;
}

function isProofExpired(proof: ReauthenticateResponse | null): boolean {
  if (!proof) return true;
  return proof.expires_in <= 0;
}

export function PasswordDialog(props: PasswordDialogProps) {
  if (!props.open) return null;
  return <PasswordDialogInner {...props} />;
}

function PasswordDialogInner({
  mode,
  reauthProof,
  onSuccess,
  onReauthRequired,
  onCancel,
}: PasswordDialogProps) {
  const { adoptAuthSession } = useAuth();
  const [currentPassword, setCurrentPassword] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [confirmPassword, setConfirmPassword] = React.useState("");
  const [showCurrentPassword, setShowCurrentPassword] = React.useState(false);
  const [showNewPassword, setShowNewPassword] = React.useState(false);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const firstInputRef = React.useRef<HTMLInputElement | null>(null);
  const previousFocusRef = React.useRef<HTMLElement | null>(null);

  React.useEffect(() => {
    previousFocusRef.current = document.activeElement as HTMLElement | null;

    const timer = window.setTimeout(() => {
      firstInputRef.current?.focus();
    }, 0);

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting) {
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
  }, [isSubmitting, onCancel]);

  const isSetMode = mode === "set";
  const title = isSetMode ? "Set account password" : "Change password";
  const description = isSetMode
    ? "Create a password so you can also sign in with your email address."
    : "Enter your current password and choose a new password. Changing your password will sign you out of your other devices.";

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);

    if (!isSetMode && !currentPassword) {
      setError("Please enter your current password.");
      return;
    }

    if (newPassword.length < 8) {
      setError("New password must be at least 8 characters long.");
      return;
    }

    if (newPassword.length > 128) {
      setError("New password must be 128 characters or fewer.");
      return;
    }

    if (newPassword !== confirmPassword) {
      setError("New password and confirmation do not match.");
      return;
    }

    if (isSetMode && (!reauthProof || isProofExpired(reauthProof))) {
      setError(
        "Your recent verification has expired. Please verify your identity again.",
      );
      onReauthRequired();
      return;
    }

    setIsSubmitting(true);
    try {
      const tokenResponse = isSetMode
        ? await setInitialPassword(
            { new_password: newPassword },
            reauthProof!.reauth_token,
          )
        : await changeAccountPassword({
            current_password: currentPassword,
            new_password: newPassword,
          });

      await adoptAuthSession(tokenResponse);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      onSuccess(
        isSetMode
          ? "Password configured for your account."
          : "Password updated. Other devices have been signed out.",
      );
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 429 && err.retryAfterSeconds) {
          setError(
            `${err.message} Please wait ${err.retryAfterSeconds} seconds before trying again.`,
          );
        } else if (
          isSetMode &&
          (err.status === 401 || err.status === 403) &&
          err.message.toLowerCase().includes("reauth")
        ) {
          setError(err.message);
          onReauthRequired();
        } else {
          setError(err.message);
        }
      } else {
        setError("Unable to update password. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isSubmitting) {
          onCancel();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="password-dialog-title"
        aria-describedby="password-dialog-description"
        className="w-full max-w-md rounded-xl border border-border bg-card p-6 text-card-foreground shadow-lg"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <KeyRound className="h-5 w-5" aria-hidden="true" />
            </div>
            <h2
              id="password-dialog-title"
              className="text-base font-semibold tracking-tight"
            >
              {title}
            </h2>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={isSubmitting}
            aria-label="Close password dialog"
            className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:opacity-50"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <p
          id="password-dialog-description"
          className="mt-2.5 text-sm text-muted-foreground"
        >
          {description}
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

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {!isSetMode && (
            <div className="space-y-1.5">
              <label
                htmlFor="current-password-input"
                className="block text-[13px] font-medium text-foreground"
              >
                Current password
              </label>
              <div className="relative">
                <Input
                  ref={firstInputRef}
                  id="current-password-input"
                  type={showCurrentPassword ? "text" : "password"}
                  value={currentPassword}
                  onChange={(event) => setCurrentPassword(event.target.value)}
                  autoComplete="current-password"
                  placeholder="Enter current password"
                  disabled={isSubmitting}
                  className="h-10 pr-10 text-sm"
                />
                <button
                  type="button"
                  onClick={() => setShowCurrentPassword((prev) => !prev)}
                  aria-label={
                    showCurrentPassword
                      ? "Hide current password"
                      : "Show current password"
                  }
                  className="absolute inset-y-0 right-0 flex items-center px-3 text-muted-foreground hover:text-foreground"
                >
                  {showCurrentPassword ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>
          )}

          <div className="space-y-1.5">
            <label
              htmlFor="new-password-input"
              className="block text-[13px] font-medium text-foreground"
            >
              New password
            </label>
            <div className="relative">
              <Input
                ref={isSetMode ? firstInputRef : undefined}
                id="new-password-input"
                type={showNewPassword ? "text" : "password"}
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                autoComplete="new-password"
                placeholder="At least 8 characters"
                disabled={isSubmitting}
                className="h-10 pr-10 text-sm"
              />
              <button
                type="button"
                onClick={() => setShowNewPassword((prev) => !prev)}
                aria-label={
                  showNewPassword ? "Hide new password" : "Show new password"
                }
                className="absolute inset-y-0 right-0 flex items-center px-3 text-muted-foreground hover:text-foreground"
              >
                {showNewPassword ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
            <p className="text-xs text-muted-foreground">
              Use 8 to 128 characters.
            </p>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="confirm-password-input"
              className="block text-[13px] font-medium text-foreground"
            >
              Confirm new password
            </label>
            <Input
              id="confirm-password-input"
              type={showNewPassword ? "text" : "password"}
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              autoComplete="new-password"
              placeholder="Re-enter new password"
              disabled={isSubmitting}
              className="h-10 text-sm"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="ghost"
              onClick={onCancel}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? (
                <>
                  <Loader2
                    className="h-4 w-4 animate-spin"
                    aria-hidden="true"
                  />
                  Saving...
                </>
              ) : isSetMode ? (
                "Set password"
              ) : (
                "Update password"
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
