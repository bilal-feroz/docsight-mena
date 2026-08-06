"use client";

import { LINE_ITEM_CELL_LABELS, NUMERIC_LINE_ITEM_CELLS } from "@/lib/fields";
import { detectDirection } from "@/lib/script";
import { LINE_ITEM_CELL_KEYS, type LineItem, type LineItemCellKey } from "@/lib/types";
import { FieldRow } from "@/components/FieldRow";

interface LineItemsTableProps {
  items: LineItem[];
  selectedFieldPath: string | null;
  onSelectField: (path: string) => void;
  onSaveCell: (path: string, value: string | null) => Promise<void>;
}

const LINE_ITEM_PATH = /^line_items\.(\d+)\.(\w+)$/;

export function LineItemsTable({
  items,
  selectedFieldPath,
  onSelectField,
  onSaveCell,
}: LineItemsTableProps) {
  if (items.length === 0) {
    return <p className="doc-meta" style={{ padding: "0 0.85rem" }}>No line items extracted.</p>;
  }

  const match = selectedFieldPath?.match(LINE_ITEM_PATH);
  const selectedRow = match ? Number(match[1]) : null;
  const selectedKey = match ? (match[2] as LineItemCellKey) : null;
  const selectedItem = selectedRow !== null ? items.find((item) => item.row_index === selectedRow) : null;
  const selectedField = selectedItem && selectedKey ? selectedItem[selectedKey] : null;

  return (
    <div>
      <div className="line-items-table-wrap">
        <table className="line-items-table">
          <thead>
            <tr>
              {LINE_ITEM_CELL_KEYS.map((key) => (
                <th key={key}>{LINE_ITEM_CELL_LABELS[key]}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.row_index}>
                {LINE_ITEM_CELL_KEYS.map((key) => {
                  const field = item[key];
                  const path = `line_items.${item.row_index}.${key}`;
                  const dir = NUMERIC_LINE_ITEM_CELLS.has(key)
                    ? "ltr"
                    : detectDirection(field.effective_value ?? field.value);
                  return (
                    <td key={key} data-selected={path === selectedFieldPath}>
                      <button
                        type="button"
                        className="field-row-trigger"
                        style={{ padding: "0.25rem 0.35rem" }}
                        onClick={() => onSelectField(path)}
                        onFocus={() => onSelectField(path)}
                      >
                        <span dir={dir}>{field.effective_value ?? "—"}</span>
                        {!field.has_evidence && (
                          <span className="badge-no-evidence" title="No page evidence">
                            {" "}
                            ⚠
                          </span>
                        )}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {selectedField && selectedRow !== null && selectedKey && (
        <FieldRow
          fieldPath={selectedFieldPath!}
          label={`Row ${selectedRow + 1} — ${LINE_ITEM_CELL_LABELS[selectedKey]}`}
          field={selectedField}
          selected
          forceLtr={NUMERIC_LINE_ITEM_CELLS.has(selectedKey)}
          onSelect={() => onSelectField(selectedFieldPath!)}
          onSave={(value) => onSaveCell(selectedFieldPath!, value)}
        />
      )}
    </div>
  );
}
