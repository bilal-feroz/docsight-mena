import { confidenceBand } from "@/lib/script";

const BAND_LABEL: Record<string, string> = {
  high: "High confidence",
  medium: "Medium confidence",
  low: "Low confidence",
};

export function ConfidenceBadge({ confidence }: { confidence: number }) {
  const band = confidenceBand(confidence);
  const pct = Math.round(confidence * 100);
  return (
    <span className="confidence-badge" data-band={band} title={BAND_LABEL[band]}>
      {BAND_LABEL[band]} · {pct}%
    </span>
  );
}
