"use client";

import * as React from "react";
import { AlertTriangle, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { SupportedProvider } from "@/lib/types/account";

interface DisconnectIdentityDialogProps {
  open: boolean;
  provider: SupportedProvider | null;
  providerEmail: string | null;
  onConfirm: (provider: SupportedProvider) => void;
  onCancel: () => void;
}

const PROVIDER_NAMES: Record<SupportedProvider, string> = {
  google: "Google",
  github: "GitHub",
};

export function DisconnectIdentityDialog({
  open,
  provider,
  providerEmail,
  onConfirm,
  onCancel,
}: DisconnectIdentityDialogProps) {
  const cancelButtonRef = React.useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = React.useRef<HTMLElement | null>(null);

  React.useEffect(() => {
    if (!open) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;

    const timer = window.setTimeout(() => {
      cancelButtonRef.current?.focus();
    }, 0);

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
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
  }, [open, onCancel]);

  if (!open || !provider) return null;

  const providerName = PROVIDER_NAMES[provider];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onCancel();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="disconnect-dialog-title"
        aria-describedby="disconnect-dialog-description"
        className="w-full max-w-md rounded-xl border border-border bg-card p-6 text-card-foreground shadow-lg"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-destructive/10 text-destructive">
              <AlertTriangle className="h-5 w-5" aria-hidden="true" />
            </div>
            <h2
              id="disconnect-dialog-title"
              className="text-base font-semibold tracking-tight"
            >
              Disconnect {providerName}?
            </h2>
          </div>
          <button
            type="button"
            onClick={onCancel}
            aria-label="Close disconnect confirmation dialog"
            className="rounded-md p-1 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div
          id="disconnect-dialog-description"
          className="mt-3 space-y-2 text-sm text-muted-foreground"
        >
          <p>
            You will no longer be able to sign in to CodeAtlas using{" "}
            <span className="font-medium text-foreground">
              {providerEmail ?? providerName}
            </span>
            .
          </p>
          <p>
            Your repositories and account data remain unchanged. Other active
            refresh sessions will be revoked after verification.
          </p>
        </div>

        <div className="mt-6 flex items-center justify-end gap-2">
          <Button
            ref={cancelButtonRef}
            type="button"
            variant="ghost"
            onClick={onCancel}
          >
            Cancel
          </Button>
          <Button
            type="button"
            variant="destructive"
            onClick={() => onConfirm(provider)}
          >
            Continue to verification
          </Button>
        </div>
      </div>
    </div>
  );
}
