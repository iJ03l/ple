"""Multimodal visual inspection tools (PNG/JPG/PDF/DXF rendering + zoom cropping)."""

from __future__ import annotations

import base64
import io
import json
import posixpath
import shlex
from typing import Any

from PIL import Image
import taskbridge

IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"})


def _process_image_bytes(
    raw: bytes,
    crop: list[float] | None = None,
    max_dim: int = 1400,
) -> tuple[str, dict[str, Any]]:
  """Crops (normalized [x0, y0, x1, y1]) and resizes image bytes to PNG data URI."""
  img = Image.open(io.BytesIO(raw))
  orig_w, orig_h = img.size
  if img.mode not in ("RGB", "L"):
    img = img.convert("RGB")
  crop_info = None
  if crop and len(crop) == 4:
    x0, y0, x1, y1 = [float(v) for v in crop]
    x0, x1 = max(0.0, min(1.0, x0)), max(0.0, min(1.0, x1))
    y0, y1 = max(0.0, min(1.0, y0)), max(0.0, min(1.0, y1))
    if x1 > x0 + 0.01 and y1 > y0 + 0.01:
      box = (int(x0 * orig_w), int(y0 * orig_h), int(x1 * orig_w), int(y1 * orig_h))
      img = img.crop(box)
      crop_info = [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)]
  w, h = img.size
  cap = max(256, min(int(max_dim), 1800))
  if max(w, h) > cap:
    scale = cap / max(w, h)
    img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
  out_buf = io.BytesIO()
  # Use PNG for line drawings / technical schematics so thin text stays sharp,
  # falling back to high-quality JPEG if PNG exceeds 900 KB (keeps multi-sheet payloads lean).
  img.save(out_buf, format="PNG", optimize=True)
  mime = "image/png"
  if out_buf.tell() > 900_000:
    out_buf = io.BytesIO()
    if img.mode != "RGB":
      img = img.convert("RGB")
    img.save(out_buf, format="JPEG", quality=88)
    mime = "image/jpeg"
  b64 = base64.b64encode(out_buf.getvalue()).decode("ascii")
  meta = {
      "orig_size": [orig_w, orig_h],
      "sent_size": list(img.size),
      "crop": crop_info,
      "bytes": out_buf.tell(),
      "mime": mime,
  }
  return f"data:{mime};base64,{b64}", meta


async def _read_image_safe(session: taskbridge.Session, resolved: str) -> bytes:
  """Reads an image file, downscaling inside the task container if >10 MB."""
  try:
    return await session.read_file(resolved)
  except taskbridge.TaskError as exc:
    if "10 MB" not in str(exc):
      raise
  shrink_cmd = (
      f"mkdir -p /tmp/_pe_vis && python3 - <<'PY'\n"
      f"from PIL import Image\n"
      f"im = Image.open({resolved!r})\n"
      f"if im.mode not in ('RGB', 'L'): im = im.convert('RGB')\n"
      f"im.thumbnail((2400, 2400))\n"
      f"im.save('/tmp/_pe_vis/shrunk.jpg', format='JPEG', quality=88)\n"
      f"PY"
  )
  res = await session.exec(shrink_cmd, timeout_sec=60)
  if res.get("exit_code") != 0:
    raise taskbridge.TaskError(f"failed to shrink >10MB image: {res.get('output', '')[:300]}")
  return await session.read_file("/tmp/_pe_vis/shrunk.jpg")


async def inspect_visual(
    session: taskbridge.Session,
    path: str,
    page: int = 1,
    dpi: int = 150,
    crop: list[float] | None = None,
    max_dim: int = 1600,
) -> tuple[str, dict[str, Any] | None]:
  """Reads an image or renders a PDF/DXF page in the task container.

  Returns:
    `(tool_text, pending_image_dict_or_None)` where `pending_image_dict` has
    `{"label": ..., "url": "data:image/...;base64,..."}`.
  """
  resolved = path if path.startswith("/") else posixpath.join(session.workdir, path)
  ext = posixpath.splitext(resolved)[1].lower()
  dpi = max(72, min(int(dpi or 150), 300))
  page = max(1, int(page or 1))

  if ext in IMAGE_EXTS:
    raw = await _read_image_safe(session, resolved)
    if not raw:
      return f"error: {resolved} is empty", None
    url, meta = _process_image_bytes(raw, crop=crop, max_dim=max_dim)
    label = f"{resolved} (orig={meta['orig_size']}, sent={meta['sent_size']}, crop={meta['crop']})"
    return f"Loaded image {label} ({meta['bytes']} bytes). Inspect the attached image below.", {
        "label": label,
        "url": url,
    }

  if ext == ".pdf":
    out_prefix = f"/tmp/_pe_vis/pdf_p{page}"
    q_path = shlex.quote(resolved)
    render_cmd = (
        f"mkdir -p /tmp/_pe_vis && rm -f {out_prefix}*.png && "
        f"python3 - <<'PY'\n"
        f"import glob, os, shutil, subprocess, sys\n"
        f"path = {resolved!r}\n"
        f"page = {page}\n"
        f"dpi = {dpi}\n"
        f"out_png = '/tmp/_pe_vis/render.png'\n"
        f"if os.path.exists(out_png): os.remove(out_png)\n"
        f"try:\n"
        f"    import fitz\n"
        f"    doc = fitz.open(path)\n"
        f"    total = len(doc)\n"
        f"    if page < 1 or page > total:\n"
        f"        print(f'ERROR: page {{page}} out of range (1..{{total}})')\n"
        f"        sys.exit(2)\n"
        f"    pix = doc[page - 1].get_pixmap(dpi=dpi)\n"
        f"    pix.save(out_png)\n"
        f"    print(f'OK pages={{total}} size={{pix.width}}x{{pix.height}} via=fitz')\n"
        f"    sys.exit(0)\n"
        f"except ImportError:\n"
        f"    pass\n"
        f"if shutil.which('pdftoppm'):\n"
        f"    r = subprocess.run(['pdftoppm', '-png', '-r', str(dpi), '-f', str(page), '-l', str(page), '-singlefile', path, '/tmp/_pe_vis/render'], capture_output=True, text=True)\n"
        f"    if r.returncode == 0 and os.path.exists(out_png):\n"
        f"        print('OK via=pdftoppm')\n"
        f"        sys.exit(0)\n"
        f"    print('ERROR:', r.stderr[:400])\n"
        f"    sys.exit(1)\n"
        f"print('ERROR: neither pymupdf (fitz) nor pdftoppm is installed')\n"
        f"sys.exit(1)\n"
        f"PY"
    )
    res = await session.exec(render_cmd, timeout_sec=90)
    if res.get("exit_code") != 0:
      return f"error rendering PDF {resolved} page {page}: {res.get('output', '')[:600]}", None
    raw = await _read_image_safe(session, "/tmp/_pe_vis/render.png")
    url, meta = _process_image_bytes(raw, crop=crop, max_dim=max_dim)
    info = (res.get("output") or "").strip().splitlines()[-1] if res.get("output") else ""
    label = f"{resolved} p.{page} @{dpi}dpi ({info}, sent={meta['sent_size']}, crop={meta['crop']})"
    return f"Rendered {label} ({meta['bytes']} bytes). Inspect the attached image below.", {
        "label": label,
        "url": url,
    }

  if ext == ".dxf":
    render_cmd = (
        f"mkdir -p /tmp/_pe_vis && python3 - <<'PY'\n"
        f"import os, sys\n"
        f"out_png = '/tmp/_pe_vis/dxf.png'\n"
        f"if os.path.exists(out_png): os.remove(out_png)\n"
        f"import ezdxf, matplotlib\n"
        f"matplotlib.use('Agg')\n"
        f"import matplotlib.pyplot as plt\n"
        f"from ezdxf.addons.drawing import RenderContext, Frontend\n"
        f"from ezdxf.addons.drawing.matplotlib import MatplotlibBackend\n"
        f"doc = ezdxf.readfile({resolved!r})\n"
        f"msp = doc.modelspace()\n"
        f"fig = plt.figure(figsize=(14, 10), dpi={dpi})\n"
        f"ax = fig.add_axes([0, 0, 1, 1])\n"
        f"ctx = RenderContext(doc)\n"
        f"out = MatplotlibBackend(ax)\n"
        f"Frontend(ctx, out).draw_layout(msp, finalize=True)\n"
        f"fig.savefig(out_png, dpi={dpi}, facecolor='white')\n"
        f"print('OK dxf rendered entities=', len(msp))\n"
        f"PY"
    )
    res = await session.exec(render_cmd, timeout_sec=90)
    if res.get("exit_code") != 0:
      return f"error rendering DXF {resolved}: {res.get('output', '')[:600]}", None
    raw = await _read_image_safe(session, "/tmp/_pe_vis/dxf.png")
    url, meta = _process_image_bytes(raw, crop=crop, max_dim=max_dim)
    label = f"{resolved} (DXF render, sent={meta['sent_size']}, crop={meta['crop']})"
    return f"Rendered {label}. Inspect the attached image below.", {
        "label": label,
        "url": url,
    }

  return (
      f"error: unsupported visual format {ext!r} for {resolved}; supported:"
      " .png, .jpg, .webp, .tif, .pdf, .dxf"
  ), None


def prune_old_images(messages: list[dict[str, Any]], keep_last: int = 4) -> int:
  """Replaces older base64 image blocks with text placeholders to cap token cost."""
  image_msg_indices = []
  for idx, m in enumerate(messages):
    content = m.get("content")
    if isinstance(content, list) and any(
        isinstance(p, dict) and p.get("type") == "image_url" for p in content
    ):
      image_msg_indices.append(idx)
  to_prune = image_msg_indices[:-keep_last] if keep_last > 0 else image_msg_indices
  pruned = 0
  for idx in to_prune:
    new_parts = []
    for p in messages[idx]["content"]:
      if isinstance(p, dict) and p.get("type") == "image_url":
        pruned += 1
        continue
      new_parts.append(p)
    summary = " ".join(
        str(p.get("text", "")) for p in new_parts if isinstance(p, dict) and p.get("type") == "text"
    ).strip()
    messages[idx]["content"] = (
        f"{summary}\n[Image bytes pruned from older turn to save context; call view_image again if needed.]"
    ).strip()
  return pruned


def strip_all_images(messages: list[dict[str, Any]]) -> bool:
  """Strips all image_url blocks (fallback for text-only endpoints)."""
  return prune_old_images(messages, keep_last=0) > 0
