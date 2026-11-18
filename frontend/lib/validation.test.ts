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

  it("rejects non-HTTP/HTTPS protocols", () => {
    const res1 = validateRepositoryUrl("ftp://github.com/repo");
    assert.strictEqual(res1.isValid, false);
    assert.strictEqual(res1.error, "Repository URL must use HTTP or HTTPS protocol.");

    const res2 = validateRepositoryUrl("ssh://git@github.com/repo");
    assert.strictEqual(res2.isValid, false);
    assert.strictEqual(res2.error, "Repository URL must use HTTP or HTTPS protocol.");
  });

  it("rejects URLs without domain dot", () => {
    const res = validateRepositoryUrl("https://localhost/repo");
    assert.strictEqual(res.isValid, false);
    assert.strictEqual(res.error, "Repository URL must include a valid host domain.");
  });

  it("accepts valid HTTP and HTTPS Git URLs", () => {
    assert.strictEqual(validateRepositoryUrl("https://github.com/owner/repo").isValid, true);
    assert.strictEqual(validateRepositoryUrl("https://gitlab.com/group/repo.git").isValid, true);
    assert.strictEqual(validateRepositoryUrl("http://example.com/org/repo").isValid, true);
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
