import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { makeField } from "@/test/fixtures";
import { LineItemsTable } from "@/components/LineItemsTable";
import type { LineItem } from "@/lib/types";

function makeItem(overrides: Partial<LineItem> = {}): LineItem {
  return {
    row_index: 0,
    description: makeField({ value: "Widgets" }),
    quantity: makeField({ value: "2" }),
    unit_price: makeField({ value: "10.00" }),
    tax: makeField({ value: "0.00" }),
    total: makeField({ value: "20.00" }),
    ...overrides,
  };
}

describe("LineItemsTable", () => {
  it("renders a message when there are no line items", () => {
    render(
      <LineItemsTable items={[]} selectedFieldPath={null} onSelectField={vi.fn()} onSaveCell={vi.fn()} />,
    );
    expect(screen.getByText(/no line items/i)).toBeInTheDocument();
  });

  it("selects a cell and shows its editor", async () => {
    const onSelectField = vi.fn();
    render(
      <LineItemsTable
        items={[makeItem()]}
        selectedFieldPath={null}
        onSelectField={onSelectField}
        onSaveCell={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByText("10.00"));
    expect(onSelectField).toHaveBeenCalledWith("line_items.0.unit_price");
  });

  it("saves a cell correction through onSaveCell", async () => {
    const onSaveCell = vi.fn().mockResolvedValue(undefined);
    render(
      <LineItemsTable
        items={[makeItem()]}
        selectedFieldPath="line_items.0.unit_price"
        onSelectField={vi.fn()}
        onSaveCell={onSaveCell}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /^correct$/i }));
    const input = screen.getByLabelText(/correction for row 1/i);
    await userEvent.clear(input);
    await userEvent.type(input, "12.50");
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSaveCell).toHaveBeenCalledWith("line_items.0.unit_price", "12.50");
  });

  it("marks a cell with no evidence", () => {
    render(
      <LineItemsTable
        items={[makeItem({ tax: makeField({ value: null, bbox: null, has_evidence: false, effective_value: null }) })]}
        selectedFieldPath={null}
        onSelectField={vi.fn()}
        onSaveCell={vi.fn()}
      />,
    );
    expect(screen.getByTitle(/no page evidence/i)).toBeInTheDocument();
  });
});
