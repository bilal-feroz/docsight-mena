"use client";

import { useState } from "react";
import { pageImageUrl } from "@/lib/api";
import type { BoundingBox } from "@/lib/types";

export interface OverlayField {
  path: string;
  label: string;
  bbox: BoundingBox | null;
  pageNumber: number | null;
}

interface DocumentViewerProps {
  documentId: string;
  pageCount: number;
  fields: OverlayField[];
  selectedFieldPath: string | null;
  onSelectField: (path: string) => void;
}

export function DocumentViewer({
  documentId,
  pageCount,
  fields,
  selectedFieldPath,
  onSelectField,
}: DocumentViewerProps) {
  const [currentPage, setCurrentPage] = useState(1);
  // Keyed by src so a stale size/error from the previous page never renders
  // over the new image while it loads — no reset effect needed.
  const [loaded, setLoaded] = useState<{ src: string; width: number; height: number } | null>(
    null,
  );
  const [erroredSrc, setErroredSrc] = useState<string | null>(null);
  const src = pageImageUrl(documentId, currentPage);
  const imageError = erroredSrc === src;
  const naturalSize = loaded && loaded.src === src ? loaded : null;

  const fieldsOnPage = fields.filter(
    (field) => field.bbox !== null && (field.pageNumber ?? 1) === currentPage,
  );

  return (
    <section className="viewer-pane" aria-label="Document page">
      <div className="viewer-toolbar">
        <span>
          Page {currentPage} of {pageCount}
        </span>
        {pageCount > 1 && (
          <div>
            <button
              type="button"
              onClick={() => setCurrentPage((page) => Math.max(1, page - 1))}
              disabled={currentPage <= 1}
            >
              Previous
            </button>{" "}
            <button
              type="button"
              onClick={() => setCurrentPage((page) => Math.min(pageCount, page + 1))}
              disabled={currentPage >= pageCount}
            >
              Next
            </button>
          </div>
        )}
      </div>
      <div className="viewer-canvas">
        {imageError ? (
          <p className="error-banner" role="alert">
            The page image could not be loaded.
          </p>
        ) : (
          // A plain <img> is deliberate: the source is a dynamically-sized
          // page rendered by the API, and the overlay math below depends on
          // reading the browser's own naturalWidth/naturalHeight from it.
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={src}
            alt={`Rendered page ${currentPage} of the document`}
            onLoad={(event) => {
              const img = event.currentTarget;
              setLoaded({ src, width: img.naturalWidth, height: img.naturalHeight });
            }}
            onError={() => setErroredSrc(src)}
          />
        )}
        {naturalSize && (
          <svg
            className="bbox-overlay"
            viewBox={`0 0 ${naturalSize.width} ${naturalSize.height}`}
            preserveAspectRatio="none"
            role="presentation"
            data-testid="bbox-overlay"
          >
            {fieldsOnPage.map((field) => {
              const bbox = field.bbox!;
              return (
                <rect
                  key={field.path}
                  data-field-path={field.path}
                  data-selected={field.path === selectedFieldPath}
                  x={bbox.x0}
                  y={bbox.y0}
                  width={bbox.x1 - bbox.x0}
                  height={bbox.y1 - bbox.y0}
                  style={{ pointerEvents: "auto", cursor: "pointer" }}
                  onClick={() => onSelectField(field.path)}
                >
                  <title>{field.label}</title>
                </rect>
              );
            })}
          </svg>
        )}
      </div>
    </section>
  );
}
