import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@/lib/api";
import { makeField } from "@/test/fixtures";
import { FieldRow } from "@/components/FieldRow";

describe("FieldRow", () => {
  it("shows the predicted value and a confidence band", () => {
    const field = makeField({ value: "Acme", confidence: 0.92 });
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={field}
        selected={false}
        onSelect={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText("Acme")).toBeInTheDocument();
    expect(screen.getByText(/high confidence/i)).toBeInTheDocument();
  });

  it("shows the effective (corrected) value distinctly from the prediction", () => {
    const field = makeField({
      value: "Acme",
      human_corrected_value: "Acme Corp",
      is_corrected: true,
      effective_value: "Acme Corp",
    });
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={field}
        selected
        onSelect={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText("Acme Corp")).toBeInTheDocument();
    expect(screen.getByText(/corrected/i)).toBeInTheDocument();
    expect(screen.getByText("Predicted").nextElementSibling).toHaveTextContent("Acme");
  });

  it("flags a field with no page evidence", () => {
    const field = makeField({
      value: null,
      bbox: null,
      has_evidence: false,
      effective_value: null,
      confidence: 0,
    });
    render(
      <FieldRow
        fieldPath="due_date"
        label="Due date"
        field={field}
        selected={false}
        onSelect={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText(/no page evidence/i)).toBeInTheDocument();
    expect(screen.getByText(/not extracted/i)).toBeInTheDocument();
  });

  it("selects itself when it receives keyboard focus", async () => {
    const onSelect = vi.fn();
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={makeField()}
        selected={false}
        onSelect={onSelect}
        onSave={vi.fn()}
      />,
    );
    await userEvent.tab();
    expect(onSelect).toHaveBeenCalled();
  });

  it("saves a correction with the typed value", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={makeField({ value: "Acme" })}
        selected
        onSelect={vi.fn()}
        onSave={onSave}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /^correct$/i }));
    const input = screen.getByLabelText(/correction for vendor name/i);
    await userEvent.clear(input);
    await userEvent.type(input, "New Value");
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave).toHaveBeenCalledWith("New Value");
  });

  it("clearing the input saves a null correction", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={makeField({ value: "Acme" })}
        selected
        onSelect={vi.fn()}
        onSave={onSave}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /^correct$/i }));
    await userEvent.clear(screen.getByLabelText(/correction for vendor name/i));
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(onSave).toHaveBeenCalledWith(null);
  });

  it("shows an error and keeps the editor open when saving fails", async () => {
    const onSave = vi.fn().mockRejectedValue(new ApiError("unknown field", "unknown_field", "req-1", 422));
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={makeField({ value: "Acme" })}
        selected
        onSelect={vi.fn()}
        onSave={onSave}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /^correct$/i }));
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/unknown field/i);
    expect(screen.getByLabelText(/correction for vendor name/i)).toBeInTheDocument();
  });

  it("can cancel an in-progress correction without saving", async () => {
    const onSave = vi.fn();
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={makeField({ value: "Acme" })}
        selected
        onSelect={vi.fn()}
        onSave={onSave}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /^correct$/i }));
    await userEvent.type(screen.getByLabelText(/correction for vendor name/i), " typed");
    await userEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onSave).not.toHaveBeenCalled();
    expect(screen.queryByLabelText(/correction for vendor name/i)).not.toBeInTheDocument();
  });

  it("renders an Arabic value with dir=rtl", () => {
    const field = makeField({ value: "شركة الاختبار", effective_value: "شركة الاختبار" });
    render(
      <FieldRow
        fieldPath="vendor_name"
        label="Vendor name"
        field={field}
        selected={false}
        onSelect={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText("شركة الاختبار")).toHaveAttribute("dir", "rtl");
  });

  it("forces dir=ltr for numeric fields regardless of forceLtr override", () => {
    const field = makeField({ value: "١٢٣٫٠٠", effective_value: "١٢٣٫٠٠" });
    render(
      <FieldRow
        fieldPath="total_amount"
        label="Total amount"
        field={field}
        selected={false}
        forceLtr
        onSelect={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText("١٢٣٫٠٠")).toHaveAttribute("dir", "ltr");
  });
});
