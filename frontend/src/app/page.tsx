"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { listDocuments } from "@/lib/api";
import type { DocumentSummary } from "@/lib/types";
import { UploadDropzone } from "@/components/UploadDropzone";

export default function HomePage() {
  const router = useRouter();
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    listDocuments()
      .then(setDocuments)
      .catch(() => setLoadError("Could not load recent documents."));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return (
    <div className="container">
      <h2>Upload an invoice</h2>
      <p className="doc-meta">
        PDF, PNG or JPEG. Extraction runs in the background — you&apos;ll be taken to
        the review page once it&apos;s queued.
      </p>
      <UploadDropzone
        onUploaded={(documentId) => router.push(`/documents/${documentId}`)}
      />

      <h2 style={{ marginTop: "2rem" }}>Recent documents</h2>
      {loadError && (
        <p className="error-banner" role="alert">
          {loadError}
        </p>
      )}
      {documents.length === 0 && !loadError ? (
        <p className="doc-meta">No documents uploaded yet.</p>
      ) : (
        <ul className="document-list">
          {documents.map((doc) => (
            <li key={doc.document_id}>
              <Link href={`/documents/${doc.document_id}`}>{doc.original_filename}</Link>
              <span className="status-pill" data-status={doc.status}>
                {doc.status}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
