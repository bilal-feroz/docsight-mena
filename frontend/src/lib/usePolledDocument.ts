"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getDocument } from "@/lib/api";
import type { DocumentResponse } from "@/lib/types";

const POLL_INTERVAL_MS = 2000;
const TERMINAL_STATUSES = new Set(["completed", "failed"]);

interface PolledDocumentState {
  document: DocumentResponse | null;
  error: string | null;
  loading: boolean;
  refresh: () => Promise<void>;
  /** Replace the in-memory document without a round trip, e.g. right after a
   * correction is saved so the panel reflects it immediately. */
  setDocument: (document: DocumentResponse) => void;
}

/** Polls `GET /documents/{id}` until the job reaches a terminal status. */
export function usePolledDocument(documentId: string): PolledDocumentState {
  const [document, setDocumentState] = useState<DocumentResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const fetchOnce = useCallback(async () => {
    try {
      const latest = await getDocument(documentId);
      setDocumentState(latest);
      setError(null);
      return latest;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load this document.");
      return null;
    } finally {
      setLoading(false);
    }
  }, [documentId]);

  useEffect(() => {
    let cancelled = false;

    const tick = async () => {
      const latest = await fetchOnce();
      if (cancelled) return;
      if (latest && !TERMINAL_STATUSES.has(latest.status)) {
        timerRef.current = setTimeout(tick, POLL_INTERVAL_MS);
      }
    };

    void tick();

    return () => {
      cancelled = true;
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [fetchOnce]);

  return {
    document,
    error,
    loading,
    refresh: async () => {
      await fetchOnce();
    },
    setDocument: setDocumentState,
  };
}
