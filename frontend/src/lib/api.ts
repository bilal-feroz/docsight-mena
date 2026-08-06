import type {
  CorrectionApplied,
  DocumentResponse,
  DocumentSummary,
  ExportResponse,
  FieldCorrection,
  ReviewStatus,
  UploadAccepted,
} from "@/lib/types";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

/** Raised for any non-2xx API response, carrying the server's error body. */
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly code: string,
    public readonly requestId: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function parseErrorBody(response: Response): Promise<{ code: string; message: string; requestId: string }> {
  try {
    const body = (await response.json()) as { error?: { code?: string; message?: string; request_id?: string } };
    return {
      code: body.error?.code ?? "unknown_error",
      message: body.error?.message ?? "The request failed.",
      requestId: body.error?.request_id ?? "",
    };
  } catch {
    return { code: "unknown_error", message: "The request failed.", requestId: "" };
  }
}

async function handle<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const { code, message, requestId } = await parseErrorBody(response);
    throw new ApiError(message, code, requestId, response.status);
  }
  return (await response.json()) as T;
}

export async function uploadDocument(file: File): Promise<UploadAccepted> {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch(`${API_BASE_URL}/documents`, {
    method: "POST",
    body: formData,
  });
  return handle<UploadAccepted>(response);
}

export async function listDocuments(limit = 50): Promise<DocumentSummary[]> {
  const response = await fetch(`${API_BASE_URL}/documents?limit=${limit}`, {
    cache: "no-store",
  });
  return handle<DocumentSummary[]>(response);
}

export async function getDocument(documentId: string): Promise<DocumentResponse> {
  const response = await fetch(`${API_BASE_URL}/documents/${documentId}`, {
    cache: "no-store",
  });
  return handle<DocumentResponse>(response);
}

export function pageImageUrl(documentId: string, pageNumber: number): string {
  return `${API_BASE_URL}/documents/${documentId}/pages/${pageNumber}/image`;
}

export async function submitCorrections(
  documentId: string,
  corrections: FieldCorrection[],
): Promise<CorrectionApplied> {
  const response = await fetch(`${API_BASE_URL}/documents/${documentId}/fields`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ corrections }),
  });
  return handle<CorrectionApplied>(response);
}

export async function setReviewStatus(
  documentId: string,
  reviewStatus: ReviewStatus,
): Promise<DocumentResponse> {
  const response = await fetch(`${API_BASE_URL}/documents/${documentId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ review_status: reviewStatus }),
  });
  return handle<DocumentResponse>(response);
}

export async function exportDocument(documentId: string): Promise<ExportResponse> {
  const response = await fetch(`${API_BASE_URL}/documents/${documentId}/export`, {
    cache: "no-store",
  });
  return handle<ExportResponse>(response);
}
