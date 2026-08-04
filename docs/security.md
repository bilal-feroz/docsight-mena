# Security Model — v0.1

## Threat model, stated honestly

v0.1 is a **single-user, locally-run application with no authentication**. It is
not internet-facing and is not multi-tenant. Saying so plainly is more useful
than implying a hardened posture that does not exist.

The attacker we defend against is therefore: *a malicious file*, not a malicious
user. The user chooses what to upload; the file may be hostile.

Out of scope for v0.1, deliberately: authentication, authorization, rate
limiting per identity, tenant isolation, audit of who did what, encryption at
rest, and CSRF (there are no cookies or sessions).

## Attack surface

| Surface | Exposure |
|---|---|
| `POST /documents` | arbitrary bytes from the user |
| PDF parsing | **the largest surface** — pdfium is a C++ library |
| Image decoding | Pillow / OpenCV decoders |
| OCR model loading | `torch.load` on downloaded weights |
| Filesystem writes | uploaded file storage, rendered pages |
| SQLite | parameterized ORM only |

## Controls implemented in v0.1

### Upload validation

Three independent checks, all of which must pass:

1. **Extension allowlist** — `.pdf`, `.png`, `.jpg`, `.jpeg`. Allowlist, never a
   denylist.
2. **Content sniffing** — magic bytes must match the claimed type: `%PDF-` for
   PDF, PNG signature, JPEG SOI. The client-supplied `Content-Type` is treated
   as a hint and never trusted.
3. **Size limit** — `MAX_UPLOAD_BYTES`, default 10 MB. Enforced by **streaming
   the upload and aborting once the limit is exceeded**, not by reading the file
   into memory and then checking `len()`. The naive version is a trivial memory
   exhaustion vector.

Additionally, a **page-count limit** (`MAX_PDF_PAGES`, default 20) rejects PDFs
that are small on disk but expand to thousands of pages — at ~28 s/page that is
a denial-of-service by arithmetic.

### PDF handling — narrow by construction

The brief is right that PDFs are hostile inputs. The mitigation is to keep the
parser doing as little as possible:

- **pdfium via pypdfium2, render-only.** We rasterize pages to bitmaps. We do
  not extract embedded files, do not execute or evaluate JavaScript, do not
  follow embedded links, do not process forms/AcroForm actions, and do not
  resolve external references.
- No PDF *text layer* extraction in v0.1. Everything goes through OCR. This is
  slower, but it removes an entire class of parser interaction and keeps one
  code path for both scanned and digital PDFs.
- pdfium is the engine in Chrome and is continuously fuzzed by Google's
  OSS-Fuzz, which is a meaningfully better security position than a
  less-exercised parser.

**Residual risk, documented not hidden:** pdfium is a large C++ codebase parsing
untrusted input in the same process as the worker. A memory-safety bug in pdfium
is code execution in the worker process. v0.1 does not sandbox it. Mitigations
that would address this and are *not* implemented: parsing in a separate
low-privilege process, seccomp/AppContainer confinement, or a rendering
microservice. This is recorded as accepted risk for a local single-user tool and
would be a blocking item before any multi-user deployment.

### Decompression and resource limits

- `Image.MAX_IMAGE_PIXELS` left at Pillow's default decompression-bomb guard;
  exceeding it raises rather than allocating.
- Render DPI is fixed by config (150), so page dimensions cannot be driven by
  attacker-controlled scaling.
- Per-document processing timeout, default 120 s, enforced in the worker. A
  document that exceeds it is marked `failed` with a timeout error rather than
  occupying the worker forever.

### Filesystem safety

- The client filename is **never** used for storage. Storage names are
  `<ULID><validated_extension>`, generated server-side.
- The original filename is stored in the database for display only, and is
  HTML-escaped at render time.
- All paths are resolved and asserted to be within the configured storage root
  before any read or write; a resolved path outside the root raises. This
  defends against traversal even if a name were ever derived from input.
- Storage root is a configured directory, never a user-supplied path.
- Temporary files are created via `tempfile` with explicit cleanup in `finally`
  blocks, and orphaned files older than a configurable TTL are swept on worker
  start.

### Model loading

`torch.load` is a known arbitrary-code-execution vector on untrusted
checkpoints. EasyOCR downloads weights over HTTPS from its own distribution on
first run. Controls:

- Model download happens at **explicit setup/warmup time**, not lazily during a
  request.
- The model cache directory is pinned by config and the expected files are
  checksummed after first download, so a later swap is detected.
- No user-supplied path is ever passed to a model loader.

Residual risk: initial trust is in EasyOCR's distribution over TLS. Documented,
accepted for v0.1.

### API behaviour

- All request bodies and query parameters validated by Pydantic models. No
  hand-parsed input.
- Uniform error envelope. Errors return a safe message, an error code and a
  request id. **Stack traces, file paths and file content never reach the
  client.**
- Every request gets a ULID request id via middleware, echoed in the response
  header and included in every log line for that request.
- CORS restricted to the configured frontend origin; not `*`.
- SQLAlchemy ORM with bound parameters throughout; no string-built SQL.
- `/health` returns liveness only. `/ready` reports OCR provider warm and DB
  reachable, and deliberately exposes no version or dependency detail.

### Logging

- `structlog` JSON output.
- **Document content, OCR text and extracted field values are never logged.**
  Logs carry document ids, stage names, durations, and error codes only.
- Log level configurable; debug logging that would include content does not
  exist rather than being gated behind a flag someone can flip.

### Secrets

- No secrets required for the core pipeline — that is a design property, since
  no hosted API is used.
- `.env.example` documents every variable with safe defaults; `.env` is
  gitignored.
- CI contains no credentials. No cloud resources are created.

## Container posture

- Non-root user in both images.
- `python:3.12-slim` base, pinned by digest.
- Only runtime dependencies in the final stage; multi-stage build.
- No model weights baked into images — they are fetched to a mounted volume, so
  images stay small and no licence-encumbered binary is redistributed.
- Read-only root filesystem where feasible, with an explicit writable volume for
  storage and model cache.

**Not yet verified:** container build and health checks cannot be confirmed on
this host because the Docker daemon is not running (`environment-report.md` C8).
`docker compose config` can be validated; anything beyond that will be reported
as unverified until Docker Desktop is started.

## Known gaps

Listed so they are not mistaken for oversights:

1. pdfium runs unsandboxed in the worker process.
2. No authentication or authorization of any kind.
3. No rate limiting; a local user can queue unlimited documents.
4. Uploaded files are stored unencrypted on local disk.
5. No antivirus/content scanning of uploads.
6. Corrections have no author attribution — there are no users to attribute to.

Items 1, 2 and 3 are the blocking set for any deployment beyond localhost.
