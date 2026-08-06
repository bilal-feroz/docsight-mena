"use client";

import { useMemo, useState } from "react";
import { ApiError, exportDocument, submitCorrections } from "@/lib/api";
import { FIELD_META, LINE_ITEM_CELL_LABELS, NUMERIC_FIELD_KEYS } from "@/lib/fields";
import { usePolledDocument } from "@/lib/usePolledDocument";
import { LINE_ITEM_CELL_KEYS, type ExportResponse, type ScalarFieldKey } from "@/lib/types";
import { DocumentViewer, type OverlayField } from "@/components/DocumentViewer";
import { FieldRow } from "@/components/FieldRow";
import { LineItemsTable } from "@/components/LineItemsTable";

const GROUPS = Array.from(new Set(FIELD_META.map((meta) => meta.group)));

export function DocumentReview({ documentId }: { documentId: string }) {
  const { document: doc, error: pollError, loading, setDocument } = usePolledDocument(documentId);
  const [selectedFieldPath, setSelectedFieldPath] = useState<string | null>(null);
  const [exportData, setExportData] = useState<ExportResponse | null>(null);
  const [exportBusy, setExportBusy] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const result = doc?.result ?? null;

  const overlayFields: OverlayField[] = useMemo(() => {
    if (!result) return [];
    const scalar: OverlayField[] = FIELD_META.map((meta) => ({
      path: meta.key,
      label: meta.label,
      bbox: result[meta.key].bbox,
      pageNumber: result[meta.key].page_number,
    }));
    const lineItems: OverlayField[] = result.line_items.flatMap((item) =>
      LINE_ITEM_CELL_KEYS.map((key) => ({
        path: `line_items.${item.row_index}.${key}`,
        label: `Row ${item.row_index + 1} — ${LINE_ITEM_CELL_LABELS[key]}`,
        bbox: item[key].bbox,
        pageNumber: item[key].page_number,
      })),
    );
    return [...scalar, ...lineItems];
  }, [result]);

  async function handleSave(fieldPath: string, value: string | null) {
    const applied = await submitCorrections(documentId, [{ field_path: fieldPath, value }]);
    if (doc) {
      setDocument({ ...doc, review_status: applied.review_status, result: applied.result });
    }
  }

  async function handleViewExport() {
    setExportBusy(true);
    setExportError(null);
    try {
      const data = await exportDocument(documentId);
      setExportData(data);
    } catch (err) {
      setExportError(err instanceof ApiError ? err.message : "Could not export this document.");
    } finally {
      setExportBusy(false);
    }
  }

  function handleDownload() {
    if (!exportData) return;
    const blob = new Blob([JSON.stringify(exportData, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${documentId}-export.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  if (loading && !doc) {
    return <p className="doc-meta">Loading…</p>;
  }

  if (pollError && !doc) {
    return (
      <p className="error-banner" role="alert">
        {pollError}
      </p>
    );
  }

  if (!doc) {
    return null;
  }

  return (
    <div>
      <h2>{doc.original_filename}</h2>
      <p className="doc-meta">
        {doc.media_type} · {(doc.size_bytes / 1024).toFixed(0)} KB · uploaded{" "}
        {new Date(doc.created_at).toLocaleString()}
      </p>

      {(doc.status === "pending" || doc.status === "processing") && (
        <div className="processing-state" role="status" aria-live="polite">
          <p>{doc.status === "pending" ? "Queued — waiting for a worker." : "Processing — running OCR and extraction…"}</p>
          <p className="doc-meta">This page updates automatically.</p>
        </div>
      )}

      {doc.status === "failed" && (
        <p className="error-banner" role="alert">
          {doc.error?.message ?? "Processing failed."}
          {doc.error?.code ? ` (${doc.error.code})` : ""}
        </p>
      )}

      {doc.status === "completed" && result && (
        <div className="review-layout">
          <DocumentViewer
            documentId={documentId}
            pageCount={doc.page_count}
            fields={overlayFields}
            selectedFieldPath={selectedFieldPath}
            onSelectField={setSelectedFieldPath}
          />

          <section className="panel-pane" aria-label="Extracted fields">
            <div className="panel-section">
              <h3>Overview</h3>
              <p className="doc-meta" style={{ padding: "0 0.85rem" }}>
                Language: {result.language} · Overall confidence:{" "}
                {Math.round(result.extraction_confidence * 100)}% · Review:{" "}
                {doc.review_status.replace("_", " ")}
              </p>
            </div>

            {GROUPS.map((group) => (
              <div className="panel-section" key={group}>
                <h3>{group}</h3>
                {FIELD_META.filter((meta) => meta.group === group).map((meta) => (
                  <FieldRow
                    key={meta.key}
                    fieldPath={meta.key}
                    label={meta.label}
                    field={result[meta.key as ScalarFieldKey]}
                    selected={selectedFieldPath === meta.key}
                    forceLtr={NUMERIC_FIELD_KEYS.has(meta.key)}
                    onSelect={() => setSelectedFieldPath(meta.key)}
                    onSave={(value) => handleSave(meta.key, value)}
                  />
                ))}
              </div>
            ))}

            <div className="panel-section">
              <h3>Line items</h3>
              <LineItemsTable
                items={result.line_items}
                selectedFieldPath={selectedFieldPath}
                onSelectField={setSelectedFieldPath}
                onSaveCell={handleSave}
              />
            </div>

            <div className="export-actions">
              <button type="button" onClick={handleViewExport} disabled={exportBusy}>
                {exportBusy ? "Loading…" : "View corrected export"}
              </button>
              <button type="button" className="primary" onClick={handleDownload} disabled={!exportData}>
                Download JSON
              </button>
            </div>
            {exportError && (
              <p className="error-banner" role="alert" style={{ margin: "0 0.85rem 0.75rem" }}>
                {exportError}
              </p>
            )}
            {exportData && (
              <pre
                style={{
                  margin: "0 0.85rem 0.85rem",
                  padding: "0.6rem",
                  background: "var(--color-bg-subtle)",
                  borderRadius: "var(--radius)",
                  overflow: "auto",
                  fontSize: "0.75rem",
                  maxHeight: "300px",
                }}
                data-testid="export-json"
              >
                {JSON.stringify(exportData, null, 2)}
              </pre>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
