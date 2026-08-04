# Optional: GPU acceleration

**The default setup is CPU-only and fully supported.** Nothing in the
application requires CUDA, no CUDA-only dependency is declared in
`pyproject.toml`, and CI runs CPU-only PyTorch. This page is opt-in.

## Why it is separate

`pyproject.toml` pins `torch==2.13.0` from PyPI, which is the CPU build on
Linux and the default build elsewhere. Declaring a CUDA wheel there would force
a ~2.5 GB download on every contributor and every CI run for a speedup most of
them cannot use.

## Install

Sync the project first, then replace torch from the PyTorch CUDA index:

```bash
uv sync --extra ocr
```

```bash
uv pip install --index-url https://download.pytorch.org/whl/cu126 torch==2.13.0 torchvision==0.28.0
```

`cu126` is chosen over `cu130` because CUDA 12.6 is the more widely exercised
build and covers Ampere (`sm_86`) and every consumer GPU likely to run this.
Both variants publish `cp312` Windows wheels for torch 2.13.0.

## Important: use `--no-sync` afterwards

`uv run` re-syncs the environment by default, which will **replace the CUDA
build with the PyPI one**. After installing CUDA torch, run commands with:

```bash
uv run --no-sync pytest -m "not slow"
```

Re-run the `uv pip install` line above if a plain `uv sync` ever reverts it.

## Verify

```bash
uv run --no-sync python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

Measured on the development host:

```
torch: 2.13.0+cu126
cuda available: True
device: NVIDIA GeForce RTX 3050 Laptop GPU
capability: (8, 6)
VRAM GB: 4.0
```

The GPU smoke tests are marked `gpu` and skip automatically when
`torch.cuda.is_available()` is `False`:

```bash
uv run --no-sync pytest -m gpu
```

## Runtime behaviour

`DOCSIGHT_OCR_DEVICE` accepts:

| Value | Behaviour |
|---|---|
| `auto` (default) | use CUDA when available, otherwise CPU — no error either way |
| `cpu` | force CPU |
| `cuda` | require CUDA; raise a clear error if unavailable rather than silently degrading |

`auto` is the default precisely so the same configuration works on a GPU laptop
and in a CPU-only container.

## What GPU does and does not change

It does **not** change the architecture. Even a several-fold OCR speedup leaves
seconds per page, which is still far too slow for a synchronous HTTP request, so
the asynchronous job API stands regardless (ADR-0004).

## The 4 GB constraint

The development GPU has **4 GB of VRAM**. That is enough for OCR inference and
enough to fine-tune a ~0.1 B-parameter encoder at small batch size with mixed
precision — which is the main reason LiLT was selected over Donut-class models
for the future learned path (ADR-0005). It is not enough for anything larger.
