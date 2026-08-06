import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { usePolledDocument } from "@/lib/usePolledDocument";
import { makeDocumentResponse } from "@/test/fixtures";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, getDocument: vi.fn() };
});

import { getDocument } from "@/lib/api";

describe("usePolledDocument", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("polls at an interval while processing and stops at a terminal status", async () => {
    vi.mocked(getDocument)
      .mockResolvedValueOnce(makeDocumentResponse({ status: "processing", result: null }))
      .mockResolvedValueOnce(makeDocumentResponse({ status: "completed" }));

    const { result } = renderHook(() => usePolledDocument("doc-1"));

    // waitFor's own polling uses setTimeout too, which is now fake — flush
    // the initial fetch's microtasks directly instead of racing against it.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.document?.status).toBe("processing");
    expect(getDocument).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(result.current.document?.status).toBe("completed");
    expect(getDocument).toHaveBeenCalledTimes(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    // No further polling once the job is completed.
    expect(getDocument).toHaveBeenCalledTimes(2);
  });

  it("surfaces a fetch error without crashing", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(getDocument).mockRejectedValue(new ApiError("Document not found.", "not_found", "req-1", 404));

    const { result } = renderHook(() => usePolledDocument("missing"));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.error).toBe("Document not found.");
    expect(result.current.document).toBeNull();
  });
});
