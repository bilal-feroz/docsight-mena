"""Bilingual label dictionary for field extraction.

Deliberately a **superset** of the labels the synthetic generator draws. If the
two shared one table, the extractor would only ever be tested against the exact
strings it was written to match, and label matching would look perfect while
being untested. The extra spellings below are the ones real Gulf invoices use.

All entries are stored pre-normalized through :func:`normalize_for_matching`, so
diacritics, alef/yeh variants, punctuation and case are already folded — the
confusions OCR produces constantly.
"""

from __future__ import annotations

from typing import Final

from docsight.text import normalize_for_matching

# field -> label spellings. English and Arabic together; a bilingual invoice may
# carry either or both, and matching does not care which language hit.
_RAW_LABELS: Final[dict[str, tuple[str, ...]]] = {
    # NOTE: no bare "Invoice" spelling. Normalization strips punctuation, so
    # "Invoice #" would collapse to "invoice" and match the document TITLE at
    # full score, making every title look like an invoice-number label.
    "invoice_number": (
        "Invoice No.",
        "Invoice Number",
        "Invoice No",
        "Inv No",
        "Tax Invoice No",
        "Bill No",
        "Document No",
        "رقم الفاتورة",
        "فاتورة رقم",
        "رقم المستند",
        "رقم فاتورة الضريبة",
    ),
    "purchase_order_number": (
        "PO Number",
        "P.O. Number",
        "PO No",
        "Purchase Order",
        "Purchase Order No",
        "Order No",
        "LPO No",
        "LPO Number",
        "رقم أمر الشراء",
        "أمر الشراء",
        "رقم الطلب",
        "طلب شراء",
    ),
    "issue_date": (
        "Issue Date",
        "Invoice Date",
        "Date",
        "Date of Issue",
        "Dated",
        "تاريخ الإصدار",
        "تاريخ الفاتورة",
        "التاريخ",
        "تحريرا في",
    ),
    "due_date": (
        "Due Date",
        "Payment Due",
        "Due On",
        "Payment Due Date",
        "تاريخ الاستحقاق",
        "تاريخ السداد",
        "مستحق في",
    ),
    "vendor_tax_registration_number": (
        "TRN",
        "Tax Registration Number",
        "TRN No",
        "VAT Number",
        "VAT Reg No",
        "Tax Reg. No",
        "VAT Registration Number",
        "الرقم الضريبي",
        "رقم التسجيل الضريبي",
        "الرقم الضريبي للمورد",
        "رقم ضريبة القيمة المضافة",
    ),
    "customer_name": (
        "Bill To",
        "Billed To",
        "Customer",
        "Customer Name",
        "Sold To",
        "Invoice To",
        "Client",
        "فاتورة إلى",
        "العميل",
        "اسم العميل",
        "المشتري",
        "إلى السادة",
    ),
    "subtotal": (
        "Subtotal",
        "Sub Total",
        "Net Amount",
        "Amount Before Tax",
        "Total Excl. VAT",
        "المجموع الفرعي",
        "المجموع قبل الضريبة",
        "الإجمالي الفرعي",
        "الصافي",
    ),
    "vat_amount": (
        "VAT",
        "VAT Amount",
        "Tax",
        "Tax Amount",
        "Value Added Tax",
        "VAT 5%",
        "VAT 15%",
        "ضريبة القيمة المضافة",
        "الضريبة",
        "مبلغ الضريبة",
        "ض.ق.م",
    ),
    "total_amount": (
        "Total",
        "Total Amount",
        "Grand Total",
        "Total Incl. VAT",
        "Amount Due",
        "Total Due",
        "Balance Due",
        "المجموع الكلي",
        "الإجمالي",
        "المبلغ الإجمالي",
        "المجموع النهائي",
        "الإجمالي شامل الضريبة",
        "المبلغ المستحق",
    ),
    "payment_terms": (
        "Payment Terms",
        "Terms",
        "Terms of Payment",
        "Payment Condition",
        "شروط الدفع",
        "شروط السداد",
        "طريقة الدفع",
    ),
}

# Normalized spelling -> field name, and the reverse for lookup.
FIELD_LABELS: Final[dict[str, tuple[str, ...]]] = {
    field: tuple(normalize_for_matching(spelling) for spelling in spellings)
    for field, spellings in _RAW_LABELS.items()
}

# Longest label in tokens, bounding the sliding window used when matching.
MAX_LABEL_TOKENS: Final[int] = max(
    len(spelling.split()) for spellings in FIELD_LABELS.values() for spelling in spellings
)

DOCUMENT_TYPE_LABELS: Final[dict[str, tuple[str, ...]]] = {
    "tax_invoice": tuple(
        normalize_for_matching(s) for s in ("Tax Invoice", "Invoice", "فاتورة ضريبية", "فاتورة")
    ),
    "proforma_invoice": tuple(
        normalize_for_matching(s)
        for s in ("Proforma Invoice", "Pro-forma Invoice", "فاتورة مبدئية", "فاتورة أولية")
    ),
    "purchase_order": tuple(
        normalize_for_matching(s) for s in ("Purchase Order", "أمر شراء", "طلب شراء")
    ),
    "credit_note": tuple(
        normalize_for_matching(s) for s in ("Credit Note", "إشعار دائن", "اشعار دائن")
    ),
}

# Column headers for the line-item table.
COLUMN_LABELS: Final[dict[str, tuple[str, ...]]] = {
    "description": tuple(
        normalize_for_matching(s)
        for s in ("Description", "Item", "Details", "Particulars", "الوصف", "البيان", "الصنف")
    ),
    "quantity": tuple(
        normalize_for_matching(s) for s in ("Qty", "Quantity", "Units", "الكمية", "العدد")
    ),
    "unit_price": tuple(
        normalize_for_matching(s)
        for s in ("Unit Price", "Rate", "Price", "سعر الوحدة", "السعر", "سعر")
    ),
    "tax": tuple(normalize_for_matching(s) for s in ("Tax", "VAT", "الضريبة", "ضريبة")),
    "total": tuple(
        normalize_for_matching(s)
        for s in ("Amount", "Total", "Line Total", "المبلغ", "الإجمالي", "المجموع")
    ),
}
