import type { BoundingBox, DocumentResponse, ExtractedField, InvoiceDocument } from "@/lib/types";

export function makeBBox(overrides: Partial<BoundingBox> = {}): BoundingBox {
  return { x0: 10, y0: 10, x1: 110, y1: 40, page_width: 1000, page_height: 1400, ...overrides };
}

export function makeField<T>(overrides: Partial<ExtractedField<T>> = {}): ExtractedField<T> {
  const value = "value" in overrides ? overrides.value! : "Sample";
  const humanCorrected = overrides.human_corrected_value ?? null;
  return {
    value,
    normalized_value: value as unknown as T | null,
    confidence: 0.9,
    page_number: 1,
    bbox: makeBBox(),
    extraction_method: "label_match",
    human_corrected_value: humanCorrected,
    needs_review: false,
    notes: [],
    is_present: value !== null || humanCorrected !== null,
    is_corrected: humanCorrected !== null,
    effective_value: humanCorrected ?? value,
    has_evidence: true,
    ...overrides,
  };
}

export function makeInvoice(overrides: Partial<InvoiceDocument> = {}): InvoiceDocument {
  return {
    document_type: makeField({ value: "tax_invoice" }),
    language: "en",
    vendor_name: makeField({ value: "Acme Vendor" }),
    vendor_address: makeField({ value: "123 Street" }),
    vendor_tax_registration_number: makeField({ value: "TRN123" }),
    customer_name: makeField({ value: "Acme Customer" }),
    invoice_number: makeField({ value: "INV-1" }),
    purchase_order_number: makeField({ value: "PO-1" }),
    issue_date: makeField({ value: "2026-01-01" }),
    due_date: makeField({ value: "2026-02-01" }),
    currency: makeField({ value: "AED" }),
    subtotal: makeField({ value: "100.00" }),
    vat_amount: makeField({ value: "5.00" }),
    total_amount: makeField({ value: "105.00" }),
    payment_terms: makeField({ value: "Net 30" }),
    line_items: [],
    review_status: "not_reviewed",
    page_count: 1,
    ocr_provider: "oracle",
    pipeline_version: "0.1.0",
    extraction_confidence: 0.9,
    fields_needing_review: [],
    ...overrides,
  };
}

export function makeDocumentResponse(overrides: Partial<DocumentResponse> = {}): DocumentResponse {
  return {
    document_id: "doc-1",
    status: "completed",
    review_status: "not_reviewed",
    original_filename: "invoice.pdf",
    media_type: "application/pdf",
    size_bytes: 1000,
    page_count: 1,
    timings_ms: { total: 500 },
    error: null,
    created_at: "2026-08-01T10:00:00Z",
    updated_at: "2026-08-01T10:00:05Z",
    result: makeInvoice(),
    ...overrides,
  };
}
