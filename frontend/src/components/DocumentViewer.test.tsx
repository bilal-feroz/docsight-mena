import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { DocumentViewer, type OverlayField } from "@/components/DocumentViewer";

function loadImage(alt: RegExp, width: number, height: number) {
  const img = screen.getByAltText(alt) as HTMLImageElement;
  Object.defineProperty(img, "naturalWidth", { value: width, configurable: true });
  Object.defineProperty(img, "naturalHeight", { value: height, configurable: true });
  fireEvent.load(img);
  return img;
}

describe("DocumentViewer", () => {
  it("scales the SVG overlay to the image's natural pixel size", () => {
    const fields: OverlayField[] = [
      {
        path: "vendor_name",
        label: "Vendor name",
        bbox: { x0: 10, y0: 20, x1: 110, y1: 60, page_width: 1000, page_height: 1400 },
        pageNumber: 1,
      },
    ];
    render(
      <DocumentViewer
        documentId="doc-1"
        pageCount={1}
        fields={fields}
        selectedFieldPath={null}
        onSelectField={vi.fn()}
      />,
    );

    loadImage(/rendered page 1/i, 1000, 1400);

    const svg = screen.getByTestId("bbox-overlay");
    expect(svg).toHaveAttribute("viewBox", "0 0 1000 1400");
    const rect = svg.querySelector('rect[data-field-path="vendor_name"]');
    expect(rect).toHaveAttribute("x", "10");
    expect(rect).toHaveAttribute("y", "20");
    expect(rect).toHaveAttribute("width", "100");
    expect(rect).toHaveAttribute("height", "40");
  });

  it("stays aligned after the viewer is resized (viewBox scaling, not pixel math)", () => {
    const fields: OverlayField[] = [
      {
        path: "total_amount",
        label: "Total",
        bbox: { x0: 0, y0: 0, x1: 50, y1: 50, page_width: 500, page_height: 500 },
        pageNumber: 1,
      },
    ];
    render(
      <DocumentViewer
        documentId="doc-1"
        pageCount={1}
        fields={fields}
        selectedFieldPath={null}
        onSelectField={vi.fn()}
      />,
    );
    const img = loadImage(/rendered page 1/i, 500, 500);
    const svg = screen.getByTestId("bbox-overlay");
    const rect = svg.querySelector('rect[data-field-path="total_amount"]')!;

    // Simulating a container resize: the rendered CSS width changes, but the
    // overlay's coordinate system (viewBox, box geometry) must not, because
    // the SVG viewBox — not a JS-computed scale factor — is what keeps boxes
    // aligned across container sizes.
    Object.defineProperty(img, "clientWidth", { value: 240, configurable: true });
    fireEvent.resize(window);

    expect(svg).toHaveAttribute("viewBox", "0 0 500 500");
    expect(rect).toHaveAttribute("width", "50");
  });

  it("calls onSelectField when a box is clicked", () => {
    const onSelectField = vi.fn();
    const fields: OverlayField[] = [
      {
        path: "vendor_name",
        label: "Vendor name",
        bbox: { x0: 0, y0: 0, x1: 50, y1: 50, page_width: 500, page_height: 500 },
        pageNumber: 1,
      },
    ];
    render(
      <DocumentViewer
        documentId="doc-1"
        pageCount={1}
        fields={fields}
        selectedFieldPath={null}
        onSelectField={onSelectField}
      />,
    );
    loadImage(/rendered page 1/i, 500, 500);
    fireEvent.click(screen.getByTestId("bbox-overlay").querySelector('rect[data-field-path="vendor_name"]')!);
    expect(onSelectField).toHaveBeenCalledWith("vendor_name");
  });

  it("only renders boxes belonging to the current page", () => {
    const fields: OverlayField[] = [
      {
        path: "field_on_page_1",
        label: "Page 1 field",
        bbox: { x0: 0, y0: 0, x1: 50, y1: 50, page_width: 500, page_height: 500 },
        pageNumber: 1,
      },
      {
        path: "field_on_page_2",
        label: "Page 2 field",
        bbox: { x0: 0, y0: 0, x1: 50, y1: 50, page_width: 500, page_height: 500 },
        pageNumber: 2,
      },
    ];
    render(
      <DocumentViewer
        documentId="doc-1"
        pageCount={2}
        fields={fields}
        selectedFieldPath={null}
        onSelectField={vi.fn()}
      />,
    );
    loadImage(/rendered page 1/i, 500, 500);
    let svg = screen.getByTestId("bbox-overlay");
    expect(svg.querySelector('rect[data-field-path="field_on_page_1"]')).toBeInTheDocument();
    expect(svg.querySelector('rect[data-field-path="field_on_page_2"]')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    loadImage(/rendered page 2/i, 500, 500);
    svg = screen.getByTestId("bbox-overlay");
    expect(svg.querySelector('rect[data-field-path="field_on_page_2"]')).toBeInTheDocument();
    expect(svg.querySelector('rect[data-field-path="field_on_page_1"]')).not.toBeInTheDocument();
  });

  it("shows an error message when the page image fails to load", () => {
    render(
      <DocumentViewer
        documentId="doc-1"
        pageCount={1}
        fields={[]}
        selectedFieldPath={null}
        onSelectField={vi.fn()}
      />,
    );
    fireEvent.error(screen.getByAltText(/rendered page 1/i));
    expect(screen.getByRole("alert")).toHaveTextContent(/could not be loaded/i);
  });
});
