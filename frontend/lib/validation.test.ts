import { describe, it } from "node:test";
import assert from "node:assert";

import { validateBranchName, validateRepositoryUrl } from "./validation.ts";

describe("Repository Validation", () => {
  it("rejects empty or whitespace-only URLs", () => {
    assert.strictEqual(validateRepositoryUrl("").isValid, false);
    assert.strictEqual(validateRepositoryUrl("").error, "Repository URL is required.");
    assert.strictEqual(validateRepositoryUrl("   ").isValid, false);
  });

  it("rejects non-URL strings", () => {
    const res = validateRepositoryUrl("just-a-string");
    assert.strictEqual(res.isValid, false);
    assert(res.error?.includes("Please enter a valid URL"));
  });

  it("rejects non-HTTPS protocols", () => {
    const res1 = validateRepositoryUrl("ftp://github.com/owner/repo");
    assert.strictEqual(res1.isValid, false);
    assert(res1.error?.includes("HTTPS"));

    const res2 = validateRepositoryUrl("ssh://git@github.com/owner/repo");
    assert.strictEqual(res2.isValid, false);
    assert(res2.error?.includes("HTTPS"));

    const res3 = validateRepositoryUrl("http://github.com/owner/repo");
    assert.strictEqual(res3.isValid, false);
    assert(res3.error?.includes("HTTPS"));
  });

  it("rejects non-GitHub hosts, custom ports, credentials, and invalid paths", () => {
    assert.strictEqual(validateRepositoryUrl("https://localhost/owner/repo").isValid, false);
    assert.strictEqual(validateRepositoryUrl("https://gitlab.com/group/repo.git").isValid, false);
    assert.strictEqual(validateRepositoryUrl("https://github.com:8443/owner/repo").isValid, false);
    assert.strictEqual(validateRepositoryUrl("https://user:pass@github.com/owner/repo").isValid, false);
    assert.strictEqual(validateRepositoryUrl("https://github.com/owner/repo?tab=readme").isValid, false);
    assert.strictEqual(validateRepositoryUrl("https://github.com/owner").isValid, false);
  });

  it("accepts canonical public GitHub repository URLs", () => {
    assert.strictEqual(validateRepositoryUrl("https://github.com/owner/repo").isValid, true);
    assert.strictEqual(validateRepositoryUrl("https://github.com/owner/repo.git").isValid, true);
    assert.strictEqual(validateRepositoryUrl("  https://github.com/owner/repo  ").isValid, true);
  });

  it("validates optional branch names", () => {
    assert.strictEqual(validateBranchName(undefined).isValid, true);
    assert.strictEqual(validateBranchName("").isValid, true);
    assert.strictEqual(validateBranchName("main").isValid, true);
    assert.strictEqual(validateBranchName("feature/my-branch").isValid, true);
    assert.strictEqual(validateBranchName("a".repeat(256)).isValid, false);
  });
});
