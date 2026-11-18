import { describe, it } from "node:test";
import assert from "node:assert";

import { ApiClientError } from "./api/client.ts";
import type { RepositoryCreateRequest, RepositoryResponse } from "./types/index.ts";
import { validateRepositoryUrl } from "./validation.ts";

/**
 * Controller modeling the submission state machine of RepositoryIngestionForm.
 */
class IngestionController {
  public isSubmitting = false;
  public validationError: string | null = null;
  public apiError: string | null = null;
  public apiErrorCode: string | null = null;
  public result: RepositoryResponse | null = null;

  private readonly ingestFn: (req: RepositoryCreateRequest) => Promise<RepositoryResponse>;

  constructor(
    ingestFn: (req: RepositoryCreateRequest) => Promise<RepositoryResponse>
  ) {
    this.ingestFn = ingestFn;
  }

  async submit(url: string, branch?: string): Promise<boolean> {
    if (this.isSubmitting) {
      // Duplicate submission blocked
      return false;
    }

    const validation = validateRepositoryUrl(url);
    if (!validation.isValid) {
      this.validationError = validation.error || "Invalid URL";
      return false;
    }

    this.validationError = null;
    this.apiError = null;
    this.apiErrorCode = null;
    this.isSubmitting = true;

    try {
      this.result = await this.ingestFn({
        url: url.trim(),
        branch: branch?.trim() || undefined,
      });
      return true;
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        this.apiError = err.message;
        this.apiErrorCode = err.code || null;
      } else if (err instanceof Error) {
        this.apiError = err.message;
      } else {
        this.apiError = "An unexpected error occurred.";
      }
      return false;
    } finally {
      this.isSubmitting = false;
    }
  }
}

describe("Repository Ingestion Workflow", () => {
  it("rejects submission if URL validation fails", async () => {
    let called = false;
    const controller = new IngestionController(async () => {
      called = true;
      throw new Error("Should not be called");
    });

    const success = await controller.submit("invalid-url");
    assert.strictEqual(success, false);
    assert.strictEqual(called, false);
    assert(controller.validationError?.includes("Please enter a valid URL"));
  });

  it("successfully ingests a repository and stores details", async () => {
    const mockRepo: RepositoryResponse = {
      id: "repo-uuid-123",
      name: "test-repo",
      url: "https://github.com/owner/test-repo",
      branch: "main",
      file_count: 55,
    };

    const controller = new IngestionController(async (req) => {
      assert.strictEqual(req.url, "https://github.com/owner/test-repo");
      assert.strictEqual(req.branch, "main");
      return mockRepo;
    });

    const success = await controller.submit("https://github.com/owner/test-repo", "main");
    assert.strictEqual(success, true);
    assert.strictEqual(controller.isSubmitting, false);
    assert.deepStrictEqual(controller.result, mockRepo);
    assert.strictEqual(controller.apiError, null);
  });

  it("submits undefined branch when branch field is empty or left blank", async () => {
    let capturedReq: RepositoryCreateRequest | undefined;
    const mockRepo: RepositoryResponse = {
      id: "repo-uuid-default",
      name: "default-repo",
      url: "https://github.com/owner/default-repo",
      branch: "main",
      file_count: 12,
    };

    const controller = new IngestionController(async (req) => {
      capturedReq = req;
      return mockRepo;
    });

    const success = await controller.submit("https://github.com/owner/default-repo", "");
    assert.strictEqual(success, true);
    assert.strictEqual((capturedReq as RepositoryCreateRequest | undefined)?.branch, undefined);

    // Whitespace also submits undefined
    await controller.submit("https://github.com/owner/default-repo", "   ");
    assert.strictEqual((capturedReq as RepositoryCreateRequest | undefined)?.branch, undefined);
  });

  it("blocks duplicate submissions while an ingestion request is in flight", async () => {
    let callCount = 0;
    let resolveFirstCall: (value: RepositoryResponse) => void;

    const firstCallPromise = new Promise<RepositoryResponse>((resolve) => {
      resolveFirstCall = resolve;
    });

    const controller = new IngestionController(async () => {
      callCount++;
      return firstCallPromise;
    });

    // Start first submission
    const firstSubmission = controller.submit("https://github.com/owner/repo");
    assert.strictEqual(controller.isSubmitting, true);

    // Attempt second submission while first is still in flight
    const secondSubmission = controller.submit("https://github.com/owner/repo");
    const secondResult = await secondSubmission;

    assert.strictEqual(secondResult, false);
    assert.strictEqual(callCount, 1); // Only called once

    // Resolve first submission
    resolveFirstCall!({
      id: "repo-1",
      name: "repo",
      url: "https://github.com/owner/repo",
      branch: "main",
      file_count: 10,
    });

    const firstResult = await firstSubmission;
    assert.strictEqual(firstResult, true);
    assert.strictEqual(controller.isSubmitting, false);
  });

  it("handles and formats ApiClientError without exposing stack traces", async () => {
    const controller = new IngestionController(async () => {
      throw new ApiClientError(400, "Failed to clone repository.", {
        code: "GIT_CLONE_ERROR",
      });
    });

    const success = await controller.submit("https://github.com/owner/nonexistent");
    assert.strictEqual(success, false);
    assert.strictEqual(controller.apiError, "Failed to clone repository.");
    assert.strictEqual(controller.apiErrorCode, "GIT_CLONE_ERROR");
    assert.strictEqual(controller.result, null);
  });

  it("handles generic errors safely", async () => {
    const controller = new IngestionController(async () => {
      throw new Error("Network timeout");
    });

    const success = await controller.submit("https://github.com/owner/repo");
    assert.strictEqual(success, false);
    assert.strictEqual(controller.apiError, "Network timeout");
  });
});
