import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@/lib/api";
import { UploadDropzone } from "@/components/UploadDropzone";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, uploadDocument: vi.fn() };
});

import { uploadDocument } from "@/lib/api";

describe("UploadDropzone", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("uploads a valid file and reports the new document id", async () => {
    vi.mocked(uploadDocument).mockResolvedValue({
      document_id: "doc-1",
      status: "pending",
      original_filename: "invoice.png",
      size_bytes: 10,
    });
    const onUploaded = vi.fn();
    render(<UploadDropzone onUploaded={onUploaded} />);

    const file = new File(["fake-bytes"], "invoice.png", { type: "image/png" });
    await userEvent.upload(screen.getByLabelText(/choose a file/i), file);

    await waitFor(() => expect(onUploaded).toHaveBeenCalledWith("doc-1"));
    expect(uploadDocument).toHaveBeenCalledWith(file);
  });

  it("shows the server's validation error and does not navigate away", async () => {
    // A file with an accepted extension/MIME type (so the browser's file
    // picker and this component's own client-side check both let it
    // through) whose *content* the server rejects — the case only the
    // server can catch, e.g. FR-1's content-sniffing check.
    vi.mocked(uploadDocument).mockRejectedValue(
      new ApiError("The file content does not match a PDF, PNG or JPEG.", "content_mismatch", "req-1", 415),
    );
    const onUploaded = vi.fn();
    render(<UploadDropzone onUploaded={onUploaded} />);

    const file = new File(["not really a png"], "invoice.png", { type: "image/png" });
    await userEvent.upload(screen.getByLabelText(/choose a file/i), file);

    expect(await screen.findByRole("alert")).toHaveTextContent(/does not match/i);
    expect(onUploaded).not.toHaveBeenCalled();
  });

  it("rejects an empty file before calling the API", async () => {
    render(<UploadDropzone onUploaded={vi.fn()} />);

    const file = new File([], "empty.png", { type: "image/png" });
    await userEvent.upload(screen.getByLabelText(/choose a file/i), file);

    expect(await screen.findByRole("alert")).toHaveTextContent(/empty/i);
    expect(uploadDocument).not.toHaveBeenCalled();
  });
});
