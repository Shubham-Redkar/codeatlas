import { describe, it } from "node:test";
import assert from "node:assert";

import {
  getBackendStatusConfig,
  type BackendConnectionStatus,
} from "./backend-status.ts";

describe("Backend Connection Status Configuration", () => {
  it("provides user-friendly 'Backend Connected' state with green indicator", () => {
    const config = getBackendStatusConfig("connected");
    assert.strictEqual(config.status, "connected");
    assert.strictEqual(config.fullLabel, "Backend Connected");
    assert.strictEqual(config.label, "Connected");
    assert.strictEqual(config.prefix, "Backend ");
    assert(config.dotClass.includes("bg-emerald-500"));
    assert(config.tooltip.includes("operational"));
    // Ensure no internal implementation/routing paths are present
    assert.strictEqual(config.fullLabel.includes("/api/backend"), false);
    assert.strictEqual(config.tooltip.includes("/api/backend"), false);
  });

  it("provides subtle 'Offline' state with muted neutral indicator when unavailable", () => {
    const config = getBackendStatusConfig("disconnected");
    assert.strictEqual(config.status, "disconnected");
    assert.strictEqual(config.fullLabel, "Offline");
    assert.strictEqual(config.label, "Offline");
    assert.strictEqual(config.prefix, "");
    assert(config.dotClass.includes("bg-neutral-400") || config.dotClass.includes("bg-muted-foreground"));
    assert(config.tooltip.includes("unreachable"));
    // Ensure no internal implementation/routing paths are present
    assert.strictEqual(config.fullLabel.includes("/api/backend"), false);
    assert.strictEqual(config.tooltip.includes("/api/backend"), false);
  });

  it("provides user-friendly 'Connecting...' state with animated pulsing indicator", () => {
    const config = getBackendStatusConfig("connecting");
    assert.strictEqual(config.status, "connecting");
    assert.strictEqual(config.fullLabel, "Connecting...");
    assert.strictEqual(config.label, "Connecting...");
    assert(config.dotClass.includes("animate-pulse"));
    assert(config.dotClass.includes("bg-amber-500"));
    // Ensure no internal implementation/routing paths are present
    assert.strictEqual(config.fullLabel.includes("/api/backend"), false);
    assert.strictEqual(config.tooltip.includes("/api/backend"), false);
  });

  it("defaults to 'connecting' state when unknown status is passed", () => {
    const config = getBackendStatusConfig("unknown" as BackendConnectionStatus);
    assert.strictEqual(config.status, "connecting");
    assert.strictEqual(config.fullLabel, "Connecting...");
  });
});
