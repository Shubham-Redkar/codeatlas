import { describe, it } from "node:test";
import assert from "node:assert";

import {
  deriveAccountEligibility,
  getAvailableVerificationMethods,
} from "./eligibility.ts";
import type { AccountIdentitiesResponse } from "../types/account.ts";

function makeAccountIdentities(
  overrides: Partial<AccountIdentitiesResponse> = {},
): AccountIdentitiesResponse {
  return {
    has_password: false,
    usable_auth_methods_count: 1,
    identities: [],
    ...overrides,
  };
}

describe("deriveAccountEligibility", () => {
  it("handles Password-only account", () => {
    const eligibility = deriveAccountEligibility(
      makeAccountIdentities({
        has_password: true,
        usable_auth_methods_count: 1,
        identities: [],
      }),
    );

    assert.strictEqual(eligibility.hasPassword, true);
    assert.strictEqual(eligibility.hasGoogle, false);
    assert.strictEqual(eligibility.hasGitHub, false);
    assert.strictEqual(eligibility.isGitHubOnly, false);
    assert.strictEqual(eligibility.canSetPassword, false);
    assert.strictEqual(eligibility.canChangePassword, true);
    assert.strictEqual(eligibility.canLinkGoogle, true);
    assert.strictEqual(eligibility.canLinkGitHub, true);
    assert.strictEqual(eligibility.canUnlinkGoogle, false);
    assert.strictEqual(eligibility.canUnlinkGitHub, false);
    assert.deepStrictEqual(
      getAvailableVerificationMethods(eligibility, "link_identity", "google"),
      ["password"],
    );
  });

  it("handles Google-only account", () => {
    const eligibility = deriveAccountEligibility(
      makeAccountIdentities({
        has_password: false,
        usable_auth_methods_count: 1,
        identities: [
          {
            provider: "google",
            provider_email: "user@gmail.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      }),
    );

    assert.strictEqual(eligibility.hasPassword, false);
    assert.strictEqual(eligibility.hasGoogle, true);
    assert.strictEqual(eligibility.hasGitHub, false);
    assert.strictEqual(eligibility.isGitHubOnly, false);
    assert.strictEqual(eligibility.canSetPassword, true);
    assert.strictEqual(eligibility.canChangePassword, false);
    assert.strictEqual(eligibility.canLinkGoogle, false);
    assert.strictEqual(eligibility.canLinkGitHub, true);
    assert.strictEqual(eligibility.canUnlinkGoogle, false);
    assert.ok(eligibility.unlinkGoogleRestriction?.includes("only remaining"));
    assert.deepStrictEqual(
      getAvailableVerificationMethods(eligibility, "set_password", null),
      ["google"],
    );
  });

  it("handles GitHub-only account with MVP restrictions", () => {
    const eligibility = deriveAccountEligibility(
      makeAccountIdentities({
        has_password: false,
        usable_auth_methods_count: 1,
        identities: [
          {
            provider: "github",
            provider_email: "octocat@example.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      }),
    );

    assert.strictEqual(eligibility.isGitHubOnly, true);
    assert.strictEqual(eligibility.canSetPassword, false);
    assert.ok(eligibility.setPasswordRestriction?.includes("GitHub-only"));
    assert.strictEqual(eligibility.canChangePassword, false);
    assert.strictEqual(eligibility.canLinkGoogle, false);
    assert.ok(eligibility.linkGoogleRestriction?.includes("GitHub-only"));
    assert.strictEqual(eligibility.canLinkGitHub, false);
    assert.strictEqual(eligibility.canUnlinkGitHub, false);
    assert.deepStrictEqual(
      getAvailableVerificationMethods(eligibility, "set_password", null),
      [],
    );
  });

  it("handles Password + Google account", () => {
    const eligibility = deriveAccountEligibility(
      makeAccountIdentities({
        has_password: true,
        usable_auth_methods_count: 2,
        identities: [
          {
            provider: "google",
            provider_email: "user@gmail.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      }),
    );

    assert.strictEqual(eligibility.canChangePassword, true);
    assert.strictEqual(eligibility.canLinkGitHub, true);
    assert.strictEqual(eligibility.canUnlinkGoogle, true);
    assert.deepStrictEqual(
      getAvailableVerificationMethods(eligibility, "unlink_identity", "google"),
      ["password"],
    );
  });

  it("handles Password + GitHub account", () => {
    const eligibility = deriveAccountEligibility(
      makeAccountIdentities({
        has_password: true,
        usable_auth_methods_count: 2,
        identities: [
          {
            provider: "github",
            provider_email: "octo@example.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      }),
    );

    assert.strictEqual(eligibility.canChangePassword, true);
    assert.strictEqual(eligibility.canLinkGoogle, true);
    assert.strictEqual(eligibility.canUnlinkGitHub, true);
    assert.deepStrictEqual(
      getAvailableVerificationMethods(eligibility, "unlink_identity", "github"),
      ["password"],
    );
  });

  it("handles Google + GitHub account (no password)", () => {
    const eligibility = deriveAccountEligibility(
      makeAccountIdentities({
        has_password: false,
        usable_auth_methods_count: 2,
        identities: [
          {
            provider: "google",
            provider_email: "user@gmail.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
          {
            provider: "github",
            provider_email: "octo@example.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      }),
    );

    assert.strictEqual(eligibility.isGitHubOnly, false);
    assert.strictEqual(eligibility.canSetPassword, true);
    assert.strictEqual(eligibility.canUnlinkGoogle, false);
    assert.ok(eligibility.unlinkGoogleRestriction?.includes("Set an account password"));
    assert.strictEqual(eligibility.canUnlinkGitHub, true);
    assert.deepStrictEqual(
      getAvailableVerificationMethods(eligibility, "unlink_identity", "github"),
      ["google"],
    );
  });

  it("handles Password + Google + GitHub account", () => {
    const eligibility = deriveAccountEligibility(
      makeAccountIdentities({
        has_password: true,
        usable_auth_methods_count: 3,
        identities: [
          {
            provider: "google",
            provider_email: "user@gmail.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
          {
            provider: "github",
            provider_email: "octo@example.com",
            is_email_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
      }),
    );

    assert.strictEqual(eligibility.canSetPassword, false);
    assert.strictEqual(eligibility.canChangePassword, true);
    assert.strictEqual(eligibility.canLinkGoogle, false);
    assert.strictEqual(eligibility.canLinkGitHub, false);
    assert.strictEqual(eligibility.canUnlinkGoogle, true);
    assert.strictEqual(eligibility.canUnlinkGitHub, true);
  });
});
