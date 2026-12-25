# `pe-verify-opt` — Physical-Engineering Verify-then-Optimize Agent Harness

An Apache-2.0 licensed agent harness designed for **Physical-Engineering's Last Exam (PLE)** ([arXiv:2610.30537](https://arxiv.org/abs/2610.30537)) across structural, civil, electrical, and mechanical engineering tasks.

## Architecture

`pe-verify-opt` is built on a streaming, multi-provider OpenAI-compatible WebSocket server ([`serve.py`](serve.py)) speaking the PLE serve protocol ([`taskbridge.py`](taskbridge.py)), with five modular, ablation-togglable engineering subsystems:

1. **Zero-Token Preflight Reconnaissance & Multi-Format Corpus Indexer ([`preflight.py`](preflight.py))**
   - Runs before Turn 1 inside the task container (`0` LLM tokens) to filter out web-app framework internals (`node_modules`, `.venv`, MCP source trees), auto-load `task.md`/`Task.md`, report both installed and missing Python/CLI tools, group MCP tools by application domain, emit verified API idioms for installed engineering libraries (`ezdxf`, `ifcopenshell`, `pymupdf`, `openpyxl`), and auto-index PDFs, Excel/CSV headers, DXF layers, IFC schemas/length units, and PNG dimensions.
2. **Native Multimodal CAD/Drawing Inspector ([`vision.py`](vision.py))**
   - Provides `view_image` for `.png`, `.jpg`, `.webp`, `.pdf` (via PyMuPDF / `pdftoppm`), and `.dxf` (via `ezdxf` + Matplotlib), with normalized `crop=[x0, y0, x1, y1]` zoom windows, safe handling for `>10 MB` blueprints, PNG-to-JPEG payload capping, and automatic image-history pruning.
3. **Five-Phase PE Verify-then-Optimize Workflow ([`prompts.py`](prompts.py))**
   - Enforces: (1) Single-pass corpus & superseding-authority audit, (2) High-precision constraint & deliverable ledger (avoiding speculative register padding), (3) Single-Source-of-Truth (SSOT) Python computation with single-turn write-and-run batching and early deliverable checkpointing, (4) Independent hard-gate verification ($G = 1$), and (5) Deterministic objective optimization ($O' \to 1$ while preserving $G = 1$).
4. **Deterministic Zero-Deliverable Premature-Stop Guard ([`serve.py`](serve.py))**
   - Fingerprints workspace deliverable trees before and after the Worker loop to catch premature stops with zero modified files and zero MCP actions, and surfaces the exact worker-modified file diff to the reviewer.
5. **Clean-Room Senior PE Critic & Surgical Fix Loop ([`serve.py`](serve.py), [`prompts.py`](prompts.py))**
   - Runs a fresh, read-only Senior PE verifier agent (unbiased by the worker's intermediate reasoning) to independently audit deliverables, recompute governing checks, inspect rendered drawings, and trigger targeted fixes when concrete defects are found.

## Configuration & Ablation Flags

All subsystems can be toggled cleanly via environment variables in [`submission.yaml`](submission.yaml):

| Variable | Default | Purpose |
|---|---|---|
| `ENABLE_PREFLIGHT` | `1` | Zero-token workspace, corpus index, library idioms, and MCP domain manifest |
| `ENABLE_VISION` | `1` | Native `view_image` tool for PNG/PDF/DXF inspection and zoom crops |
| `ENABLE_PE_WORKFLOW` | `1` | Five-phase PE discipline (`0` falls back to generic baseline prompt) |
| `ENABLE_CRITIC` | `1` | Independent Clean-Room Senior PE Critic + targeted fix loop |
| `MAX_CRITIC_ROUNDS` | `1` | Maximum Critic → Worker fix iterations |
| `CRITIC_MAX_TURNS` | `6` | Turn cap per Clean-Room Critic pass |
| `MAX_TURNS` | `40` | Turn cap for the Worker stage |
| `REASONING_EFFORT` | auto (`xhigh`/`max`/`high`) | Reasoning effort override for supported models |

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
