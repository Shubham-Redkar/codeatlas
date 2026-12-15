"use client";

import * as React from "react";
import { Info, KeyRound } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { AccountEligibility } from "@/lib/account/eligibility";

interface PasswordSectionProps {
  eligibility: AccountEligibility;
  onSetPasswordClick: () => void;
  onChangePasswordClick: () => void;
}

export function PasswordSection({
  eligibility,
  onSetPasswordClick,
  onChangePasswordClick,
}: PasswordSectionProps) {
  return (
    <Card>
      <CardHeader className="pb-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base">Password</CardTitle>
            <CardDescription className="mt-1">
              Manage email-and-password sign-in credentials for your account.
            </CardDescription>
          </div>
          {eligibility.hasPassword ? (
            <Badge
              variant="outline"
              className="border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
            >
              Configured
            </Badge>
          ) : (
            <Badge variant="outline" className="text-muted-foreground">
              Not configured
            </Badge>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-muted/20 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground">
              <KeyRound className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-medium text-foreground">
                {eligibility.hasPassword
                  ? "Password sign-in is enabled"
                  : "No password configured"}
              </p>
              <p className="mt-0.5 text-xs text-muted-foreground">
                {eligibility.hasPassword
                  ? "Changing your password will sign you out of your other devices."
                  : "Add a password to sign in with your primary email address as well."}
              </p>
            </div>
          </div>

          {eligibility.canChangePassword ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onChangePasswordClick}
              className="shrink-0"
            >
              Change password
            </Button>
          ) : (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={onSetPasswordClick}
              disabled={!eligibility.canSetPassword}
              className="shrink-0"
            >
              Set password
            </Button>
          )}
        </div>

        {!eligibility.hasPassword && eligibility.setPasswordRestriction && (
          <div
            role="note"
            className="flex items-start gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2.5 text-xs text-muted-foreground"
          >
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{eligibility.setPasswordRestriction}</span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
