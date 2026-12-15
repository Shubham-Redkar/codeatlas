"use client";

import * as React from "react";
import { CheckCircle2, Loader2, Mail, ShieldCheck, User as UserIcon } from "lucide-react";

import { updateAccountProfile } from "@/lib/api/account";
import { ApiClientError } from "@/lib/api/client";
import type { UserResponse } from "@/lib/types/auth";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface ProfileSectionProps {
  user: UserResponse;
  onUserUpdated: (updated: UserResponse) => void;
}

export function ProfileSection({ user, onUserUpdated }: ProfileSectionProps) {
  const [trackedUserKey, setTrackedUserKey] = React.useState(
    `${user.id}:${user.display_name}`,
  );
  const [displayName, setDisplayName] = React.useState(user.display_name);
  const [isSaving, setIsSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [successMessage, setSuccessMessage] = React.useState<string | null>(null);

  const currentUserKey = `${user.id}:${user.display_name}`;
  if (trackedUserKey !== currentUserKey) {
    setTrackedUserKey(currentUserKey);
    setDisplayName(user.display_name);
    setError(null);
    setSuccessMessage(null);
  }

  const trimmed = displayName.trim();
  const isUnchanged = trimmed === user.display_name.trim();
  const isValid = trimmed.length >= 1 && trimmed.length <= 100;

  let validationError: string | null = null;
  if (trimmed.length === 0) {
    validationError = "Display name cannot be empty.";
  } else if (trimmed.length > 100) {
    validationError = "Display name must be 100 characters or fewer.";
  }

  const createdDateLabel = React.useMemo(() => {
    try {
      return new Intl.DateTimeFormat(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
      }).format(new Date(user.created_at));
    } catch {
      return user.created_at;
    }
  }, [user.created_at]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isValid || isUnchanged || isSaving) return;

    setIsSaving(true);
    setError(null);
    setSuccessMessage(null);

    try {
      const updated = await updateAccountProfile({ display_name: trimmed });
      onUserUpdated(updated);
      setDisplayName(updated.display_name);
      setSuccessMessage("Profile display name updated.");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("Unable to update profile right now. Please try again.");
      }
    } finally {
      setIsSaving(false);
    }
  };

  const initials = (user.display_name.trim() || user.email).charAt(0).toUpperCase();

  return (
    <Card className="border-border/80 shadow-subtle">
      <CardHeader className="pb-4">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3.5 min-w-0">
            <div
              aria-hidden="true"
              className="h-11 w-11 rounded-full bg-primary/15 text-primary flex items-center justify-center font-semibold text-base shrink-0 ring-1 ring-primary/25"
            >
              {initials}
            </div>
            <div className="min-w-0">
              <CardTitle className="text-base font-semibold tracking-tight">
                Profile Information
              </CardTitle>
              <CardDescription className="text-xs mt-0.5">
                Manage your CodeAtlas display name and review your account identity.
              </CardDescription>
            </div>
          </div>
          <Badge variant="secondary" className="text-[11px] font-normal shrink-0">
            Joined {createdDateLabel}
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="space-y-5">
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label
              htmlFor="account-display-name"
              className="text-xs font-medium text-foreground flex items-center gap-1.5"
            >
              <UserIcon className="h-3.5 w-3.5 text-muted-foreground" />
              Display name
            </label>
            <div className="flex flex-col sm:flex-row gap-2.5">
              <Input
                id="account-display-name"
                name="display_name"
                type="text"
                autoComplete="name"
                value={displayName}
                onChange={(e) => {
                  setDisplayName(e.target.value);
                  if (error) setError(null);
                  if (successMessage) setSuccessMessage(null);
                }}
                maxLength={120}
                disabled={isSaving}
                aria-invalid={Boolean(validationError || error)}
                aria-describedby="display-name-hint"
                className="h-9 text-sm flex-1"
              />
              <Button
                type="submit"
                size="sm"
                disabled={isSaving || isUnchanged || !isValid}
                className="h-9 px-4 shrink-0 cursor-pointer"
              >
                {isSaving ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin mr-1.5" />
                    Saving...
                  </>
                ) : (
                  "Save changes"
                )}
              </Button>
            </div>
            <p id="display-name-hint" className="text-xs text-muted-foreground">
              {validationError ? (
                <span className="text-destructive">{validationError}</span>
              ) : (
                "1 to 100 characters. Shown across your workspace."
              )}
            </p>
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
            >
              {error}
            </div>
          )}

          {successMessage && (
            <div
              role="status"
              className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-600 dark:text-emerald-400 flex items-center gap-2"
            >
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              <span>{successMessage}</span>
            </div>
          )}
        </form>

        <div className="pt-4 border-t border-border/70 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="account-primary-email"
              className="text-xs font-medium text-foreground flex items-center gap-1.5"
            >
              <Mail className="h-3.5 w-3.5 text-muted-foreground" />
              Primary account email
            </label>
            {user.is_verified && (
              <Badge
                variant="outline"
                className="text-[11px] font-medium border-emerald-500/30 text-emerald-600 dark:text-emerald-400 bg-emerald-500/5 gap-1"
              >
                <ShieldCheck className="h-3 w-3" />
                Verified
              </Badge>
            )}
          </div>
          <Input
            id="account-primary-email"
            type="email"
            value={user.email}
            readOnly
            disabled
            className="h-9 text-sm bg-muted/50 text-foreground/85 disabled:opacity-100 cursor-not-allowed"
          />
          <p className="text-xs text-muted-foreground">
            Primary email addresses are read-only and cannot be changed in this version.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
