"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertCircle, ArrowRight, Code2, Loader2 } from "lucide-react";

import { useAuth } from "@/lib/auth-context";
import { AuthBrandPanel } from "@/components/auth-brand-panel";
import { ThemeToggle } from "@/components/theme-toggle";

function CallbackContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { refresh } = useAuth();

  const errorParam = searchParams.get("error");
  const detailParam = searchParams.get("detail");
  const providerParam = searchParams.get("provider");

  const providerLabel = React.useMemo(() => {
    if (providerParam === "github" || errorParam?.startsWith("github_")) {
      return "GitHub";
    }
    if (providerParam === "google" || errorParam?.startsWith("google_")) {
      return "Google";
    }
    return null;
  }, [providerParam, errorParam]);

  const initialError = React.useMemo(() => {
    if (!errorParam) return null;
    if (errorParam === "account_collision") {
      return (
        detailParam ||
        "An account with this email address already exists. Please sign in with your email and password."
      );
    }
    if (errorParam === "github_access_denied") {
      return detailParam || "GitHub authorization was cancelled or denied.";
    }
    if (errorParam === "github_email_unavailable") {
      return detailParam || "No verified email found on your GitHub account. Please verify your email on GitHub to continue.";
    }
    return detailParam || "Authentication could not be completed. Please try again.";
  }, [errorParam, detailParam]);

  const [asyncError, setAsyncError] = React.useState<string | null>(null);

  const errorMessage = initialError || asyncError;
  const isError = Boolean(errorMessage);

  React.useEffect(() => {
    if (errorParam) {
      return;
    }

    let isMounted = true;
    async function completeAuth() {
      try {
        await refresh();
        if (isMounted) {
          router.replace("/");
        }
      } catch (err: unknown) {
        if (isMounted) {
          setAsyncError(
            err instanceof Error
              ? err.message
              : "Failed to establish authenticated session. Please try signing in again."
          );
        }
      }
    }

    completeAuth();

    return () => {
      isMounted = false;
    };
  }, [errorParam, refresh, router]);

  return (
    <div className="min-h-screen w-full grid lg:grid-cols-12 bg-background selection:bg-primary/20">
      {/* Left Panel: Product Identity & Capabilities (Desktop) */}
      <div className="hidden lg:block lg:col-span-7 xl:col-span-7 h-full">
        <AuthBrandPanel />
      </div>

      {/* Right Panel: Authentication Status */}
      <div className="col-span-12 lg:col-span-5 xl:col-span-5 flex flex-col justify-between min-h-screen p-6 sm:p-10 lg:p-12 relative overflow-hidden bg-background">
        {/* Subtle Ambient Lighting */}
        <div
          className="pointer-events-none absolute -top-32 -right-32 h-80 w-80 rounded-full bg-blue-600/10 dark:bg-blue-600/15 blur-3xl"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -bottom-32 -left-32 h-80 w-80 rounded-full bg-indigo-600/5 dark:bg-indigo-600/10 blur-3xl"
          aria-hidden="true"
        />

        {/* Top Header */}
        <div className="flex items-center justify-between w-full pb-4 sm:pb-6 relative z-10">
          <div className="flex lg:hidden items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-md shadow-primary/20 ring-1 ring-primary/40">
              <Code2 className="h-5 w-5" />
            </div>
            <div className="flex items-center gap-1.5">
              <span className="font-bold text-base tracking-tight text-foreground font-heading">
                CodeAtlas
              </span>
              <span className="rounded bg-primary/10 text-primary dark:bg-primary/20 px-1.5 py-0.5 text-[10px] font-mono font-medium">
                v1.0
              </span>
            </div>
          </div>
          <div className="hidden lg:block" />
          <ThemeToggle />
        </div>

        {/* Center Card */}
        <div className="w-full max-w-sm sm:max-w-md mx-auto my-auto py-8 px-6 sm:px-8 rounded-2xl border border-border/80 bg-card/90 dark:bg-[#111C30]/90 backdrop-blur-md shadow-card space-y-6 relative z-10 text-center">
          {!isError ? (
            <div className="space-y-4 py-6">
              <div className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-primary/10 dark:bg-primary/20 text-primary animate-pulse">
                <Loader2 className="h-6 w-6 animate-spin" />
              </div>
              <div className="space-y-1.5">
                <h1 className="text-xl font-bold tracking-tight text-foreground font-heading">
                  {providerLabel
                    ? `Completing ${providerLabel} Sign-In`
                    : "Completing Sign-In"}
                </h1>
                <p className="text-sm text-muted-foreground">
                  Validating your credentials and initializing your workspace...
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-5 text-left">
              <div className="space-y-2">
                <h1 className="text-2xl font-bold tracking-tight text-foreground font-heading">
                  Authentication issue
                </h1>
                <p className="text-sm text-muted-foreground">
                  {providerLabel
                    ? `We could not complete your sign-in with ${providerLabel}.`
                    : "We could not complete your sign-in."}
                </p>
              </div>

              <div
                role="alert"
                className="flex items-start gap-3 rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-xs text-destructive dark:bg-destructive/15 animate-in fade-in-50 duration-200"
              >
                <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <p className="font-semibold text-sm">Sign-In Failed</p>
                  <p className="text-destructive/90 leading-relaxed">{errorMessage}</p>
                </div>
              </div>

              <div className="pt-2 flex flex-col sm:flex-row gap-3">
                <Link
                  href="/login"
                  className="w-full h-10 rounded-xl bg-primary text-primary-foreground font-medium shadow-subtle hover:bg-primary/90 flex items-center justify-center gap-2 text-sm transition-colors"
                >
                  <span>Return to sign in</span>
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="pt-6 border-t border-border/40 text-center relative z-10">
          <p className="text-xs text-muted-foreground">
            CodeAtlas — Autonomous Code Intelligence Platform
          </p>
        </div>
      </div>
    </div>
  );
}

export default function AuthCallbackPage() {
  return (
    <React.Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-background">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
        </div>
      }
    >
      <CallbackContent />
    </React.Suspense>
  );
}
