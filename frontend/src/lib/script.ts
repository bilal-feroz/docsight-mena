/** Arabic-block detection for per-value `dir`, mirroring the backend's own
 * script classifier (backend/docsight/text/script.py) closely enough for
 * display purposes — this never feeds back into extraction. */
const ARABIC_RANGE = /[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]/;

export function detectDirection(value: string | null | undefined): "rtl" | "ltr" {
  if (!value) return "ltr";
  return ARABIC_RANGE.test(value) ? "rtl" : "ltr";
}

export type ConfidenceBand = "high" | "medium" | "low";

export function confidenceBand(confidence: number): ConfidenceBand {
  if (confidence >= 0.85) return "high";
  if (confidence >= 0.5) return "medium";
  return "low";
}
