import {
  bumpAuthMutationEpoch,
  requestJson,
  setAccessToken,
  type RequestOptions,
} from "./client.ts";
import type { TokenResponse, UserResponse } from "../types/auth.ts";
import type {
  AccountIdentitiesResponse,
  AccountProfileUpdateRequest,
  ChangePasswordRequest,
  IdentityLinkStartResponse,
  OAuthReauthStartRequest,
  OAuthReauthStartResponse,
  ReauthenticatePasswordRequest,
  ReauthenticateResponse,
  SetPasswordRequest,
  SupportedProvider,
} from "../types/account.ts";

export function adoptTokenResponse(res: TokenResponse): TokenResponse {
  bumpAuthMutationEpoch();
  if (res.access_token) {
    setAccessToken(res.access_token);
  }
  return res;
}

export async function updateAccountProfile(
  request: AccountProfileUpdateRequest,
  options?: RequestOptions
): Promise<UserResponse> {
  return requestJson<UserResponse>(
    "PATCH",
    "/api/v1/account/profile",
    request,
    options
  );
}

export async function getAccountIdentities(
  options?: RequestOptions
): Promise<AccountIdentitiesResponse> {
  return requestJson<AccountIdentitiesResponse>(
    "GET",
    "/api/v1/account/identities",
    undefined,
    options
  );
}

export async function reauthenticateWithPassword(
  request: ReauthenticatePasswordRequest,
  options?: RequestOptions
): Promise<ReauthenticateResponse> {
  return requestJson<ReauthenticateResponse>(
    "POST",
    "/api/v1/account/reauthenticate",
    request,
    options
  );
}

export async function startOAuthReauthentication(
  provider: SupportedProvider,
  request: OAuthReauthStartRequest,
  options?: RequestOptions
): Promise<OAuthReauthStartResponse> {
  return requestJson<OAuthReauthStartResponse>(
    "POST",
    `/api/v1/account/reauthenticate/oauth/${provider}/start`,
    request,
    options
  );
}

export async function exchangeOAuthReauthHandoff(
  options?: RequestOptions
): Promise<ReauthenticateResponse> {
  return requestJson<ReauthenticateResponse>(
    "POST",
    "/api/v1/account/reauthenticate/exchange",
    {},
    options
  );
}

export async function setInitialPassword(
  request: SetPasswordRequest,
  reauthToken: string,
  options?: RequestOptions
): Promise<TokenResponse> {
  const headers = new Headers(options?.headers);
  headers.set("X-Reauth-Token", reauthToken);
  const res = await requestJson<TokenResponse>(
    "POST",
    "/api/v1/account/password/set",
    request,
    { ...options, headers }
  );
  return adoptTokenResponse(res);
}

export async function changeAccountPassword(
  request: ChangePasswordRequest,
  options?: RequestOptions
): Promise<TokenResponse> {
  const res = await requestJson<TokenResponse>(
    "POST",
    "/api/v1/account/password/change",
    request,
    options
  );
  return adoptTokenResponse(res);
}

export async function startIdentityLinking(
  provider: SupportedProvider,
  reauthToken: string,
  options?: RequestOptions
): Promise<IdentityLinkStartResponse> {
  const headers = new Headers(options?.headers);
  headers.set("X-Reauth-Token", reauthToken);
  return requestJson<IdentityLinkStartResponse>(
    "POST",
    `/api/v1/account/identities/${provider}/link`,
    {},
    { ...options, headers }
  );
}

export async function unlinkIdentity(
  provider: SupportedProvider,
  reauthToken: string,
  options?: RequestOptions
): Promise<TokenResponse> {
  const headers = new Headers(options?.headers);
  headers.set("X-Reauth-Token", reauthToken);
  const res = await requestJson<TokenResponse>(
    "DELETE",
    `/api/v1/account/identities/${provider}`,
    undefined,
    { ...options, headers }
  );
  return adoptTokenResponse(res);
}
