import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { makeDocumentResponse, makeInvoice, makeField } from "@/test/fixtures";
import { DocumentReview } from "@/components/DocumentReview";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    getDocument: vi.fn(),
    submitCorrections: vi.fn(),
    exportDocument: vi.fn(),
  };
});

import { getDocument, submitCorrections, exportDocument } from "@/lib/api";

describe("DocumentReview", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows a queued state while the job is pending", async () => {
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse({ status: "pending", result: null }));
    render(<DocumentReview documentId="doc-1" />);
    expect(await screen.findByText(/queued/i)).toBeInTheDocument();
  });

  it("shows a processing state while the job runs", async () => {
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse({ status: "processing", result: null }));
    render(<DocumentReview documentId="doc-1" />);
    expect(await screen.findByText(/processing/i)).toBeInTheDocument();
  });

  it("shows the error message and code for a failed job", async () => {
    vi.mocked(getDocument).mockResolvedValue(
      makeDocumentResponse({
        status: "failed",
        result: null,
        error: { code: "ocr_failed", message: "Text recognition failed for this document.", request_id: "r1" },
      }),
    );
    render(<DocumentReview documentId="doc-1" />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/text recognition failed/i);
    expect(alert).toHaveTextContent(/ocr_failed/);
  });

  it("renders extracted fields for a completed document", async () => {
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse());
    render(<DocumentReview documentId="doc-1" />);
    expect(await screen.findByText("Acme Vendor")).toBeInTheDocument();
  });

  it("selecting a field opens its correction control", async () => {
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse());
    render(<DocumentReview documentId="doc-1" />);
    await userEvent.click(await screen.findByText("Acme Vendor"));
    expect(screen.getByRole("button", { name: /^correct$/i })).toBeInTheDocument();
  });

  it("saves a correction and refreshes the effective value in place", async () => {
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse());
    const corrected = makeInvoice({
      vendor_name: makeField({
        value: "Acme Vendor",
        human_corrected_value: "New Co",
        is_corrected: true,
        effective_value: "New Co",
      }),
    });
    vi.mocked(submitCorrections).mockResolvedValue({
      document_id: "doc-1",
      applied: 1,
      review_status: "in_review",
      result: corrected,
    });

    render(<DocumentReview documentId="doc-1" />);
    await userEvent.click(await screen.findByText("Acme Vendor"));
    await userEvent.click(screen.getByRole("button", { name: /^correct$/i }));
    const input = screen.getByLabelText(/correction for vendor name/i);
    await userEvent.clear(input);
    await userEvent.type(input, "New Co");
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));

    expect(await screen.findByText("New Co")).toBeInTheDocument();
    expect(submitCorrections).toHaveBeenCalledWith("doc-1", [{ field_path: "vendor_name", value: "New Co" }]);
  });

  it("shows missing evidence for a field with no bounding box", async () => {
    const invoice = makeInvoice({
      due_date: makeField({ value: null, bbox: null, has_evidence: false, effective_value: null, confidence: 0 }),
    });
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse({ result: invoice }));
    render(<DocumentReview documentId="doc-1" />);
    expect((await screen.findAllByText(/no page evidence/i)).length).toBeGreaterThan(0);
  });

  it("renders an Arabic field value with dir=rtl", async () => {
    const invoice = makeInvoice({
      vendor_name: makeField({ value: "شركة الاختبار", effective_value: "شركة الاختبار" }),
    });
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse({ result: invoice }));
    render(<DocumentReview documentId="doc-1" />);
    const value = await screen.findByText("شركة الاختبار");
    expect(value).toHaveAttribute("dir", "rtl");
  });

  it("loads and displays the corrected export", async () => {
    vi.mocked(getDocument).mockResolvedValue(makeDocumentResponse());
    vi.mocked(exportDocument).mockResolvedValue({
      document_id: "doc-1",
      review_status: "not_reviewed",
      exported_fields: makeInvoice(),
    });
    render(<DocumentReview documentId="doc-1" />);
    await screen.findByText("Acme Vendor");
    await userEvent.click(screen.getByRole("button", { name: /view corrected export/i }));
    expect(await screen.findByTestId("export-json")).toBeInTheDocument();
    expect(exportDocument).toHaveBeenCalledWith("doc-1");
  });
});
