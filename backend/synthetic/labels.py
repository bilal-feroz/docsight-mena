"""Bilingual field labels used by the generator.

Kept separate from the extractor's label dictionary on purpose. If the generator
and the extractor shared one table, the extractor would be tested against
exactly the strings it was written to match, and label matching would look
perfect while being untested. The extractor's dictionary is deliberately a
superset containing spellings that never appear here.
"""

from __future__ import annotations

from typing import Final

# field name -> (english label, arabic label)
FIELD_LABELS: Final[dict[str, tuple[str, str]]] = {
    "invoice_number": ("Invoice No.", "رقم الفاتورة"),
    "purchase_order_number": ("PO Number", "رقم أمر الشراء"),
    "issue_date": ("Issue Date", "تاريخ الإصدار"),
    "due_date": ("Due Date", "تاريخ الاستحقاق"),
    "vendor_tax_registration_number": ("TRN", "الرقم الضريبي"),
    "customer_name": ("Bill To", "فاتورة إلى"),
    "subtotal": ("Subtotal", "المجموع الفرعي"),
    "vat_amount": ("VAT", "ضريبة القيمة المضافة"),
    "total_amount": ("Total", "المجموع الكلي"),
    "payment_terms": ("Payment Terms", "شروط الدفع"),
}

DOCUMENT_TITLES: Final[dict[str, tuple[str, str]]] = {
    "tax_invoice": ("TAX INVOICE", "فاتورة ضريبية"),
    "proforma_invoice": ("PROFORMA INVOICE", "فاتورة مبدئية"),
    "purchase_order": ("PURCHASE ORDER", "أمر شراء"),
}

# Line-item table column headers.
TABLE_HEADERS: Final[dict[str, tuple[str, str]]] = {
    "description": ("Description", "الوصف"),
    "quantity": ("Qty", "الكمية"),
    "unit_price": ("Unit Price", "سعر الوحدة"),
    "tax": ("Tax", "الضريبة"),
    "total": ("Amount", "المبلغ"),
}


def label_for(field: str, *, arabic: bool, bilingual: bool = False) -> str:
    """Return a field's label in the requested language.

    ``bilingual`` renders both, which is what real Gulf invoices commonly do and
    is the hardest case for a label matcher — the label region contains two
    scripts and the value may sit beside either.
    """
    english, arabic_text = FIELD_LABELS[field]
    if bilingual:
        return f"{english} / {arabic_text}"
    return arabic_text if arabic else english
