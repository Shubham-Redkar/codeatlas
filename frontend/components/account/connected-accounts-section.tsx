"use client";

import * as React from "react";
import { CheckCircle2, Info, KeyRound, Link2, Unlink } from "lucide-react";

import { GitHubIcon } from "@/components/github-icon";
import { GoogleIcon } from "@/components/google-icon";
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
import type { SupportedProvider } from "@/lib/types/account";

interface ConnectedAccountsSectionProps {
  primaryEmail: string;
  eligibility: AccountEligibility;
  isBusy: boolean;
  onConnectProvider: (provider: SupportedProvider) => void;
  onDisconnectProvider: (provider: SupportedProvider) => void;
}

export function ConnectedAccountsSection({
  primaryEmail,
  eligibility,
  isBusy,
  onConnectProvider,
  onDisconnectProvider,
}: ConnectedAccountsSectionProps) {
  const { googleIdentity, githubIdentity } = eligibility;

  return (
    <Card>
      <CardHeader className="pb-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base">
              Connected Authentication Methods
            </CardTitle>
            <CardDescription className="mt-1">
              All connected methods sign into the same CodeAtlas account and
              preserve repository ownership.
            </CardDescription>
          </div>
          <Badge variant="secondary">
            {eligibility.usableAuthMethodsCount}{" "}
            {eligibility.usableAuthMethodsCount === 1 ? "method" : "methods"}{" "}
            active
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {/* Email & Password row */}
        <div className="flex flex-col gap-3 rounded-lg border border-border bg-muted/20 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex min-w-0 items-start gap-3">
            <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground">
              <KeyRound className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-medium text-foreground">
                  Email &amp; Password
                </span>
                {eligibility.hasPassword ? (
                  <Badge
                    variant="outline"
                    className="gap-1 border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  >
                    <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                    Connected
                  </Badge>
                ) : (
                  <Badge variant="outline" className="text-muted-foreground">
                    Not configured
                  </Badge>
                )}
              </div>
              <p className="mt-0.5 truncate text-xs text-muted-foreground">
                {eligibility.hasPassword
                  ? `Sign in with ${primaryEmail} and your password`
                  : "No password configured for email sign-in"}
              </p>
            </div>
          </div>
        </div>

        {/* Google row */}
        <div className="rounded-lg border border-border bg-muted/20 p-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex min-w-0 items-start gap-3">
              <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border bg-background">
                <GoogleIcon className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-foreground">
                    Google
                  </span>
                  {eligibility.hasGoogle ? (
                    <Badge
                      variant="outline"
                      className="gap-1 border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    >
                      <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                      Connected
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-muted-foreground">
                      Not connected
                    </Badge>
                  )}
                  {googleIdentity?.is_email_verified && (
                    <Badge variant="outline" className="text-[11px]">
                      Verified email
                    </Badge>
                  )}
                </div>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">
                  {eligibility.hasGoogle
                    ? (googleIdentity?.provider_email ??
                      "Connected Google identity")
                    : "Link a Google account for OAuth sign-in"}
                </p>
              </div>
            </div>

            {eligibility.hasGoogle ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={isBusy || !eligibility.canUnlinkGoogle}
                onClick={() => onDisconnectProvider("google")}
                className="shrink-0 gap-1.5"
              >
                <Unlink className="h-3.5 w-3.5" aria-hidden="true" />
                Disconnect
              </Button>
            ) : (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={isBusy || !eligibility.canLinkGoogle}
                onClick={() => onConnectProvider("google")}
                className="shrink-0 gap-1.5"
              >
                <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                Connect Google
              </Button>
            )}
          </div>

          {!eligibility.hasGoogle && eligibility.linkGoogleRestriction && (
            <p className="mt-2.5 flex items-start gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{eligibility.linkGoogleRestriction}</span>
            </p>
          )}
          {eligibility.hasGoogle && eligibility.unlinkGoogleRestriction && (
            <p className="mt-2.5 flex items-start gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{eligibility.unlinkGoogleRestriction}</span>
            </p>
          )}
        </div>

        {/* GitHub row */}
        <div className="rounded-lg border border-border bg-muted/20 p-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex min-w-0 items-start gap-3">
              <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border bg-background text-foreground">
                <GitHubIcon className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-foreground">
                    GitHub
                  </span>
                  {eligibility.hasGitHub ? (
                    <Badge
                      variant="outline"
                      className="gap-1 border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    >
                      <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                      Connected
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-muted-foreground">
                      Not connected
                    </Badge>
                  )}
                  {githubIdentity?.is_email_verified && (
                    <Badge variant="outline" className="text-[11px]">
                      Verified email
                    </Badge>
                  )}
                </div>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">
                  {eligibility.hasGitHub
                    ? (githubIdentity?.provider_email ??
                      "Connected GitHub identity")
                    : "Link a GitHub account for OAuth sign-in"}
                </p>
              </div>
            </div>

            {eligibility.hasGitHub ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={isBusy || !eligibility.canUnlinkGitHub}
                onClick={() => onDisconnectProvider("github")}
                className="shrink-0 gap-1.5"
              >
                <Unlink className="h-3.5 w-3.5" aria-hidden="true" />
                Disconnect
              </Button>
            ) : (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={isBusy || !eligibility.canLinkGitHub}
                onClick={() => onConnectProvider("github")}
                className="shrink-0 gap-1.5"
              >
                <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                Connect GitHub
              </Button>
            )}
          </div>

          {!eligibility.hasGitHub && eligibility.linkGitHubRestriction && (
            <p className="mt-2.5 flex items-start gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{eligibility.linkGitHubRestriction}</span>
            </p>
          )}
          {eligibility.hasGitHub && eligibility.unlinkGitHubRestriction && (
            <p className="mt-2.5 flex items-start gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{eligibility.unlinkGitHubRestriction}</span>
            </p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
