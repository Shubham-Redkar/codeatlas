"use client";

import * as React from "react";
import { AlertCircle, CheckCircle2, Loader2, RefreshCw } from "lucide-react";

import { ConnectedAccountsSection } from "@/components/account/connected-accounts-section";
import { DisconnectIdentityDialog } from "@/components/account/disconnect-identity-dialog";
import { PasswordDialog } from "@/components/account/password-dialog";
import { ProfileSection } from "@/components/account/profile-section";
import {
  consumePendingReauthIntent,
  ReauthenticationDialog,
} from "@/components/account/reauthentication-dialog";
import { PasswordSection } from "@/components/account/password-section";
import { Button } from "@/components/ui/button";
import {
  deriveAccountEligibility,
  getAvailableVerificationMethods,
} from "@/lib/account/eligibility";
import {
  exchangeOAuthReauthHandoff,
  getAccountIdentities,
  startIdentityLinking,
  unlinkIdentity,
} from "@/lib/api/account";
import { ApiClientError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth-context";
import type {
  AccountIdentitiesResponse,
  ReauthenticateResponse,
  ReauthPurpose,
  SupportedProvider,
} from "@/lib/types/account";

interface ReauthChallengeState {
  purpose: ReauthPurpose;
  target: SupportedProvider | null;
}

const REAUTH_REASON_MESSAGES: Record<string, string> = {
  missing_auth_time:
    "Google did not provide a fresh authentication timestamp (auth_time). Fresh verification is required for this action.",
  stale_auth_time:
    "Your Google sign-in session is older than 5 minutes. Please sign in freshly with Google and try again.",
  invalid_auth_time:
    "Google returned an invalid authentication timestamp. Please try again.",
  future_auth_time:
    "Google returned a future authentication timestamp outside clock tolerance. Please try again.",
  subject_mismatch:
    "The Google account you verified with does not match the Google identity linked to this CodeAtlas account.",
  session_or_identity_invalid:
    "Your session or linked Google identity is no longer active. Please sign in again.",
  provider_denied: "Google verification was cancelled.",
  replayed_state:
    "This verification request was already processed or expired. Please try again.",
};

function cleanSettingsCallbackUrl(): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const keysToDelete = [
    "reauth_status",
    "link_status",
    "provider",
    "message",
    "error",
    "reason",
  ];
  let changed = false;
  for (const key of keysToDelete) {
    if (url.searchParams.has(key)) {
      url.searchParams.delete(key);
      changed = true;
    }
  }
  if (!url.searchParams.get("section")) {
    url.searchParams.set("section", "settings");
    changed = true;
  }
  if (changed) {
    const nextUrl = `${url.pathname}${url.search}${url.hash}`;
    window.history.replaceState(null, "", nextUrl);
  }
}

export function AccountSettings() {
  const { user } = useAuth();
  if (!user) return null;
  return <AccountSettingsInner key={user.id} />;
}

function AccountSettingsInner() {
  const { user, adoptAuthSession, refresh, updateUser } = useAuth();
  const [identities, setIdentities] =
    React.useState<AccountIdentitiesResponse | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [isMutating, setIsMutating] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [statusBanner, setStatusBanner] = React.useState<{
    kind: "success" | "error";
    message: string;
  } | null>(null);

  const [reauthChallenge, setReauthChallenge] =
    React.useState<ReauthChallengeState | null>(null);
  const [passwordDialogState, setPasswordDialogState] = React.useState<{
    mode: "set" | "change";
    proof: ReauthenticateResponse | null;
  } | null>(null);
  const [disconnectProvider, setDisconnectProvider] =
    React.useState<SupportedProvider | null>(null);

  const processedCallbackRef = React.useRef(false);
  const identitiesSeqRef = React.useRef(0);
  const isMountedRef = React.useRef(true);

  React.useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const loadIdentities = React.useCallback(async () => {
    const reqSeq = ++identitiesSeqRef.current;
    setLoadError(null);
    setIsLoading(true);
    try {
      const data = await getAccountIdentities();
      if (!isMountedRef.current || reqSeq !== identitiesSeqRef.current) {
        return;
      }
      setIdentities(data);
    } catch (err) {
      if (!isMountedRef.current || reqSeq !== identitiesSeqRef.current) {
        return;
      }
      if (err instanceof ApiClientError) {
        setLoadError(err.message);
      } else {
        setLoadError("Unable to load authentication methods.");
      }
    } finally {
      if (isMountedRef.current && reqSeq === identitiesSeqRef.current) {
        setIsLoading(false);
      }
    }
  }, []);

  const executeAuthorizedAction = React.useCallback(
    async (proof: ReauthenticateResponse) => {
      if (proof.purpose === "set_password") {
        setPasswordDialogState({ mode: "set", proof });
        return;
      }

      if (
        proof.purpose === "link_identity" &&
        (proof.target === "google" || proof.target === "github")
      ) {
        setIsMutating(true);
        setStatusBanner(null);
        try {
          const res = await startIdentityLinking(
            proof.target,
            proof.reauth_token,
          );
          window.location.assign(res.authorization_url);
        } catch (err) {
          setIsMutating(false);
          setStatusBanner({
            kind: "error",
            message:
              err instanceof ApiClientError
                ? err.message
                : "Unable to start provider linking.",
          });
        }
        return;
      }

      if (
        proof.purpose === "unlink_identity" &&
        (proof.target === "google" || proof.target === "github")
      ) {
        setIsMutating(true);
        setStatusBanner(null);
        try {
          const tokenResponse = await unlinkIdentity(
            proof.target,
            proof.reauth_token,
          );
          await adoptAuthSession(tokenResponse);
          await loadIdentities();
          const label = proof.target === "google" ? "Google" : "GitHub";
          setStatusBanner({
            kind: "success",
            message: `${label} identity disconnected from your account.`,
          });
        } catch (err) {
          setStatusBanner({
            kind: "error",
            message:
              err instanceof ApiClientError
                ? err.message
                : "Unable to disconnect provider identity.",
          });
        } finally {
          setIsMutating(false);
        }
      }
    },
    [adoptAuthSession, loadIdentities],
  );

  React.useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadIdentities();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadIdentities]);

  React.useEffect(() => {
    if (typeof window === "undefined" || processedCallbackRef.current) return;
    const params = new URLSearchParams(window.location.search);
    const reauthStatus = params.get("reauth_status");
    const linkStatus = params.get("link_status");

    if (!reauthStatus && !linkStatus) return;
    processedCallbackRef.current = true;

    const providerParam = params.get("provider");
    const reasonParam = params.get("reason");
    const messageParam = params.get("message") || params.get("error");

    cleanSettingsCallbackUrl();

    if (reauthStatus === "success") {
      consumePendingReauthIntent();
      void (async () => {
        setIsMutating(true);
        try {
          const proof = await exchangeOAuthReauthHandoff();
          setIsMutating(false);
          await executeAuthorizedAction(proof);
        } catch (err) {
          setIsMutating(false);
          setStatusBanner({
            kind: "error",
            message:
              err instanceof ApiClientError
                ? err.message
                : "Unable to complete Google verification.",
          });
        }
      })();
      return;
    }

    if (reauthStatus === "error") {
      consumePendingReauthIntent();
      const friendlyReason = reasonParam
        ? REAUTH_REASON_MESSAGES[reasonParam]
        : undefined;
      queueMicrotask(() => {
        setStatusBanner({
          kind: "error",
          message:
            messageParam ??
            friendlyReason ??
            "Google verification did not complete. Please try again.",
        });
      });
      return;
    }

    if (linkStatus === "success") {
      const label =
        providerParam === "google"
          ? "Google"
          : providerParam === "github"
            ? "GitHub"
            : "Provider";
      void (async () => {
        await refresh();
        await loadIdentities();
        setStatusBanner({
          kind: "success",
          message: `${label} account connected to your CodeAtlas profile.`,
        });
      })();
      return;
    }

    if (linkStatus === "error") {
      queueMicrotask(() => {
        setStatusBanner({
          kind: "error",
          message:
            messageParam ??
            "Unable to connect provider identity. Please try again.",
        });
      });
    }
  }, [executeAuthorizedAction, loadIdentities, refresh]);

  const eligibility = React.useMemo(
    () => (identities ? deriveAccountEligibility(identities) : null),
    [identities],
  );

  const reauthAvailableMethods = React.useMemo(() => {
    if (!eligibility || !reauthChallenge) return [];
    return getAvailableVerificationMethods(
      eligibility,
      reauthChallenge.purpose,
      reauthChallenge.target,
    );
  }, [eligibility, reauthChallenge]);

  if (!user) {
    return null;
  }

  return (
    <div className="mx-auto w-full max-w-4xl min-w-0 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-foreground">
            Account Settings
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Manage your profile, password credentials, and connected OAuth
            identities.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => void loadIdentities()}
          disabled={isLoading || isMutating}
          className="gap-1.5"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          Refresh
        </Button>
      </div>

      {statusBanner && (
        <div
          role={statusBanner.kind === "error" ? "alert" : "status"}
          className={
            statusBanner.kind === "error"
              ? "flex items-start gap-2.5 rounded-lg border border-destructive/40 bg-destructive/10 px-4 py-3 text-sm text-destructive"
              : "flex items-start gap-2.5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700 dark:text-emerald-300"
          }
        >
          {statusBanner.kind === "error" ? (
            <AlertCircle
              className="mt-0.5 h-4 w-4 shrink-0"
              aria-hidden="true"
            />
          ) : (
            <CheckCircle2
              className="mt-0.5 h-4 w-4 shrink-0"
              aria-hidden="true"
            />
          )}
          <span>{statusBanner.message}</span>
        </div>
      )}

      <ProfileSection
        user={user}
        onUserUpdated={(updated) => {
          updateUser(updated);
          setStatusBanner({
            kind: "success",
            message: "Display name updated.",
          });
        }}
      />

      {isLoading && !identities ? (
        <div className="flex items-center justify-center rounded-xl border border-border bg-card p-10 text-sm text-muted-foreground">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" />
          Loading authentication methods...
        </div>
      ) : loadError && !identities ? (
        <div
          role="alert"
          className="flex flex-col items-start justify-between gap-3 rounded-xl border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive sm:flex-row sm:items-center"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{loadError}</span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void loadIdentities()}
          >
            Retry
          </Button>
        </div>
      ) : eligibility ? (
        <>
          <PasswordSection
            eligibility={eligibility}
            onSetPasswordClick={() => {
              setStatusBanner(null);
              setReauthChallenge({
                purpose: "set_password",
                target: null,
              });
            }}
            onChangePasswordClick={() => {
              setStatusBanner(null);
              setPasswordDialogState({ mode: "change", proof: null });
            }}
          />

          <ConnectedAccountsSection
            primaryEmail={user.email}
            eligibility={eligibility}
            isBusy={isMutating}
            onConnectProvider={(provider) => {
              setStatusBanner(null);
              setReauthChallenge({
                purpose: "link_identity",
                target: provider,
              });
            }}
            onDisconnectProvider={(provider) => {
              setStatusBanner(null);
              setDisconnectProvider(provider);
            }}
          />
        </>
      ) : null}

      <ReauthenticationDialog
        open={Boolean(reauthChallenge)}
        purpose={reauthChallenge?.purpose ?? "link_identity"}
        target={reauthChallenge?.target ?? null}
        availableMethods={reauthAvailableMethods}
        onSuccess={(proof) => {
          setReauthChallenge(null);
          void executeAuthorizedAction(proof);
        }}
        onCancel={() => setReauthChallenge(null)}
      />

      <PasswordDialog
        open={Boolean(passwordDialogState)}
        mode={passwordDialogState?.mode ?? "change"}
        reauthProof={passwordDialogState?.proof ?? null}
        onSuccess={(message) => {
          setPasswordDialogState(null);
          setStatusBanner({ kind: "success", message });
          void loadIdentities();
        }}
        onReauthRequired={() => {
          setPasswordDialogState(null);
          setReauthChallenge({
            purpose: "set_password",
            target: null,
          });
        }}
        onCancel={() => setPasswordDialogState(null)}
      />

      <DisconnectIdentityDialog
        open={Boolean(disconnectProvider)}
        provider={disconnectProvider}
        providerEmail={
          disconnectProvider === "google"
            ? (eligibility?.googleIdentity?.provider_email ?? null)
            : disconnectProvider === "github"
              ? (eligibility?.githubIdentity?.provider_email ?? null)
              : null
        }
        onConfirm={(provider) => {
          setDisconnectProvider(null);
          setReauthChallenge({
            purpose: "unlink_identity",
            target: provider,
          });
        }}
        onCancel={() => setDisconnectProvider(null)}
      />
    </div>
  );
}
