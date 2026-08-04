"""Deterministic fake invoice content.

Everything here is fabricated. No real vendor, address, tax registration number
or bank detail appears anywhere in this module — see the data-safety rules in
docs/data-strategy.md.

All randomness flows from a single seeded ``random.Random`` so a seed reproduces
a corpus exactly. ``faker`` is deliberately not used: its output changes between
releases, which would silently break byte-identical regeneration.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from docsight.schemas.enums import Currency

# VAT rates by jurisdiction. USD invoices model zero-rated exports.
VAT_RATES: dict[Currency, Decimal] = {
    Currency.AED: Decimal("5"),
    Currency.SAR: Decimal("15"),
    Currency.USD: Decimal("0"),
}

CURRENCY_WORDS: dict[Currency, tuple[str, str]] = {
    Currency.AED: ("AED", "درهم"),
    Currency.SAR: ("SAR", "ريال"),
    Currency.USD: ("USD", "دولار"),
}

# (english, arabic) — invented company names.
_VENDORS: tuple[tuple[str, str], ...] = (
    ("Al Noor Trading LLC", "النور للتجارة ذ.م.م"),
    ("Gulf Horizon Supplies", "أفق الخليج للتوريدات"),
    ("Desert Rose Contracting", "وردة الصحراء للمقاولات"),
    ("Bright Sands Technical Services", "الرمال المضيئة للخدمات الفنية"),
    ("Falcon Bay Logistics", "خليج الصقر للخدمات اللوجستية"),
    ("Cedar Line Industrial", "خط الأرز الصناعية"),
    ("Marina Crest Equipment", "قمة المارينا للمعدات"),
    ("Sahara Peak Solutions", "قمة الصحراء للحلول"),
)

_CUSTOMERS: tuple[tuple[str, str], ...] = (
    ("Blue Harbour Group", "مجموعة الميناء الأزرق"),
    ("Emerald Field Company", "شركة الحقل الزمردي"),
    ("Northwind Enterprises", "مؤسسة رياح الشمال"),
    ("Silver Dune Holdings", "القابضة الكثبان الفضية"),
    ("Palm Court Industries", "صناعات ساحة النخيل"),
    ("Amber Gate Trading", "بوابة العنبر للتجارة"),
)

_STREETS: tuple[tuple[str, str], ...] = (
    ("Sheikh Zayed Road", "شارع الشيخ زايد"),
    ("Corniche Street", "شارع الكورنيش"),
    ("Al Wasl Road", "شارع الوصل"),
    ("King Fahd Road", "طريق الملك فهد"),
    ("Olaya Street", "شارع العليا"),
)

_CITIES: tuple[tuple[str, str], ...] = (
    ("Dubai", "دبي"),
    ("Abu Dhabi", "أبوظبي"),
    ("Sharjah", "الشارقة"),
    ("Riyadh", "الرياض"),
    ("Jeddah", "جدة"),
)

_ITEMS: tuple[tuple[str, str], ...] = (
    ("Consulting services", "خدمات استشارية"),
    ("Steel fittings", "تجهيزات فولاذية"),
    ("Office furniture", "أثاث مكتبي"),
    ("Network installation", "تركيب الشبكات"),
    ("Annual maintenance", "الصيانة السنوية"),
    ("Safety equipment", "معدات السلامة"),
    ("Printing and stationery", "الطباعة والقرطاسية"),
    ("Transport charges", "رسوم النقل"),
    ("Software licence", "ترخيص برمجيات"),
    ("Site survey", "مسح الموقع"),
)

_PAYMENT_TERMS: tuple[tuple[str, str], ...] = (
    ("Net 30 days", "صافي 30 يوم"),
    ("Net 45 days", "صافي 45 يوم"),
    ("Due on receipt", "مستحق عند الاستلام"),
    ("Net 60 days", "صافي 60 يوم"),
)

_CENTS = Decimal("0.01")


def _money(value: Decimal) -> Decimal:
    """Round to two places, half-up — the convention on printed invoices."""
    return value.quantize(_CENTS, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class BilingualText:
    """A value with both language renderings."""

    en: str
    ar: str

    def for_language(self, arabic: bool) -> str:
        return self.ar if arabic else self.en


@dataclass(frozen=True)
class GeneratedLineItem:
    description: BilingualText
    quantity: Decimal
    unit_price: Decimal
    tax: Decimal
    total: Decimal


@dataclass(frozen=True)
class GeneratedContent:
    """Fabricated invoice content with exact, reconciling arithmetic."""

    vendor: BilingualText
    vendor_address: BilingualText
    vendor_trn: str
    customer: BilingualText
    invoice_number: str
    purchase_order_number: str
    issue_date: date
    due_date: date
    currency: Currency
    vat_rate: Decimal
    payment_terms: BilingualText
    line_items: tuple[GeneratedLineItem, ...]
    subtotal: Decimal
    vat_amount: Decimal
    total_amount: Decimal
    notes: list[str] = field(default_factory=list)


def _trn(rng: random.Random, currency: Currency) -> str:
    """A 15-digit tax registration number.

    Both the UAE TRN and the Saudi VAT number are 15 digits; the Saudi form
    conventionally starts and ends with 3. Fabricated values only.
    """
    if currency == Currency.SAR:
        middle = "".join(str(rng.randint(0, 9)) for _ in range(13))
        return f"3{middle}3"
    return "".join(str(rng.randint(0, 9)) for _ in range(15))


def generate_content(seed: int, *, currency: Currency | None = None) -> GeneratedContent:
    """Build one invoice's content deterministically from ``seed``.

    Amounts are constructed so that ``sum(line totals) == subtotal`` and
    ``subtotal + vat == total`` hold exactly. Without that, the arithmetic
    validation signal in the pipeline would be untestable — every document would
    look inconsistent and the check would carry no information.
    """
    rng = random.Random(seed)

    chosen_currency = currency if currency is not None else rng.choice(list(Currency))
    vat_rate = VAT_RATES[chosen_currency]

    vendor_en, vendor_ar = rng.choice(_VENDORS)
    customer_en, customer_ar = rng.choice(_CUSTOMERS)
    street_en, street_ar = rng.choice(_STREETS)
    city_en, city_ar = rng.choice(_CITIES)
    terms_en, terms_ar = rng.choice(_PAYMENT_TERMS)

    issue = date(2026, 1, 1) + timedelta(days=rng.randint(0, 364))
    due = issue + timedelta(days=rng.choice([15, 30, 45, 60]))

    items: list[GeneratedLineItem] = []
    for description_en, description_ar in rng.sample(_ITEMS, k=rng.randint(2, 5)):
        quantity = Decimal(rng.randint(1, 25))
        unit_price = _money(Decimal(rng.randint(50, 4000)) + Decimal(rng.choice([0, 50])) / 100)
        line_total = _money(quantity * unit_price)
        line_tax = _money(line_total * vat_rate / 100)
        items.append(
            GeneratedLineItem(
                description=BilingualText(description_en, description_ar),
                quantity=quantity,
                unit_price=unit_price,
                tax=line_tax,
                total=line_total,
            )
        )

    subtotal = _money(sum((item.total for item in items), Decimal(0)))
    # Computed from the subtotal rather than summed from per-line tax, so the
    # printed VAT line always matches subtotal * rate exactly. Summing rounded
    # per-line tax can drift by a cent and would make the check flaky.
    vat_amount = _money(subtotal * vat_rate / 100)
    total_amount = _money(subtotal + vat_amount)

    return GeneratedContent(
        vendor=BilingualText(vendor_en, vendor_ar),
        vendor_address=BilingualText(
            f"{rng.randint(1, 400)} {street_en}, {city_en}",
            f"{street_ar}، {city_ar}",
        ),
        vendor_trn=_trn(rng, chosen_currency),
        customer=BilingualText(customer_en, customer_ar),
        invoice_number=f"INV-2026-{rng.randint(1, 999999):06d}",
        purchase_order_number=f"PO-2026-{rng.randint(1, 9999):04d}",
        issue_date=issue,
        due_date=due,
        currency=chosen_currency,
        vat_rate=vat_rate,
        payment_terms=BilingualText(terms_en, terms_ar),
        line_items=tuple(items),
        subtotal=subtotal,
        vat_amount=vat_amount,
        total_amount=total_amount,
    )
