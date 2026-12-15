export type SupportedProvider = "google" | "github";

export type ReauthPurpose =
  | "set_password"
  | "link_identity"
  | "unlink_identity";

export type ReauthAssuranceLevel =
  | "password_verified"
  | "google_fresh_reauth"
  | "google_session_reauth"
  | "github_session_reauth";

export interface AccountProfileUpdateRequest {
  display_name: string;
}

export interface LinkedIdentitySummary {
  provider: SupportedProvider;
  provider_email: string | null;
  is_email_verified: boolean;
  created_at: string;
}

export interface AccountIdentitiesResponse {
  has_password: boolean;
  usable_auth_methods_count: number;
  identities: LinkedIdentitySummary[];
}

export interface ReauthenticatePasswordRequest {
  password: string;
  purpose: ReauthPurpose;
  target?: SupportedProvider | null;
}

export interface ReauthenticateResponse {
  reauth_token: string;
  expires_in: number;
  purpose: ReauthPurpose;
  target: SupportedProvider | null;
  assurance_level: ReauthAssuranceLevel;
}

export interface OAuthReauthStartRequest {
  purpose: ReauthPurpose;
  target?: SupportedProvider | null;
}

export interface OAuthReauthStartResponse {
  authorization_url: string;
}

export interface IdentityLinkStartResponse {
  authorization_url: string;
}

export interface SetPasswordRequest {
  new_password: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}
