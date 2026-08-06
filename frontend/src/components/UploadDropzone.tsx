"use client";

import { useCallback, useId, useRef, useState } from "react";
import { ApiError, uploadDocument } from "@/lib/api";

const ACCEPTED_TYPES = ["application/pdf", "image/png", "image/jpeg"];

interface UploadDropzoneProps {
  onUploaded: (documentId: string) => void;
}

export function UploadDropzone({ onUploaded }: UploadDropzoneProps) {
  const [dragActive, setDragActive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const inputId = useId();

  const submit = useCallback(
    async (file: File) => {
      setError(null);

      if (file.size === 0) {
        setError("The file is empty.");
        return;
      }
      if (ACCEPTED_TYPES.length > 0 && !ACCEPTED_TYPES.includes(file.type) && file.type !== "") {
        // Content sniffing happens server-side too; this is just fast feedback.
        setError("Only PDF, PNG and JPEG files are accepted.");
        return;
      }

      setSubmitting(true);
      try {
        const accepted = await uploadDocument(file);
        onUploaded(accepted.document_id);
      } catch (err) {
        if (err instanceof ApiError) {
          setError(err.message);
        } else {
          setError("Upload failed. Check your connection and try again.");
        }
      } finally {
        setSubmitting(false);
      }
    },
    [onUploaded],
  );

  const onDrop = useCallback(
    (event: React.DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      setDragActive(false);
      const file = event.dataTransfer.files[0];
      if (file) void submit(file);
    },
    [submit],
  );

  const onFileInputChange = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      if (file) void submit(file);
      event.target.value = "";
    },
    [submit],
  );

  return (
    <div>
      <div
        className="dropzone"
        data-active={dragActive}
        onDragOver={(event) => {
          event.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={onDrop}
      >
        <p>Drag a PDF, PNG or JPEG invoice here, or</p>
        <label htmlFor={inputId}>
          <span style={{ textDecoration: "underline", cursor: "pointer" }}>
            {submitting ? "Uploading…" : "choose a file"}
          </span>
        </label>
        <input
          ref={inputRef}
          id={inputId}
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          onChange={onFileInputChange}
          disabled={submitting}
          style={{ position: "absolute", width: 1, height: 1, opacity: 0 }}
        />
      </div>
      {error && (
        <p className="error-banner" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
