"""Synthetic bilingual invoice generator.

Produces an image plus exact machine-readable ground truth: every field and
every line-item cell carries the bounding box of the pixels that render it,
recorded at draw time rather than recovered afterwards.

    python -m synthetic.generate --seed 42 --count 12 --out ../data/synthetic/dev
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from PIL import Image

from docsight.config import ensure_utf8_stdio, get_settings
from docsight.schemas.enums import (
    Currency,
    DocumentType,
    ExtractionMethod,
    Language,
    TextDirection,
)
from docsight.schemas.invoice import ExtractedField, InvoiceDocument, LineItem
from docsight.schemas.ocr import OcrToken
from synthetic import layout as L  # noqa: N812
from synthetic.canvas import Canvas, TextRun
from synthetic.content import CURRENCY_WORDS, GeneratedContent, generate_content
from synthetic.fonts import DEV_FONTS, EVAL_FONTS, FontSpec, fonts_dir, require_fonts
from synthetic.glyphs import GlyphFont, assert_renders_arabic, load_font
from synthetic.labels import DOCUMENT_TITLES, TABLE_HEADERS, label_for
from synthetic.shaping import run_width

DOCUMENT_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class GenerationSpec:
    doc_id: str
    seed: int
    language: Language
    template: str
    font_filename: str
    currency: Currency


@dataclass
class GeneratedDocument:
    spec: GenerationSpec
    image: Image.Image
    ground_truth: InvoiceDocument
    tokens: list[OcrToken]

    def ground_truth_payload(self) -> dict[str, object]:
        """Serialisable ground truth, including the replayable token layer."""
        return {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "doc_id": self.spec.doc_id,
            "seed": self.spec.seed,
            "language": self.spec.language.value,
            "template": self.spec.template,
            "font": self.spec.font_filename,
            "currency": self.spec.currency.value,
            "page_size": [self.image.width, self.image.height],
            "fields": self.ground_truth.model_dump(mode="json"),
            "tokens": [token.model_dump(mode="json") for token in self.tokens],
        }


class _Renderer:
    """Draws one invoice and records a TextRun for every ground-truth value."""

    def __init__(self, content: GeneratedContent, language: Language, font_path: Path) -> None:
        self.content = content
        self.language = language
        self.rtl = language == Language.AR
        self.bilingual = language == Language.MIXED
        # Mixed pages use Arabic prose with Latin identifiers, laid out RTL.
        self.arabic_prose = language in (Language.AR, Language.MIXED)
        self.direction = TextDirection.RTL if self.rtl or self.bilingual else TextDirection.LTR
        self.mirror = self.rtl or self.bilingual

        self.canvas = Canvas(L.PAGE_WIDTH, L.PAGE_HEIGHT)
        # Checked on every document, not once at setup. A font that cannot
        # render Arabic must stop generation here rather than emit tofu that
        # only an OCR benchmark reveals - which is exactly what happened with
        # Scheherazade New (docs/arabic-rendering-fix.md).
        assert_renders_arabic(load_font(str(font_path), L.BODY_SIZE))
        self.title_font = load_font(str(font_path), L.TITLE_SIZE)
        self.heading_font = load_font(str(font_path), L.HEADING_SIZE)
        self.body_font = load_font(str(font_path), L.BODY_SIZE)
        self.small_font = load_font(str(font_path), L.SMALL_SIZE)

        self.runs: dict[str, TextRun] = {}
        self.row_runs: list[dict[str, TextRun]] = []

    # -- helpers -----------------------------------------------------------

    def _label(self, field: str) -> str:
        return label_for(field, arabic=self.arabic_prose, bilingual=self.bilingual)

    def _draw_leading(self, text: str, y: float, font: GlyphFont) -> TextRun:
        """Draw at the natural starting edge for the page direction."""
        return self.canvas.text(
            text, x=L.leading_x(rtl=self.mirror), y=y, font=font, direction=self.direction
        )

    def _draw_at_end(self, text: str, y: float, font: GlyphFont, edge: float) -> TextRun:
        """Draw so the text finishes at ``edge``, whatever the direction."""
        if self.direction == TextDirection.RTL:
            return self.canvas.text(text, x=edge, y=y, font=font, direction=TextDirection.RTL)
        start = edge - run_width(text, font)
        return self.canvas.text(text, x=start, y=y, font=font, direction=TextDirection.LTR)

    def _labelled_value(
        self, field: str, value: str, y: float, *, align: str, label_gap: float = 12
    ) -> TextRun:
        """Draw ``label: value`` as a unit and return the run for the value alone.

        Only the value's box becomes ground truth. The label is drawn as
        separate text so the extractor has to *find* it rather than being handed
        a pre-combined region.

        ``align`` is ``"start"`` (against the page's leading margin) or
        ``"end"`` (against the opposite margin). The whole label+value pair is
        measured first and placed as a block, because positioning the value
        relative to the label's *drawn* extent silently overlaps the two
        whenever the value runs in the opposite direction from the label — which
        is exactly the case for a Latin invoice number on an Arabic page.
        """
        label_text = f"{self._label(field)}:"
        label_w = run_width(label_text, self.body_font)
        value_w = run_width(value, self.body_font)
        total_w = label_w + label_gap + value_w
        value_is_rtl = not self._is_latin(value)

        if self.mirror:
            # RTL page: the block reads right-to-left from `right`.
            right = L.CONTENT_RIGHT if align == "start" else L.MARGIN + total_w
            self.canvas.text(
                label_text, x=right, y=y, font=self.body_font, direction=TextDirection.RTL
            )
            value_right = right - label_w - label_gap
            if value_is_rtl:
                return self.canvas.text(
                    value, x=value_right, y=y, font=self.body_font, direction=TextDirection.RTL
                )
            return self.canvas.text(
                value,
                x=value_right - value_w,
                y=y,
                font=self.body_font,
                direction=TextDirection.LTR,
            )

        # LTR page: the block reads left-to-right from `left`.
        left = L.MARGIN if align == "start" else L.CONTENT_RIGHT - total_w
        self.canvas.text(label_text, x=left, y=y, font=self.body_font, direction=TextDirection.LTR)
        value_left = left + label_w + label_gap
        if value_is_rtl:
            return self.canvas.text(
                value,
                x=value_left + value_w,
                y=y,
                font=self.body_font,
                direction=TextDirection.RTL,
            )
        return self.canvas.text(
            value, x=value_left, y=y, font=self.body_font, direction=TextDirection.LTR
        )

    @staticmethod
    def _is_latin(value: str) -> bool:
        return all(ord(char) < 0x0590 for char in value)

    def _money(self, amount: Decimal) -> str:
        symbol = CURRENCY_WORDS[self.content.currency][0]
        return f"{symbol} {amount:,.2f}"

    # -- sections ----------------------------------------------------------

    def _draw_header(self) -> None:
        english_title, arabic_title = DOCUMENT_TITLES["tax_invoice"]
        title = (
            f"{english_title} / {arabic_title}"
            if self.bilingual
            else (arabic_title if self.rtl else english_title)
        )
        self.runs["document_type"] = self.canvas.text(
            title,
            x=L.leading_x(rtl=self.mirror),
            y=L.TITLE_Y,
            font=self.title_font,
            direction=self.direction,
        )

        self.runs["vendor_name"] = self._draw_leading(
            self.content.vendor.for_language(self.arabic_prose), L.VENDOR_Y, self.heading_font
        )
        self.runs["vendor_address"] = self._draw_leading(
            self.content.vendor_address.for_language(self.arabic_prose),
            L.VENDOR_Y + L.LINE_STEP,
            self.small_font,
        )
        self.runs["vendor_tax_registration_number"] = self._labelled_value(
            "vendor_tax_registration_number",
            self.content.vendor_trn,
            L.VENDOR_Y + 2 * L.LINE_STEP,
            align="start",
        )

    def _draw_meta(self) -> None:
        """Invoice metadata, on the opposite margin from the vendor block."""
        entries = (
            ("invoice_number", self.content.invoice_number),
            ("issue_date", self.content.issue_date.strftime("%d/%m/%Y")),
            ("due_date", self.content.due_date.strftime("%d/%m/%Y")),
            ("purchase_order_number", self.content.purchase_order_number),
        )
        for index, (field, value) in enumerate(entries):
            self.runs[field] = self._labelled_value(
                field, value, L.META_Y + index * L.LINE_STEP, align="end"
            )

    def _draw_customer(self) -> None:
        edge = L.leading_x(rtl=self.mirror)
        self.canvas.text(
            f"{self._label('customer_name')}:",
            x=edge,
            y=L.BILL_TO_Y,
            font=self.body_font,
            direction=self.direction,
        )
        self.runs["customer_name"] = self._draw_leading(
            self.content.customer.for_language(self.arabic_prose),
            L.BILL_TO_Y + L.LINE_STEP,
            self.heading_font,
        )

    def _draw_table(self) -> float:
        columns = L.columns_for(rtl=self.mirror)
        header_top = L.TABLE_TOP
        self.canvas.box(
            x0=L.MARGIN - 8,
            y0=header_top - 8,
            x1=L.CONTENT_RIGHT + 8,
            y1=header_top + L.ROW_HEIGHT - 12,
        )

        for column in columns:
            english, arabic = TABLE_HEADERS[column.key]
            header = arabic if self.arabic_prose else english
            if column.numeric:
                self._draw_at_end(header, header_top, self.small_font, column.right)
            elif self.direction == TextDirection.RTL:
                self.canvas.text(
                    header,
                    x=column.right,
                    y=header_top,
                    font=self.small_font,
                    direction=TextDirection.RTL,
                )
            else:
                self.canvas.text(
                    header,
                    x=column.left,
                    y=header_top,
                    font=self.small_font,
                    direction=TextDirection.LTR,
                )

        y = header_top + L.ROW_HEIGHT
        for item in self.content.line_items:
            self.canvas.rule(y=y - 8, x0=L.MARGIN, x1=L.CONTENT_RIGHT, fill=220, width=1)
            cells: dict[str, TextRun] = {}
            values = {
                "description": item.description.for_language(self.arabic_prose),
                "quantity": f"{item.quantity:,.0f}",
                "unit_price": f"{item.unit_price:,.2f}",
                "tax": f"{item.tax:,.2f}",
                "total": f"{item.total:,.2f}",
            }
            for column in columns:
                value = values[column.key]
                if column.numeric:
                    # Numbers always read left-to-right, even on an RTL page.
                    start = column.right - run_width(value, self.body_font)
                    cells[column.key] = self.canvas.text(
                        value, x=start, y=y, font=self.body_font, direction=TextDirection.LTR
                    )
                elif self.direction == TextDirection.RTL:
                    cells[column.key] = self.canvas.text(
                        value,
                        x=column.right,
                        y=y,
                        font=self.body_font,
                        direction=TextDirection.RTL,
                    )
                else:
                    cells[column.key] = self.canvas.text(
                        value, x=column.left, y=y, font=self.body_font, direction=TextDirection.LTR
                    )
            self.row_runs.append(cells)
            y += L.ROW_HEIGHT

        self.canvas.rule(y=y - 8, x0=L.MARGIN, x1=L.CONTENT_RIGHT, fill=160, width=2)
        return y

    def _draw_totals(self, table_bottom: float) -> None:
        y = table_bottom + L.TOTALS_GAP
        totals_edge = L.columns_for(rtl=self.mirror)[-1].right
        label_edge = L.columns_for(rtl=self.mirror)[2].right

        entries = (
            ("subtotal", self.content.subtotal),
            ("vat_amount", self.content.vat_amount),
            ("total_amount", self.content.total_amount),
        )
        for field, amount in entries:
            label = self._label(field)
            if field == "vat_amount" and self.content.vat_rate > 0:
                label = f"{label} ({self.content.vat_rate:.0f}%)"
            self._draw_at_end(label, y, self.body_font, label_edge)
            self.runs[field] = self._draw_at_end(
                self._money(amount), y, self.body_font, totals_edge
            )
            y += L.LINE_STEP

        self.runs["payment_terms"] = self._labelled_value(
            "payment_terms",
            self.content.payment_terms.for_language(self.arabic_prose),
            y + L.TOTALS_GAP,
            align="start",
        )

    def render(self) -> Canvas:
        self._draw_header()
        self._draw_meta()
        self._draw_customer()
        table_bottom = self._draw_table()
        self._draw_totals(table_bottom)
        return self.canvas


def _field[T](
    run: TextRun | None,
    canvas: Canvas,
    value: str,
    normalized: T,
) -> ExtractedField[T]:
    """Build a ground-truth field from a drawn run.

    Generic over the normalized type so ``total_amount`` stays an
    ``ExtractedField[Decimal]`` and ``issue_date`` an ``ExtractedField[date]``
    rather than collapsing the whole schema to ``object``.
    """
    bbox = canvas.bbox_of(run) if run is not None else None
    field: ExtractedField[T] = ExtractedField(
        value=value,
        normalized_value=normalized,
        confidence=1.0,
        page_number=1,
        bbox=bbox,
        extraction_method=ExtractionMethod.ORACLE,
    )
    return field


def _build_ground_truth(
    renderer: _Renderer, content: GeneratedContent, language: Language
) -> InvoiceDocument:
    canvas = renderer.canvas
    runs = renderer.runs

    def make[T](name: str, value: str, normalized: T) -> ExtractedField[T]:
        return _field(runs.get(name), canvas, value, normalized)

    line_items: list[LineItem] = []
    for index, (item, cells) in enumerate(zip(content.line_items, renderer.row_runs, strict=True)):
        arabic_prose = renderer.arabic_prose
        line_items.append(
            LineItem(
                row_index=index,
                description=_field(
                    cells["description"],
                    canvas,
                    item.description.for_language(arabic_prose),
                    item.description.for_language(arabic_prose),
                ),
                quantity=_field(cells["quantity"], canvas, f"{item.quantity:,.0f}", item.quantity),
                unit_price=_field(
                    cells["unit_price"], canvas, f"{item.unit_price:,.2f}", item.unit_price
                ),
                tax=_field(cells["tax"], canvas, f"{item.tax:,.2f}", item.tax),
                total=_field(cells["total"], canvas, f"{item.total:,.2f}", item.total),
            )
        )

    arabic = renderer.arabic_prose
    return InvoiceDocument(
        document_type=make("document_type", "TAX INVOICE", DocumentType.TAX_INVOICE),
        language=language,
        vendor_name=make(
            "vendor_name",
            content.vendor.for_language(arabic),
            content.vendor.for_language(arabic),
        ),
        vendor_address=make(
            "vendor_address",
            content.vendor_address.for_language(arabic),
            content.vendor_address.for_language(arabic),
        ),
        vendor_tax_registration_number=make(
            "vendor_tax_registration_number", content.vendor_trn, content.vendor_trn
        ),
        customer_name=make(
            "customer_name",
            content.customer.for_language(arabic),
            content.customer.for_language(arabic),
        ),
        invoice_number=make("invoice_number", content.invoice_number, content.invoice_number),
        purchase_order_number=make(
            "purchase_order_number",
            content.purchase_order_number,
            content.purchase_order_number,
        ),
        issue_date=make("issue_date", content.issue_date.strftime("%d/%m/%Y"), content.issue_date),
        due_date=make("due_date", content.due_date.strftime("%d/%m/%Y"), content.due_date),
        currency=_field(None, canvas, content.currency.value, content.currency),
        subtotal=make("subtotal", f"{content.subtotal:,.2f}", content.subtotal),
        vat_amount=make("vat_amount", f"{content.vat_amount:,.2f}", content.vat_amount),
        total_amount=make("total_amount", f"{content.total_amount:,.2f}", content.total_amount),
        payment_terms=make(
            "payment_terms",
            content.payment_terms.for_language(arabic),
            content.payment_terms.for_language(arabic),
        ),
        line_items=line_items,
        page_count=1,
        ocr_provider="oracle",
        pipeline_version="synthetic",
    )


def generate_document(
    seed: int,
    *,
    language: Language,
    currency: Currency | None = None,
    held_out_fonts: bool = False,
    doc_id: str | None = None,
) -> GeneratedDocument:
    """Generate one invoice deterministically.

    ``held_out_fonts`` selects the evaluation typeface, which never appears in
    the development corpus. This is the main defence against measuring how well
    the system reads its own renderer (docs/data-strategy.md).
    """
    specs: tuple[FontSpec, ...] = EVAL_FONTS if held_out_fonts else DEV_FONTS
    require_fonts(specs)

    rng = random.Random(seed)
    font_spec = rng.choice(list(specs))
    content = generate_content(seed, currency=currency)

    renderer = _Renderer(content, language, fonts_dir() / font_spec.filename)
    canvas = renderer.render()
    ground_truth = _build_ground_truth(renderer, content, language)

    spec = GenerationSpec(
        doc_id=doc_id or f"syn-{seed:06d}",
        seed=seed,
        language=language,
        template="two_column_header_v1",
        font_filename=font_spec.filename,
        currency=content.currency,
    )
    return GeneratedDocument(
        spec=spec,
        image=canvas.to_rgb(),
        ground_truth=ground_truth,
        tokens=canvas.tokens(page_number=1),
    )


def write_document(document: GeneratedDocument, out_dir: Path) -> tuple[Path, Path]:
    """Write ``<doc_id>.png`` and ``<doc_id>.json``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    image_path = out_dir / f"{document.spec.doc_id}.png"
    json_path = out_dir / f"{document.spec.doc_id}.json"

    # optimize=False keeps PNG encoding deterministic across zlib versions.
    document.image.save(image_path, format="PNG", optimize=False, compress_level=6)
    json_path.write_text(
        json.dumps(document.ground_truth_payload(), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return image_path, json_path


_LANGUAGE_CYCLE = (Language.EN, Language.AR, Language.MIXED)


def generate_corpus(
    *, seed: int, count: int, out_dir: Path, held_out_fonts: bool = False
) -> list[Path]:
    """Generate ``count`` documents, cycling through the three language modes.

    Cycling rather than sampling guarantees a balanced split, so per-language
    metrics are computed over comparable sample sizes.
    """
    written: list[Path] = []
    for index in range(count):
        language = _LANGUAGE_CYCLE[index % len(_LANGUAGE_CYCLE)]
        document = generate_document(seed + index, language=language, held_out_fonts=held_out_fonts)
        image_path, _ = write_document(document, out_dir)
        written.append(image_path)
    return written


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Generate synthetic bilingual invoices")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--count", type=int, default=6)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--held-out-fonts",
        action="store_true",
        help="use the evaluation typeface, held out from the development corpus",
    )
    args = parser.parse_args(argv)

    out_dir = args.out or (get_settings().fonts_dir.parent / "synthetic" / "dev")
    written = generate_corpus(
        seed=args.seed, count=args.count, out_dir=out_dir, held_out_fonts=args.held_out_fonts
    )
    print(f"Generated {len(written)} documents in {out_dir}")
    for path in written:
        print(f"  {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
