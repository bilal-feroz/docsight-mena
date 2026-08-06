"use client";

import { useId, useState } from "react";
import { ApiError } from "@/lib/api";
import { detectDirection } from "@/lib/script";
import type { ExtractedField } from "@/lib/types";
import { ConfidenceBadge } from "@/components/ConfidenceBadge";

interface FieldRowProps {
  fieldPath: string;
  label: string;
  field: ExtractedField<unknown>;
  selected: boolean;
  forceLtr?: boolean;
  onSelect: () => void;
  onSave: (value: string | null) => Promise<void>;
}

export function FieldRow({
  fieldPath,
  label,
  field,
  selected,
  forceLtr = false,
  onSelect,
  onSave,
}: FieldRowProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const inputId = useId();

  // Deselecting this row closes any open editor. Adjusted during render
  // (React's documented pattern for resetting state from a prop change)
  // rather than in an effect, so it takes effect in the same commit.
  const [wasSelected, setWasSelected] = useState(selected);
  if (selected !== wasSelected) {
    setWasSelected(selected);
    if (!selected) {
      setEditing(false);
      setSaveError(null);
    }
  }

  const dir = forceLtr ? "ltr" : detectDirection(field.effective_value ?? field.value);
  const hasNormalized =
    field.normalized_value !== null &&
    field.normalized_value !== undefined &&
    String(field.normalized_value) !== field.value;

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setSaveError(null);
    try {
      await onSave(draft.trim() === "" ? null : draft);
      setEditing(false);
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : "Could not save this correction.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="field-row" data-selected={selected} data-field-path={fieldPath}>
      <button
        type="button"
        className="field-row-trigger"
        aria-pressed={selected}
        aria-describedby={`${inputId}-value`}
        onClick={onSelect}
        onFocus={onSelect}
      >
        <div className="field-row-top">
          <span className="field-label">{label}</span>
          {field.needs_review && <span className="badge-needs-review">Needs review</span>}
        </div>
        <div
          id={`${inputId}-value`}
          className={`field-value${field.effective_value ? "" : " is-empty"}`}
          dir={dir}
        >
          {field.effective_value ?? "Not extracted"}
        </div>
        <div className="field-meta-row">
          <ConfidenceBadge confidence={field.confidence} />
          {field.is_corrected && <span className="badge-corrected">Corrected</span>}
          {!field.has_evidence && <span className="badge-no-evidence">No page evidence</span>}
        </div>
      </button>

      {selected && (
        <div className="field-detail">
          <dl>
            <dt>Predicted</dt>
            <dd dir={dir}>{field.value ?? "—"}</dd>
            {hasNormalized && (
              <>
                <dt>Normalized</dt>
                <dd dir="ltr">{String(field.normalized_value)}</dd>
              </>
            )}
            <dt>Method</dt>
            <dd>{field.extraction_method}</dd>
          </dl>

          {!editing ? (
            <button type="button" onClick={() => { setDraft(field.effective_value ?? ""); setEditing(true); }}>
              Correct
            </button>
          ) : (
            <form className="correction-form" onSubmit={handleSubmit}>
              <label htmlFor={inputId}>Correction for {label}</label>
              <input
                id={inputId}
                value={draft}
                dir={dir}
                disabled={saving}
                onChange={(event) => setDraft(event.target.value)}
                autoFocus
              />
              {saveError && (
                <p className="error-banner" role="alert">
                  {saveError}
                </p>
              )}
              <div className="actions">
                <button type="submit" className="primary" disabled={saving}>
                  {saving ? "Saving…" : "Save"}
                </button>
                <button type="button" disabled={saving} onClick={() => setEditing(false)}>
                  Cancel
                </button>
              </div>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
