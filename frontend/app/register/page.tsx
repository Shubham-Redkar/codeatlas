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
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AuthBrandPanel } from "@/components/auth-brand-panel";
import { ThemeToggle } from "@/components/theme-toggle";
import { GoogleIcon } from "@/components/google-icon";
import { GitHubIcon } from "@/components/github-icon";

export default function RegisterPage() {
  const router = useRouter();
  const { register, isAuthenticated } = useAuth();

  const [displayName, setDisplayName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [confirmPassword, setConfirmPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = React.useState(false);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [errorMessage, setErrorMessage] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (isAuthenticated) {
      router.push("/");
    }
  }, [isAuthenticated, router]);

  // Realtime password security policy checks
  const hasMinLength = password.length >= 8;
  const hasDigit = /\d/.test(password);
  const hasLetter = /[a-zA-Z]/.test(password);
  const isPasswordValid = hasMinLength && hasDigit && hasLetter;
  const doPasswordsMatch =
    password.length > 0 && confirmPassword.length > 0 && password === confirmPassword;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMessage(null);

    const cleanEmail = email.trim();
    const cleanName = displayName.trim();

    if (!cleanName || !cleanEmail || !password) {
      setErrorMessage("Please complete all required fields.");
      return;
    }

    if (!isPasswordValid) {
      setErrorMessage("Password must satisfy all security requirements.");
      return;
    }

    if (password !== confirmPassword) {
      setErrorMessage("Passwords do not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      await register({
        email: cleanEmail,
        password,
        display_name: cleanName,
      });
      router.push("/");
    } catch (err: unknown) {
      const msg =
        err instanceof Error ? err.message : "Failed to register account.";
      setErrorMessage(msg);
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen w-full grid lg:grid-cols-12 bg-background selection:bg-primary/20">
      {/* Left Panel: Product Identity & Capabilities (Desktop) */}
      <div className="hidden lg:block lg:col-span-7 xl:col-span-7 h-full">
        <AuthBrandPanel />
      </div>

      {/* Right Panel: Registration Form */}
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

        {/* Top Header: Mobile Brand & Theme Toggle */}
        <div className="flex items-center justify-between w-full pb-4 sm:pb-6 relative z-10">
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

          {/* Premium Pill Theme Toggle */}
          <ThemeToggle />
        </div>

        {/* Center Auth Card / Form Container */}
        <div className="w-full max-w-sm sm:max-w-md mx-auto my-auto py-7 sm:py-8 px-6 sm:px-8 rounded-2xl border border-border/80 bg-card/90 dark:bg-[#111C30]/90 backdrop-blur-md shadow-card space-y-5 relative z-10">
          <div className="space-y-2">
            <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-foreground font-heading">
              Create your account
            </h1>
            <p className="text-sm text-muted-foreground leading-relaxed">
              Start indexing and analyzing codebases with verified AST citations and graph intelligence.
            </p>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="flex items-start gap-3 rounded-xl border border-destructive/30 bg-destructive/10 p-3.5 text-xs text-destructive dark:bg-destructive/15 animate-in fade-in-50 duration-200"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <div className="space-y-0.5">
                <p className="font-semibold">Registration failed</p>
                <p className="text-destructive/90">{errorMessage}</p>
              </div>
            </div>
          )}

          {/* Social Sign-Up: Google & GitHub OAuth */}
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <a
                href="/api/backend/api/v1/auth/google/start"
                className="w-full flex items-center justify-center gap-2 h-10 px-3 rounded-xl border border-border/80 dark:border-[#26364D] bg-background/80 dark:bg-[#172338] text-xs font-medium text-foreground hover:bg-muted/60 dark:hover:bg-[#1D2B42] hover:border-border transition-all shadow-2xs group"
              >
                <GoogleIcon className="h-4 w-4 shrink-0" />
                <span>Google</span>
              </a>

              <a
                href="/api/backend/api/v1/auth/github/start"
                className="w-full flex items-center justify-center gap-2 h-10 px-3 rounded-xl border border-border/80 dark:border-[#26364D] bg-background/80 dark:bg-[#172338] text-xs font-medium text-foreground hover:bg-muted/60 dark:hover:bg-[#1D2B42] hover:border-border transition-all shadow-2xs group"
              >
                <GitHubIcon className="h-4 w-4 shrink-0 text-foreground" />
                <span>GitHub</span>
              </a>
            </div>

            <div className="relative flex items-center justify-center">
              <div className="border-t border-border/80 dark:border-[#26364D] w-full" />
              <span className="bg-card dark:bg-[#111C30] px-3 text-[11px] uppercase tracking-wider text-muted-foreground font-mono">
                or continue with email
              </span>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {/* Display Name Field */}
            <div className="space-y-1.5">
              <label
                htmlFor="register-name"
                className="text-xs font-medium text-foreground block"
              >
                Developer name
              </label>
              <div className="relative">
                <User className="absolute left-3.5 top-3 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-name"
                  type="text"
                  placeholder="Alex Rivera"
                  autoComplete="name"
                  required
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="pl-10 h-10 text-sm rounded-xl bg-background/80 dark:bg-[#172338] border-border/80 dark:border-[#26364D] focus-visible:ring-primary/20 hover:border-border transition-colors text-foreground"
                  disabled={isSubmitting}
                />
              </div>
            </div>

            {/* Email Field */}
            <div className="space-y-1.5">
              <label
                htmlFor="register-email"
                className="text-xs font-medium text-foreground block"
              >
                Work email address
              </label>
              <div className="relative">
                <Mail className="absolute left-3.5 top-3 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-email"
                  type="email"
                  placeholder="developer@example.com"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="pl-10 h-10 text-sm rounded-xl bg-background/80 dark:bg-[#172338] border-border/80 dark:border-[#26364D] focus-visible:ring-primary/20 hover:border-border transition-colors text-foreground"
                  disabled={isSubmitting}
                />
              </div>
            </div>

            {/* Password Field */}
            <div className="space-y-1.5">
              <label
                htmlFor="register-password"
                className="text-xs font-medium text-foreground block"
              >
                Password
              </label>
              <div className="relative">
                <Lock className="absolute left-3.5 top-3 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-password"
                  type={showPassword ? "text" : "password"}
                  placeholder="••••••••"
                  autoComplete="new-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="pl-10 pr-10 h-10 text-sm rounded-xl bg-background/80 dark:bg-[#172338] border-border/80 dark:border-[#26364D] focus-visible:ring-primary/20 hover:border-border transition-colors font-mono tracking-tight text-foreground"
                  disabled={isSubmitting}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-3 top-2.5 p-1 text-muted-foreground hover:text-foreground transition-colors cursor-pointer rounded-md outline-none focus-visible:ring-2 focus-visible:ring-primary/30"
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
              <div className="grid grid-cols-3 gap-2 pt-1 text-[11px]">
                <div
                  className={`flex items-center gap-1.5 px-2 py-1 rounded-lg border transition-colors ${
                    hasMinLength
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-medium"
                      : "border-border/60 dark:border-[#26364D]/60 bg-muted/40 dark:bg-[#172338]/40 text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-3.5 w-3.5 items-center justify-center rounded-full text-[9px] ${
                      hasMinLength
                        ? "bg-emerald-500 text-white"
                        : "bg-muted-foreground/30 text-transparent"
                    }`}
                  >
                    <Check className="h-2.5 w-2.5" />
                  </span>
                  <span>8+ characters</span>
                </div>

                <div
                  className={`flex items-center gap-1.5 px-2 py-1 rounded-lg border transition-colors ${
                    hasDigit
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-medium"
                      : "border-border/60 dark:border-[#26364D]/60 bg-muted/40 dark:bg-[#172338]/40 text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-3.5 w-3.5 items-center justify-center rounded-full text-[9px] ${
                      hasDigit
                        ? "bg-emerald-500 text-white"
                        : "bg-muted-foreground/30 text-transparent"
                    }`}
                  >
                    <Check className="h-2.5 w-2.5" />
                  </span>
                  <span>1+ number</span>
                </div>

                <div
                  className={`flex items-center gap-1.5 px-2 py-1 rounded-lg border transition-colors ${
                    hasLetter
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-medium"
                      : "border-border/60 dark:border-[#26364D]/60 bg-muted/40 dark:bg-[#172338]/40 text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-3.5 w-3.5 items-center justify-center rounded-full text-[9px] ${
                      hasLetter
                        ? "bg-emerald-500 text-white"
                        : "bg-muted-foreground/30 text-transparent"
                    }`}
                  >
                    <Check className="h-2.5 w-2.5" />
                  </span>
                  <span>1+ letter</span>
                </div>
              </div>
            </div>

            {/* Confirm Password Field */}
            <div className="space-y-1.5">
              <label
                htmlFor="register-confirm-password"
                className="text-xs font-medium text-foreground flex items-center justify-between"
              >
                <span>Confirm password</span>
                {confirmPassword.length > 0 && (
                  <span
                    className={`text-[11px] font-medium ${
                      doPasswordsMatch
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-destructive"
                    }`}
                  >
                    {doPasswordsMatch ? "Passwords match" : "Does not match"}
                  </span>
                )}
              </label>
              <div className="relative">
                <Lock className="absolute left-3.5 top-3 h-4 w-4 text-muted-foreground pointer-events-none" />
                <Input
                  id="register-confirm-password"
                  type={showConfirmPassword ? "text" : "password"}
                  placeholder="••••••••"
                  autoComplete="new-password"
                  required
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="pl-10 pr-10 h-10 text-sm rounded-xl bg-background/80 dark:bg-[#172338] border-border/80 dark:border-[#26364D] focus-visible:ring-primary/20 hover:border-border transition-colors font-mono tracking-tight text-foreground"
                  disabled={isSubmitting}
                />
                <button
                  type="button"
                  onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                  aria-label={
                    showConfirmPassword ? "Hide password" : "Show password"
                  }
                  className="absolute right-3 top-2.5 p-1 text-muted-foreground hover:text-foreground transition-colors cursor-pointer rounded-md outline-none focus-visible:ring-2 focus-visible:ring-primary/30"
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

            {/* Submit Button */}
            <div className="pt-2">
              <Button
                type="submit"
                className="w-full h-10 text-sm font-semibold rounded-xl shadow-subtle hover:shadow-hover transition-all duration-150 cursor-pointer"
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
                    <span>Create developer account</span>
                    <ArrowRight className="h-4 w-4" />
                  </span>
                )}
              </Button>
            </div>
          </form>

          {/* Login Navigation Link */}
          <div className="pt-2 text-center text-xs text-muted-foreground">
            Already have an account?{" "}
            <Link
              href="/login"
              className="font-semibold text-primary hover:text-primary/90 hover:underline transition-colors ml-1"
            >
              Sign in
            </Link>
          </div>
        </div>

        {/* Bottom Security Footer */}
        <div className="pt-4 border-t border-border/60 text-center text-xs text-muted-foreground/80 relative z-10">
          <p>
            Argon2id password hashing • Strict workspace tenant isolation.
          </p>
        </div>
      </div>
    </div>
  );
}
