import type {
  AccountIdentitiesResponse,
  LinkedIdentitySummary,
  ReauthPurpose,
  SupportedProvider,
} from "../types/account.ts";

export type VerificationMethod = "password" | "google";

export interface AccountEligibility {
  hasPassword: boolean;
  hasGoogle: boolean;
  hasGitHub: boolean;
  isGitHubOnly: boolean;
  usableAuthMethodsCount: number;
  googleIdentity: LinkedIdentitySummary | null;
  githubIdentity: LinkedIdentitySummary | null;
  canSetPassword: boolean;
  setPasswordRestriction: string | null;
  canChangePassword: boolean;
  canLinkGoogle: boolean;
  linkGoogleRestriction: string | null;
  canLinkGitHub: boolean;
  linkGitHubRestriction: string | null;
  canUnlinkGoogle: boolean;
  unlinkGoogleRestriction: string | null;
  canUnlinkGitHub: boolean;
  unlinkGitHubRestriction: string | null;
}

export function deriveAccountEligibility(
  data: AccountIdentitiesResponse
): AccountEligibility {
  const googleIdentity =
    data.identities.find((i) => i.provider === "google") ?? null;
  const githubIdentity =
    data.identities.find((i) => i.provider === "github") ?? null;

  const hasPassword = data.has_password;
  const hasGoogle = googleIdentity !== null;
  const hasGitHub = githubIdentity !== null;
  const isGitHubOnly = !hasPassword && !hasGoogle && hasGitHub;
  const usableAuthMethodsCount = data.usable_auth_methods_count;

  let canSetPassword = false;
  let setPasswordRestriction: string | null = null;
  if (hasPassword) {
    setPasswordRestriction = "A password is already configured for this account.";
  } else if (hasGoogle) {
    canSetPassword = true;
  } else {
    setPasswordRestriction =
      "Setting a password is not available for GitHub-only accounts in this version because GitHub does not provide fresh credential reauthentication.";
  }

  let canLinkGoogle = false;
  let linkGoogleRestriction: string | null = null;
  if (hasGoogle) {
    linkGoogleRestriction = "Google is already connected to this account.";
  } else if (hasPassword) {
    canLinkGoogle = true;
  } else {
    linkGoogleRestriction =
      "Connecting Google is not available for GitHub-only accounts in this version because fresh verification through an existing method is required.";
  }

  let canLinkGitHub = false;
  let linkGitHubRestriction: string | null = null;
  if (hasGitHub) {
    linkGitHubRestriction = "GitHub is already connected to this account.";
  } else if (hasPassword || hasGoogle) {
    canLinkGitHub = true;
  } else {
    linkGitHubRestriction =
      "An eligible verification method is required before connecting GitHub.";
  }

  let canUnlinkGoogle = false;
  let unlinkGoogleRestriction: string | null = null;
  if (!hasGoogle) {
    unlinkGoogleRestriction = "Google is not connected.";
  } else if (usableAuthMethodsCount <= 1) {
    unlinkGoogleRestriction =
      "You cannot disconnect your only remaining sign-in method.";
  } else if (!hasPassword) {
    unlinkGoogleRestriction =
      "Set an account password before disconnecting Google. Google cannot authorize its own removal.";
  } else {
    canUnlinkGoogle = true;
  }

  let canUnlinkGitHub = false;
  let unlinkGitHubRestriction: string | null = null;
  if (!hasGitHub) {
    unlinkGitHubRestriction = "GitHub is not connected.";
  } else if (usableAuthMethodsCount <= 1) {
    unlinkGitHubRestriction =
      "You cannot disconnect your only remaining sign-in method.";
  } else if (!hasPassword && !hasGoogle) {
    unlinkGitHubRestriction =
      "A remaining password or Google sign-in method is required before disconnecting GitHub.";
  } else {
    canUnlinkGitHub = true;
  }

  return {
    hasPassword,
    hasGoogle,
    hasGitHub,
    isGitHubOnly,
    usableAuthMethodsCount,
    googleIdentity,
    githubIdentity,
    canSetPassword,
    setPasswordRestriction,
    canChangePassword: hasPassword,
    canLinkGoogle,
    linkGoogleRestriction,
    canLinkGitHub,
    linkGitHubRestriction,
    canUnlinkGoogle,
    unlinkGoogleRestriction,
    canUnlinkGitHub,
    unlinkGitHubRestriction,
  };
}

export function getAvailableVerificationMethods(
  eligibility: AccountEligibility,
  purpose: ReauthPurpose,
  target?: SupportedProvider | null
): VerificationMethod[] {
  if (purpose === "set_password") {
    return eligibility.hasGoogle && !eligibility.hasPassword ? ["google"] : [];
  }

  if (purpose === "link_identity") {
    const methods: VerificationMethod[] = [];
    if (eligibility.hasPassword) methods.push("password");
    if (eligibility.hasGoogle) methods.push("google");
    return methods;
  }

  if (purpose === "unlink_identity") {
    if (target === "google") {
      return eligibility.canUnlinkGoogle && eligibility.hasPassword
        ? ["password"]
        : [];
    }
    if (target === "github") {
      if (!eligibility.canUnlinkGitHub) return [];
      const methods: VerificationMethod[] = [];
      if (eligibility.hasPassword) methods.push("password");
      if (eligibility.hasGoogle) methods.push("google");
      return methods;
    }
  }

  return [];
}
