/**
 * Wire types mirroring backend/docsight/schemas/{api,invoice,enums,geometry}.py.
 * Kept hand-written and in sync rather than generated: the backend has no
 * OpenAPI-to-TS pipeline in v0.1, and the schema surface is small and stable.
 */

export type DocumentStatus = "pending" | "processing" | "completed" | "failed";

export type ReviewStatus = "not_reviewed" | "in_review" | "approved" | "rejected";

export type ExtractionMethod =
  | "label_match"
  | "regex"
  | "spatial"
  | "computed"
  | "oracle"
  | "human"
  | "none";

export type Language = "ar" | "en" | "mixed";

export type Currency = "AED" | "SAR" | "USD";

export type DocumentType =
  | "tax_invoice"
  | "proforma_invoice"
  | "purchase_order"
  | "receipt"
  | "credit_note"
  | "unknown";

export interface BoundingBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  page_width: number;
  page_height: number;
}

export interface ExtractedField<T> {
  value: string | null;
  normalized_value: T | null;
  confidence: number;
  page_number: number | null;
  bbox: BoundingBox | null;
  extraction_method: ExtractionMethod;
  human_corrected_value: string | null;
  needs_review: boolean;
  notes: string[];
  is_present: boolean;
  is_corrected: boolean;
  effective_value: string | null;
  has_evidence: boolean;
}

export interface LineItem {
  row_index: number;
  description: ExtractedField<string>;
  quantity: ExtractedField<string>;
  unit_price: ExtractedField<string>;
  tax: ExtractedField<string>;
  total: ExtractedField<string>;
}

/** Keys of {@link LineItem} that hold a correctable cell. */
export const LINE_ITEM_CELL_KEYS = [
  "description",
  "quantity",
  "unit_price",
  "tax",
  "total",
] as const;
export type LineItemCellKey = (typeof LINE_ITEM_CELL_KEYS)[number];

export interface InvoiceDocument {
  document_type: ExtractedField<DocumentType>;
  language: Language;
  vendor_name: ExtractedField<string>;
  vendor_address: ExtractedField<string>;
  vendor_tax_registration_number: ExtractedField<string>;
  customer_name: ExtractedField<string>;
  invoice_number: ExtractedField<string>;
  purchase_order_number: ExtractedField<string>;
  issue_date: ExtractedField<string>;
  due_date: ExtractedField<string>;
  currency: ExtractedField<Currency>;
  subtotal: ExtractedField<string>;
  vat_amount: ExtractedField<string>;
  total_amount: ExtractedField<string>;
  payment_terms: ExtractedField<string>;
  line_items: LineItem[];
  review_status: ReviewStatus;
  page_count: number;
  ocr_provider: string;
  pipeline_version: string;
  extraction_confidence: number;
  fields_needing_review: string[];
}

/** Keys of {@link InvoiceDocument} that hold a scalar correctable field. */
export const SCALAR_FIELD_KEYS = [
  "document_type",
  "vendor_name",
  "vendor_address",
  "vendor_tax_registration_number",
  "customer_name",
  "invoice_number",
  "purchase_order_number",
  "issue_date",
  "due_date",
  "currency",
  "subtotal",
  "vat_amount",
  "total_amount",
  "payment_terms",
] as const;
export type ScalarFieldKey = (typeof SCALAR_FIELD_KEYS)[number];

export interface ErrorDetail {
  code: string;
  message: string;
  request_id: string;
}

export interface UploadAccepted {
  document_id: string;
  status: DocumentStatus;
  original_filename: string;
  size_bytes: number;
}

export interface DocumentSummary {
  document_id: string;
  status: DocumentStatus;
  review_status: ReviewStatus;
  original_filename: string;
  page_count: number;
  created_at: string;
}

export interface DocumentResponse {
  document_id: string;
  status: DocumentStatus;
  review_status: ReviewStatus;
  original_filename: string;
  media_type: string;
  size_bytes: number;
  page_count: number;
  timings_ms: Record<string, number>;
  error: ErrorDetail | null;
  created_at: string;
  updated_at: string;
  result: InvoiceDocument | null;
}

export interface FieldCorrection {
  field_path: string;
  value: string | null;
}

export interface CorrectionApplied {
  document_id: string;
  applied: number;
  review_status: ReviewStatus;
  result: InvoiceDocument;
}

export interface ExportResponse {
  document_id: string;
  review_status: ReviewStatus;
  exported_fields: InvoiceDocument;
}
