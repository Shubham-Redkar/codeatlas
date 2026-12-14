"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  Check,
  Code2,
  Eye,
  EyeOff,
  Lock,
  Mail,
  User,
} from "lucide-react";

import { useAuth } from "@/lib/auth-context";
import { AuthBrandPanel } from "@/components/auth-brand-panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ThemeToggle } from "@/components/theme-toggle";
import { GoogleIcon } from "@/components/google-icon";
import { GitHubIcon } from "@/components/github-icon";

export default function RegisterPage() {
  const router = useRouter();
  const { register, isAuthenticated, isLoading } = useAuth();

  const [displayName, setDisplayName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [confirmPassword, setConfirmPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = React.useState(false);
  const [errorMessage, setErrorMessage] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);

  // If already authenticated, redirect to workspace root
  React.useEffect(() => {
    if (!isLoading && isAuthenticated) {
      router.replace("/");
    }
  }, [isLoading, isAuthenticated, router]);

  // Client-side password validation rules
  const hasMinLength = password.length >= 8;
  const hasDigit = /\d/.test(password);
  const hasLetter = /[a-zA-Z]/.test(password);
  const isPasswordValid = hasMinLength && hasDigit && hasLetter;
  const doPasswordsMatch = password === confirmPassword && confirmPassword.length > 0;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (isSubmitting) return;

    setErrorMessage(null);

    if (!displayName.trim()) {
      setErrorMessage("Please enter your name.");
      return;
    }

    if (!isPasswordValid) {
      setErrorMessage(
        "Password must be at least 8 characters long and contain at least one letter and one number."
      );
      return;
    }

    if (password !== confirmPassword) {
      setErrorMessage("Passwords do not match. Please re-enter your password.");
      return;
    }

    setIsSubmitting(true);

    try {
      await register({
        email,
        password,
        display_name: displayName.trim(),
      });
      router.replace("/");
    } catch (err: unknown) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Registration failed. An account with this email may already exist."
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen lg:min-h-dvh w-full grid grid-cols-1 lg:grid-cols-[45%_55%] bg-background selection:bg-primary/20 overflow-x-hidden">
      {/* Left Branding Panel (~45% on desktop, full-height aside) */}
      <AuthBrandPanel />

      {/* Right Panel: Authentication Form (~55% on desktop, clean standalone form) */}
      <main
        data-testid="auth-main-panel"
        className="relative min-w-0 w-full flex flex-col justify-between min-h-screen lg:min-h-dvh px-6 py-4 sm:px-10 sm:py-5 lg:px-12 lg:py-4 xl:px-14 xl:py-5 2xl:px-20 2xl:py-8 overflow-y-auto overflow-x-hidden bg-background"
      >
        {/* Contained Subtle Ambient Lighting */}
        <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
          <div className="absolute -top-24 -right-24 h-72 w-72 rounded-full bg-blue-600/10 dark:bg-blue-600/15 blur-3xl" />
          <div className="absolute -bottom-24 -left-24 h-72 w-72 rounded-full bg-indigo-600/5 dark:bg-indigo-600/10 blur-3xl" />
        </div>

        {/* Top Header: Mobile Brand & Theme Toggle */}
        <div className="flex items-center justify-between w-full pb-2 relative z-10 shrink-0">
          {/* Brand header visible on smaller viewports */}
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

          {/* Theme Toggle aligned top-right */}
          <ThemeToggle />
        </div>

        {/* Center Form Container (Centered Form on Desktop, No Floating Card, 370px Max Width) */}
        <div className="w-full max-w-[370px] mx-auto my-auto py-1 sm:py-2 relative z-10">
          <div className="text-left">
            <h1 className="text-[26px] font-semibold tracking-tight text-foreground font-heading leading-tight">
              Create your account
            </h1>
            <p className="text-sm text-muted-foreground mt-1 leading-normal">
              Start indexing and analyzing codebases with verified AST citations
            </p>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-destructive/30 bg-destructive/10 p-2.5 text-xs text-destructive dark:bg-destructive/15 mt-2.5 animate-in fade-in-50 duration-200"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <div className="space-y-0.5">
                <p className="font-semibold">Registration failed</p>
                <p className="text-destructive/90">{errorMessage}</p>
              </div>
            </div>
          )}

          {/* Social Sign-Up: Google & GitHub OAuth (43px Height) */}
          <div className="mt-3.5">
            <div className="grid grid-cols-2 gap-2.5">
              <a
                href="/api/backend/api/v1/auth/google/start"
                className="w-full flex items-center justify-center gap-2 h-[43px] px-3.5 rounded-xl border border-border bg-card dark:bg-[#111C30] text-sm font-medium text-foreground hover:bg-muted/50 dark:hover:bg-[#172338] hover:border-foreground/20 transition-all shadow-2xs group cursor-pointer"
              >
                <GoogleIcon className="h-4 w-4 shrink-0" />
                <span>Google</span>
              </a>

              <a
                href="/api/backend/api/v1/auth/github/start"
                className="w-full flex items-center justify-center gap-2 h-[43px] px-3.5 rounded-xl border border-border bg-card dark:bg-[#111C30] text-sm font-medium text-foreground hover:bg-muted/50 dark:hover:bg-[#172338] hover:border-foreground/20 transition-all shadow-2xs group cursor-pointer"
              >
                <GitHubIcon className="h-4 w-4 shrink-0 text-foreground" />
                <span>GitHub</span>
              </a>
            </div>

            {/* Centered Divider */}
            <div className="relative flex items-center my-3.5">
              <div className="grow border-t border-border" />
              <span className="shrink-0 px-2.5 text-[11px] uppercase tracking-wider text-muted-foreground font-mono">
                or continue with email
              </span>
              <div className="grow border-t border-border" />
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-2.5">
            {/* Display Name Field (43px Height, 13px Label) */}
            <div className="space-y-1">
              <label
                htmlFor="register-name"
                className="text-[13px] font-medium text-foreground block"
              >
                Developer name
              </label>
              <div className="relative">
                <User className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-name"
                  type="text"
                  placeholder="Alex Rivera"
                  autoComplete="name"
                  required
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="pl-10 pr-3.5 h-[43px] text-sm rounded-xl border-border bg-background focus-visible:ring-primary/20 text-foreground"
                  disabled={isSubmitting}
                />
              </div>
            </div>

            {/* Email Field (43px Height, 13px Label) */}
            <div className="space-y-1">
              <label
                htmlFor="register-email"
                className="text-[13px] font-medium text-foreground block"
              >
                Work email address
              </label>
              <div className="relative">
                <Mail className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-email"
                  type="email"
                  placeholder="developer@example.com"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="pl-10 pr-3.5 h-[43px] text-sm rounded-xl border-border bg-background focus-visible:ring-primary/20 text-foreground"
                  disabled={isSubmitting}
                />
              </div>
            </div>

            {/* Password Field (43px Height, 13px Label) */}
            <div className="space-y-1">
              <label
                htmlFor="register-password"
                className="text-[13px] font-medium text-foreground block"
              >
                Password
              </label>
              <div className="relative">
                <Lock className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-password"
                  type={showPassword ? "text" : "password"}
                  placeholder="••••••••"
                  autoComplete="new-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="pl-10 pr-10 h-[43px] text-sm rounded-xl border-border bg-background focus-visible:ring-primary/20 font-mono tracking-tight text-foreground"
                  disabled={isSubmitting}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-muted-foreground hover:text-foreground transition-colors cursor-pointer rounded-md outline-none focus-visible:ring-2 focus-visible:ring-primary/30"
                  tabIndex={-1}
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </div>

              {/* Real-time Password Security Feedback */}
              <div className="grid grid-cols-3 gap-2 pt-0.5 text-xs">
                <div
                  className={`flex items-center gap-1.5 px-2 py-0.5 rounded-md border transition-colors ${
                    hasMinLength
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-medium"
                      : "border-border/60 bg-muted/40 text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-3 w-3 shrink-0 items-center justify-center rounded-full text-[8px] ${
                      hasMinLength
                        ? "bg-emerald-500 text-white"
                        : "bg-muted-foreground/30 text-transparent"
                    }`}
                  >
                    <Check className="h-2 w-2" />
                  </span>
                  <span className="truncate">8+ chars</span>
                </div>

                <div
                  className={`flex items-center gap-1.5 px-2 py-0.5 rounded-md border transition-colors ${
                    hasDigit
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-medium"
                      : "border-border/60 bg-muted/40 text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-3 w-3 shrink-0 items-center justify-center rounded-full text-[8px] ${
                      hasDigit
                        ? "bg-emerald-500 text-white"
                        : "bg-muted-foreground/30 text-transparent"
                    }`}
                  >
                    <Check className="h-2 w-2" />
                  </span>
                  <span className="truncate">1+ number</span>
                </div>

                <div
                  className={`flex items-center gap-1.5 px-2 py-0.5 rounded-md border transition-colors ${
                    hasLetter
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-medium"
                      : "border-border/60 bg-muted/40 text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-3 w-3 shrink-0 items-center justify-center rounded-full text-[8px] ${
                      hasLetter
                        ? "bg-emerald-500 text-white"
                        : "bg-muted-foreground/30 text-transparent"
                    }`}
                  >
                    <Check className="h-2 w-2" />
                  </span>
                  <span className="truncate">1+ letter</span>
                </div>
              </div>
            </div>

            {/* Confirm Password Field (43px Height, 13px Label) */}
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <label
                  htmlFor="register-confirm-password"
                  className="text-[13px] font-medium text-foreground block"
                >
                  Confirm password
                </label>
                {confirmPassword.length > 0 && (
                  <span
                    className={`text-xs font-medium ${
                      doPasswordsMatch
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-destructive"
                    }`}
                  >
                    {doPasswordsMatch ? "Passwords match" : "Does not match"}
                  </span>
                )}
              </div>
              <div className="relative">
                <Lock className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-confirm-password"
                  type={showConfirmPassword ? "text" : "password"}
                  placeholder="••••••••"
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="pl-10 pr-10 h-[43px] text-sm rounded-xl border-border bg-background focus-visible:ring-primary/20 font-mono tracking-tight text-foreground"
                  disabled={isSubmitting}
                />
                <button
                  type="button"
                  onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                  aria-label={
                    showConfirmPassword ? "Hide password" : "Show password"
                  }
                  className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-muted-foreground hover:text-foreground transition-colors cursor-pointer rounded-md outline-none focus-visible:ring-2 focus-visible:ring-primary/30"
                  tabIndex={-1}
                >
                  {showConfirmPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>

            {/* Submit Button (44px Height) */}
            <div className="pt-1.5">
              <Button
                type="submit"
                className="w-full h-11 text-sm font-semibold rounded-xl shadow-subtle hover:shadow-hover transition-all duration-150 cursor-pointer"
                disabled={
                  isSubmitting ||
                  !isPasswordValid ||
                  password !== confirmPassword ||
                  !displayName.trim() ||
                  !email.trim()
                }
              >
                {isSubmitting ? (
                  <span className="flex items-center justify-center gap-2">
                    <span className="h-4 w-4 rounded-full border-2 border-primary-foreground/30 border-t-primary-foreground animate-spin" />
                    <span>Creating account...</span>
                  </span>
                ) : (
                  <span className="flex items-center justify-center gap-2">
                    <span>Create account</span>
                    <ArrowRight className="h-4 w-4" />
                  </span>
                )}
              </Button>
            </div>
          </form>

          {/* Login Navigation Link (13px Font) */}
          <div className="mt-3.5 text-center text-[13px] text-muted-foreground">
            Already have an account?{" "}
            <Link
              href="/login"
              className="font-medium text-primary hover:text-primary/90 hover:underline transition-colors ml-1"
            >
              Sign in
            </Link>
          </div>
        </div>

        {/* Bottom Security Footer */}
        <div className="pt-2 pb-1 2xl:pt-4 2xl:pb-2 border-t border-border/50 text-center text-xs text-muted-foreground/75 relative z-10 shrink-0">
          <p>
            Secure access to your CodeAtlas workspace.
          </p>
        </div>
      </main>
    </div>
  );
}
