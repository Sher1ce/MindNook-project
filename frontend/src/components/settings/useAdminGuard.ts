import { useCallback, useEffect, useRef } from "react";
import { ApiError } from "../../api/client";

export function formatBytes(bytes: number | null | undefined): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes;
  let unit = "";
  for (const next of units) {
    value /= 1024;
    unit = next;
    if (value < 1024) break;
  }
  return `${value >= 100 ? Math.round(value) : value.toFixed(1)} ${unit}`;
}

export function maskInviteCode(code: string): string {
  if (!code) return "••••";
  if (code.length <= 4) return "•".repeat(code.length);
  if (code.length <= 8) return `${code.slice(0, 2)}••••${code.slice(-2)}`;
  return `${code.slice(0, 4)}••••${code.slice(-4)}`;
}

export function isForbiddenError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

export function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message.trim()) return error.message;
  return fallback;
}

/**
 * Tracks active view mount state and request sequence numbers so stale
 * responses from tab switches, refreshes, or leaving admin are ignored.
 */
export function useLatestRequest() {
  const mountedRef = useRef(true);
  const seqRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      seqRef.current += 1;
    };
  }, []);

  const nextSeq = useCallback(() => {
    seqRef.current += 1;
    return seqRef.current;
  }, []);

  const isCurrent = useCallback((seq: number) => mountedRef.current && seq === seqRef.current, []);

  const invalidate = useCallback(() => {
    seqRef.current += 1;
  }, []);

  return { nextSeq, isCurrent, invalidate };
}
