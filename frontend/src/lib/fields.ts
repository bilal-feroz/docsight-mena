import type { ScalarFieldKey } from "@/lib/types";

export interface FieldMeta {
  key: ScalarFieldKey;
  label: string;
  group: "Classification" | "Vendor" | "Customer" | "Identifiers" | "Dates" | "Money";
}

/** Display order and grouping, matching the section comments in
 * backend/docsight/schemas/invoice.py. */
export const FIELD_META: FieldMeta[] = [
  { key: "document_type", label: "Document type", group: "Classification" },
  { key: "vendor_name", label: "Vendor name", group: "Vendor" },
  { key: "vendor_address", label: "Vendor address", group: "Vendor" },
  { key: "vendor_tax_registration_number", label: "Vendor TRN", group: "Vendor" },
  { key: "customer_name", label: "Customer name", group: "Customer" },
  { key: "invoice_number", label: "Invoice number", group: "Identifiers" },
  { key: "purchase_order_number", label: "Purchase order number", group: "Identifiers" },
  { key: "issue_date", label: "Issue date", group: "Dates" },
  { key: "due_date", label: "Due date", group: "Dates" },
  { key: "currency", label: "Currency", group: "Money" },
  { key: "subtotal", label: "Subtotal", group: "Money" },
  { key: "vat_amount", label: "VAT amount", group: "Money" },
  { key: "total_amount", label: "Total amount", group: "Money" },
  { key: "payment_terms", label: "Payment terms", group: "Money" },
];

/** Fields whose value is inherently numeric/coded and must stay `dir="ltr"`
 * even inside an Arabic-dominant document (docs/architecture.md, Frontend). */
export const NUMERIC_FIELD_KEYS = new Set<ScalarFieldKey>([
  "issue_date",
  "due_date",
  "currency",
  "subtotal",
  "vat_amount",
  "total_amount",
  "invoice_number",
  "purchase_order_number",
  "vendor_tax_registration_number",
]);

export const LINE_ITEM_CELL_LABELS: Record<string, string> = {
  description: "Description",
  quantity: "Qty",
  unit_price: "Unit price",
  tax: "Tax",
  total: "Total",
};

export const NUMERIC_LINE_ITEM_CELLS = new Set(["quantity", "unit_price", "tax", "total"]);
