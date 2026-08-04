# Environment & Feasibility Report

Measured on the development machine on 2026-08-04. Every number below was
executed, not estimated. Raw probe scripts lived in a scratch venv and are not
committed.

## Host

| Component | Value |
|---|---|
| OS | Windows 11 Home 10.0.26200 |
| CPU | AMD Ryzen 7 7435HS — 8 cores / 16 threads |
| RAM | 15.8 GB |
| GPU | NVIDIA GeForce RTX 3050 Laptop, **4 GB VRAM**, driver 595.79 |
| Free disk (C:) | **47.7 GB** |
| Repo location | `C:\Users\bilal\OneDrive\Desktop\docsight-mena` (**inside OneDrive**) |

## Toolchain

| Tool | Status |
|---|---|
| Python | 3.11.9 on PATH; 3.13 default via `py`; **uv-managed CPython 3.12.13 present** |
| uv | present (`C:\Users\bilal\.local\bin\uv.exe`) — poetry/conda/pipx absent |
| Node | v22.16.0 |
| npm / pnpm | npm 11.7.0, pnpm present; yarn/bun absent |
| Docker CLI | 28.4.0, Compose v2.39.2-desktop.1 |
| Docker daemon | **NOT RUNNING** — `docker-desktop` WSL distro is `Stopped` |
| git | 2.52.0.windows.1, `core.autocrlf=true` |
| Long paths | enabled (`LongPathsEnabled=1`) |

## Verified constraints

These were confirmed by execution and they shape the design.

### C1 — Pillow on Windows has no RAQM: no Arabic shaping, no bidi

```
--- FREETYPE2 support ok, loaded 2.14.3
*** RAQM (Bidirectional Text) support not installed
```

`features.check("raqm")` is `False`; harfbuzz and fribidi are both `None`. The
official Pillow 12.2.0 Windows wheel is built without RAQM, so
`ImageDraw.text(..., direction="rtl")` cannot shape Arabic. Rendering Arabic
directly through Pillow produces disconnected, left-to-right glyphs.

**Consequence:** the synthetic generator must pre-shape strings with
`arabic-reshaper` + `python-bidi` and render the resulting *visual-order*
string. Verified working:

```
logical='فاتورة ضريبية'  ->  visual='ﻑﺎﺗﻮﺭﺓ ﺿﺮﻳﺒﻴﺔ' (Arabic Presentation Forms-B)
```

This creates a hard invariant: **ground truth is stored in logical order and
standard Unicode; only the pixels are in visual order.** Character offsets are
not 1:1 across shaping — lam-alef collapses two codepoints into one ligature —
so ground truth must never be derived from the shaped string.

### C2 — CPU OCR latency makes a synchronous extract endpoint impossible

EasyOCR `['ar','en']`, CPU, synthetic A4 invoice, 3 runs each:

| Render DPI | Pixels | Median latency | Detections | Key numeric fields found |
|---|---|---|---|---|
| 200 | 1654×2339 | 33.16 s | 125 | 3/4 |
| **150** | **1240×1754** | **27.60 s** | **91** | **4/4** |
| 110 | 910×1287 | 22.24 s | 66 | 3/4 |

150 DPI is both faster *and* more accurate than 200 DPI here — higher DPI split
more boxes and fragmented numbers. **150 DPI is the default.**

~28 s/page rules out request/response extraction. The API must be an
asynchronous job API. See ADR-0004.

First `easyocr.Reader(...)` construction cost **36.3 s** including model
download; models cache to `~/.EasyOCR` (~100 MB). Reader construction must
happen once at process start, never per request.

### C3 — Observed OCR error modes on *clean synthetic* input

From the small bilingual probe (these are real outputs, not illustrations):

| Detection | Confidence | Note |
|---|---|---|
| `Invoice No: INV-2026-000417` | 0.962 | correct |
| `TAX INVOICE` | **0.651** | correct text, low confidence — poorly calibrated |
| `VA7 (5%): AED 592.86` | 0.700 | **"VAT" misread as "VA7"** |
| `٤٥ درهم` | 0.704 | **dropped a digit** — ground truth was `٤٥٠ درهم` |
| `فاتورة` / `ضر` / `يبية` | 0.61–0.99 | Arabic headline **split into 3 fragments** |
| `المجموع الكلي` | 0.756 | correct, returned in **logical order** |

Four design requirements fall directly out of this table:

1. Label matching must be fuzzy (`VAT`→`VA7`), not exact string equality.
2. Confidence is not calibrated — raw OCR confidence cannot be the review
   threshold on its own. Calibration is a measured deliverable, not a claim.
3. Arabic-Indic digits (`٠١٢٣٤٥٦٧٨٩`) must be normalized, and digit-level errors
   must be measured separately from text errors.
4. RTL line assembly must merge fragmented detections; the detector splits
   Arabic headlines unpredictably.

Good news: EasyOCR returns Arabic in **logical order**, so no un-bidi step is
needed on the OCR output path.

### C3b — GPU works; Arabic recognition is far worse than English

Measured after installing `torch==2.13.0+cu126` (see `setup-gpu.md`). Same
synthetic English invoice, EasyOCR `['ar','en']`:

| Device | Page latency | Detections |
|---|---|---|
| CUDA (RTX 3050) | **1,721 ms** | 33 |
| CPU | 10,159 ms | 33 |

**5.9× speedup** with identical detection counts. Warm reader construction was
2.2 s once models were cached. (This page carries 2 line items; the 28 s figure
in C2 is an 18-item page — both real, different documents.)

`torch.cuda.is_available()` is `True`; device `NVIDIA GeForce RTX 3050 Laptop
GPU`, capability `(8, 6)`, 4.0 GB VRAM.

**The speedup is not the important finding.** On the *same clean synthetic
page*, English came back near-perfect while Arabic degraded badly:

| Ground truth | EasyOCR output | Error |
|---|---|---|
| `فاتورة ضريبية` | `فاتواا ضريبية` | ر→ا, ة→ا |
| `المبلغ` | `المباغ` | ل→ا |
| `شارع الوصل` | `شا٥ الوصل` | رع→٥ |
| `رقم الفاتورة` | `;اقم الفاتولا` | ر→;, ورة→ولا |
| `مجموعة الميناء الأزرق` | `مجموعة الميناا ١أ٥٥` | tail destroyed |
| `Invoice No.` | `Invoice No.` | correct |
| `INV-2026-107176` | `\|NV-2026-107176` | I→\| |
| `Bill To` | `Bil\| To` | l→\| |
| `Qty` / `USD` / `VAT` | `0ty` / `U5D` / `٧٥T` | **VAT read as Arabic-Indic digits** |

This is the project's central thesis appearing in its own measurements:
mainstream OCR handles English well and Arabic poorly, and does so
*confidently* — the mangled Arabic tokens scored 0.55–0.93.

Consequences, all implemented:

1. Provider tests assert **ordering**, not recognition, and do so fuzzily.
   Asserting exact provider output would be asserting that OCR is perfect.
2. Arabic and English CER must be reported separately. A blended figure would be
   dominated by the English half and hide this completely.
3. Confirmed: EasyOCR returns Arabic in logical order — verified by comparing
   each expected word's fuzzy similarity against that of its reversed form,
   which survives the character noise above where equality checks cannot.

### C4 — Windows console is cp1252

Printing Arabic to stdout raises `UnicodeEncodeError: 'charmap' codec can't
encode characters`. All entry points must set `PYTHONUTF8=1`, and file I/O must
pass `encoding="utf-8"` explicitly.

### C5 — pypdfium2 renders fast and is permissively licensed

```
pypdfium2 5.12.1 | pdfium 152.0.7947.0
render A4 -> (1655, 2339) in 0.06 s
```

PDF rendering is 0.06 s against ~28 s of OCR — rendering is not a bottleneck and
does not justify a heavier library. See ADR-0002 for why this is not PyMuPDF.

### C6 — Repository lives inside OneDrive

`.venv`, `node_modules`, `~/.EasyOCR` caches and generated synthetic images will
be continuously sync-scanned, which causes file locks mid-build and burns cloud
quota. This is a real reliability hazard, not a style preference.

**Recommendation:** move the repo to `C:\dev\docsight-mena`. If it stays in
OneDrive, mark `.venv/`, `node_modules/`, `data/synthetic/` and `.pytest_cache/`
as "Always keep on this device" / excluded from sync.

`core.autocrlf=true` will rewrite line endings and can change file hashes; a
`.gitattributes` pinning `* text=auto eol=lf` is required for deterministic
synthetic-data checksums.

### C7 — Disk and GPU budget

47.7 GB free is workable but not generous. Deliberate choices:

- **CPU-only torch** by default: `torch==2.13.0+cpu` installs ~1.2 GB versus
  ~3.5 GB for the CUDA build. Installed and verified.
- The RTX 3050's **4 GB VRAM** is the binding constraint for the future learned
  model. It is enough to fine-tune a ~0.1 B-parameter encoder at small batch
  size with mixed precision. It is *not* enough for Donut-class OCR-free models.
  This is the main reason for the model choice in ADR-0005.

### C8 — Docker daemon is down

`docker compose config` (CLI-only, no daemon) can be verified today. Actual
container health verification cannot, until Docker Desktop is started. This is
recorded honestly as *not yet verified* rather than assumed working.

## Dependency resolution actually performed

Resolved and installed into a probe venv on Python 3.12.13:

```
torch==2.13.0+cpu   torchvision==0.28.0+cpu   easyocr==1.7.2
numpy==2.4.4        pillow==12.2.0            opencv-python-headless==5.0.0.93
pypdfium2==5.12.1   python-bidi==0.6.11       arabic-reshaper==3.0.1
scipy==1.18.0       scikit-image==0.26.0      shapely==2.1.2
```

EasyOCR 1.7.2 was published **2024-09-24** and declares an unpinned `torch`
dependency. It nevertheless imported and ran correctly against torch 2.13 and
numpy 2.x, emitting only deprecation warnings from `torch.ao.quantized`. This is
a live maintenance risk and is the reason the OCR layer sits behind a provider
interface (ADR-0003).
