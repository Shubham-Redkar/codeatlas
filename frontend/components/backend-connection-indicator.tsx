"use client";

import * as React from "react";
import { getHealth } from "@/lib/api/client";
import {
  getBackendStatusConfig,
  type BackendConnectionStatus,
} from "@/lib/backend-status";

export interface BackendConnectionIndicatorProps {
  className?: string;
  initialStatus?: BackendConnectionStatus;
  pollIntervalMs?: number;
}

export function BackendConnectionIndicator({
  className = "",
  initialStatus = "connecting",
  pollIntervalMs = 30000,
}: BackendConnectionIndicatorProps) {
  const [status, setStatus] = React.useState<BackendConnectionStatus>(initialStatus);

  React.useEffect(() => {
    let isMounted = true;
    let abortController = new AbortController();

    const verifyConnectivity = async () => {
      try {
        abortController.abort();
        abortController = new AbortController();

        const response = await getHealth({ signal: abortController.signal });
        if (!isMounted) return;

        if (response && (response.status === "healthy" || response.status === "ok")) {
          setStatus("connected");
        } else {
          setStatus("disconnected");
        }
      } catch (err: unknown) {
        if (!isMounted) return;
        // Ignore aborted requests caused by component unmount or next check
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setStatus("disconnected");
      }
    };

    // Immediate initial connectivity verification on mount
    void verifyConnectivity();

    // Gentle periodic health check to catch disconnects/reconnects
    const timer = setInterval(() => {
      void verifyConnectivity();
    }, pollIntervalMs);

    // Recheck immediately on window focus or network recovery
    const handleRecheck = () => {
      void verifyConnectivity();
    };

    window.addEventListener("focus", handleRecheck);
    window.addEventListener("online", handleRecheck);
    window.addEventListener("offline", () => {
      if (isMounted) setStatus("disconnected");
    });

    return () => {
      isMounted = false;
      abortController.abort();
      clearInterval(timer);
      window.removeEventListener("focus", handleRecheck);
      window.removeEventListener("online", handleRecheck);
    };
  }, [pollIntervalMs]);

  const config = getBackendStatusConfig(status);

  return (
    <div
      className={`flex items-center gap-1.5 rounded-full border border-border bg-muted/40 px-2.5 py-1 text-xs text-muted-foreground shadow-2xs select-none ${className}`}
      title={config.tooltip}
      role="status"
      aria-label={`Backend connection status: ${config.fullLabel}`}
    >
      <span className={config.dotClass} aria-hidden="true" />
      <span className="font-medium text-[11px] sm:text-xs">
        <span className="hidden sm:inline">{config.prefix}</span>
        {config.label}
      </span>
    </div>
  );
}
