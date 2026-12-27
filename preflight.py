"""Zero-token preflight reconnaissance and MCP domain indexer."""

from __future__ import annotations

import asyncio
import collections
import re
from typing import Any

import taskbridge

# Script executed once before Turn 1 inside the task container (read-only).
# Filters out bulky web-app framework internals (node_modules, .venv, mcp server
# source trees) so the agent immediately sees actual engineering data files.
PREFLIGHT_CMD = r"""python3 - <<'PY'
import os, pathlib, shutil, importlib.util

workdir = pathlib.Path(os.getcwd())
print(f"=== WORKDIR: {workdir} ===")

SKIP_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "site-packages", "dist-packages",
    ".next", "build", "dist", ".cache", ".npm", ".uv",
}
SKIP_PREFIXES = ("/app/tools/", "/app/apps/", "/app/server/", "/app/frontend/")

roots = [workdir]
for cand in ("/filesystem", "/app/files", "/app/input", "/app/output"):
    try:
        p = pathlib.Path(cand)
        if p.is_dir() and p.resolve() != workdir.resolve():
            roots.append(p)
    except OSError:
        continue

seen_dirs = set()
files = []
for root in roots:
    try:
        rres = str(root.resolve())
    except OSError:
        continue
    if rres in seen_dirs:
        continue
    seen_dirs.add(rres)
    for cur, dirs, fnames in os.walk(root):
        if any(cur.startswith(sp.rstrip("/")) for sp in SKIP_PREFIXES):
            dirs[:] = []
            continue
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(fnames):
            if fn.startswith("."):
                continue
            fp = os.path.join(cur, fn)
            try:
                sz = os.path.getsize(fp)
            except OSError:
                sz = 0
            files.append((fp, sz))
            if len(files) >= 350:
                break
        if len(files) >= 350:
            break

ext_counts = {}
for fp, _ in files:
    ext = pathlib.Path(fp).suffix.lower() or "(no-ext)"
    ext_counts[ext] = ext_counts.get(ext, 0) + 1

print(f"File count (filtered, cap 350): {len(files)} | Ext summary: {dict(sorted(ext_counts.items(), key=lambda x: -x[1])[:12])}")
for fp, sz in files[:160]:
    if sz >= 1048576:
        sstr = f"{sz/1048576:.1f}MB"
    elif sz >= 1024:
        sstr = f"{sz/1024:.1f}KB"
    else:
        sstr = f"{sz}B"
    print(f"  {fp} ({sstr})")
if len(files) > 160:
    print(f"  ... ({len(files) - 160} more files omitted; inspect with find/ls)")

pkgs = [
    "numpy", "scipy", "pandas", "openpyxl", "docx", "fitz", "pdfplumber",
    "pypdf", "ezdxf", "ifcopenshell", "PIL", "matplotlib", "shapely",
    "pulp", "ortools", "cvxpy", "trimesh", "reportlab", "fpdf",
]
avail_pkgs = [p for p in pkgs if importlib.util.find_spec(p) is not None]
miss_core = [p for p in ("pandas", "PIL", "fitz", "pdfplumber", "ezdxf", "ifcopenshell", "openpyxl", "docx", "scipy", "shapely") if p not in avail_pkgs]
bins = ["pdftoppm", "pdftotext", "pdfinfo", "soffice", "libreoffice", "tesseract", "zip", "unzip", "gs"]
avail_bins = [b for b in bins if shutil.which(b)]
print(f"=== PYTHON PACKAGES INSTALLED: {', '.join(avail_pkgs) or 'none'} ===")
if miss_core:
    print(f"=== NOT INSTALLED (do NOT import): {', '.join(miss_core)} ===")
print(f"=== CLI TOOLS INSTALLED: {', '.join(avail_bins) or 'none'} ===")

# Fast zero-token structural index across engineering file formats (strict 12s budget)
import struct, time
t0 = time.monotonic()
idx_lines = []
avail_set = set(avail_pkgs)
sec_files = [(fp, sz) for fp, sz in files if pathlib.Path(fp).suffix.lower() == ".sec"]
if sec_files:
    avg_kb = sum(sz for _, sz in sec_files) / max(1, len(sec_files)) / 1024.0
    sample_sec = [os.path.basename(fp) for fp, _ in sec_files[:6]]
    idx_lines.append(f"  [SEC-MASTER] {len(sec_files)} guide-spec files (avg {avg_kb:.1f}KB, e.g. {sample_sec}) — parse & preserve full master text verbatim when tailoring!")
for fp, sz in files:
    if time.monotonic() - t0 > 12.0 or len(idx_lines) >= 45:
        break
    if sz == 0 or sz > 25_000_000:
        continue
    ext = pathlib.Path(fp).suffix.lower()
    rel = fp
    try:
        if ext == ".png":
            with open(fp, "rb") as fh:
                hdr = fh.read(24)
            if hdr[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", hdr[16:24])
                idx_lines.append(f"  [PNG] {rel}: {w}x{h}px")
        elif ext == ".xlsx" and "openpyxl" in avail_set:
            import openpyxl
            wb = openpyxl.load_workbook(fp, read_only=True, data_only=True)
            s_parts = []
            for sn in wb.sheetnames[:6]:
                ws = wb[sn]
                hdr = []
                for row in ws.iter_rows(min_row=1, max_row=4, values_only=True):
                    vals = [str(v).strip()[:28] for v in row if v is not None and str(v).strip()]
                    if vals:
                        hdr = vals[:6]
                        break
                s_parts.append(f"{sn}(r={ws.max_row}, hdr={hdr})")
            wb.close()
            idx_lines.append(f"  [XLSX] {rel}: " + "; ".join(s_parts))
        elif ext == ".csv":
            with open(fp, "r", encoding="utf-8", errors="replace") as fh:
                first = fh.readline().strip()[:140]
                nrows = 1 + sum(1 for _ in fh)
            idx_lines.append(f"  [CSV] {rel}: rows={nrows} hdr={first}")
        elif ext == ".pdf" and "fitz" in avail_set:
            try:
                import pymupdf as _pdf
            except ImportError:
                import fitz as _pdf
            doc = _pdf.open(fp)
            npages = len(doc)
            t1 = ""
            if npages:
                lines_p1 = [ln.strip() for ln in doc[0].get_text().splitlines() if ln.strip()]
                t1 = " | ".join(lines_p1[:2])[:110]
            doc.close()
            idx_lines.append(f"  [PDF] {rel}: {npages}p | {t1}")
        elif ext == ".dxf" and "ezdxf" in avail_set and sz <= 8_000_000:
            import ezdxf
            doc = ezdxf.readfile(fp)
            msp = doc.modelspace()
            layers = [l.dxf.name for l in doc.layers][:12]
            n_txt = sum(1 for e in msp if e.dxftype() in ("TEXT", "MTEXT"))
            idx_lines.append(f"  [DXF] {rel}: ents={len(msp)} txt={n_txt} layers={layers}")
        elif ext == ".ifc" and "ifcopenshell" in avail_set and sz <= 15_000_000:
            import ifcopenshell
            m = ifcopenshell.open(fp)
            units = [getattr(u, "Name", "") for u in m.by_type("IfcSIUnit") if getattr(u, "UnitType", "") == "LENGTHUNIT"]
            counts = {t: len(m.by_type(t)) for t in ("IfcBuilding", "IfcWall", "IfcSlab", "IfcOpeningElement", "IfcBeam", "IfcColumn", "IfcSpace") if m.by_type(t)}
            idx_lines.append(f"  [IFC] {rel}: schema={m.schema} len_unit={units} counts={counts}")
    except Exception:
        pass
if idx_lines:
    print("=== ENGINEERING CORPUS QUICK INDEX (auto-extracted) ===")
    for ln in idx_lines:
        print(ln)

idioms = []
if "ezdxf" in avail_set:
    idioms.append("ezdxf: doc = ezdxf.readfile(path); msp = doc.modelspace(); e.dxftype(), e.dxf.layer, e.dxf.text (TEXT) / e.plain_text() (MTEXT)")
if "ifcopenshell" in avail_set:
    idioms.append("ifcopenshell read/verify: m = ifcopenshell.open(p); import ifcopenshell.geom, ifcopenshell.util.element as u, ifcopenshell.util.unit as uu; scale_m = uu.calculate_unit_scale(m); u.get_psets(e); s=ifcopenshell.geom.settings(); s.set(s.USE_WORLD_COORDS, True); sh=ifcopenshell.geom.create_shape(s, e); verts=np.array(sh.geometry.verts).reshape(-1,3)")
    idioms.append("ifcopenshell create & validate IFC4: attach project.UnitsInContext = m.create_entity('IfcUnitAssignment', Units=[m.create_entity('IfcSIUnit', UnitType='LENGTHUNIT', Name='METRE', Prefix='MILLI')]); validate schema+EXPRESS via: import ifcopenshell.validate, logging; errs=[]; h=logging.Handler(); h.emit=lambda r: errs.append(r.getMessage()); lg=logging.getLogger('ifc'); lg.addHandler(h); ifcopenshell.validate.validate(m, lg, express_rules=True); assert not errs, errs[:5]; also verify uu.calculate_unit_scale(m) and world-space AABB clashes!")
if "fitz" in avail_set:
    idioms.append("pymupdf: import pymupdf; doc = pymupdf.open(p); [pg.get_text() for pg in doc]")
if "openpyxl" in avail_set:
    idioms.append("openpyxl: wb = openpyxl.load_workbook(p, data_only=True); ws = wb[name]; list(ws.iter_rows(values_only=True))")
if idioms:
    print("=== VERIFIED LIBRARY IDIOMS (use these exact APIs) ===")
    for ln in idioms:
        print("  " + ln)
PY"""

# Matches explicit paths to task.md or brief files mentioned in the instruction.
PATH_RE = re.compile(r"(/[\w./-]+)")


def group_mcp_tools(mcp_map: dict[str, tuple[Any, dict[str, Any]]]) -> str:
  """Groups discovered MCP tools by server and functional prefix."""
  if not mcp_map:
    return ""
  by_server: dict[str, dict[str, list[str]]] = {}
  for full_name, (server, tool_spec) in mcp_map.items():
    raw = tool_spec.get("name", full_name)
    prefix = re.split(r"[_.-]", raw, maxsplit=1)[0].lower() or "general"
    by_server.setdefault(server.name, collections.defaultdict(list))[prefix].append(
        full_name
    )
  lines = ["=== MCP APP DOMAIN INDEX (use mcp_find / mcp_call or direct tool) ==="]
  for sname, groups in by_server.items():
    lines.append(f"Server '{sname}' ({sum(len(v) for v in groups.values())} tools):")
    for prefix, names in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
      sample = ", ".join(names[:8])
      extra = f" ... (+{len(names) - 8} more)" if len(names) > 8 else ""
      lines.append(f"  [{prefix}] ({len(names)}): {sample}{extra}")
  return "\n".join(lines)


_READONLY_MCP_RE = re.compile(
    r"(?:^|_)(?:list_(?:mails?|emails?|messages?|threads?|channels?|events?"
    r"|tickets?|issues?|cases?|projects?|tasks?|work_packages?|notes?|documents?)"
    r"|get_inbox|get_messages)$",
    re.I,
)


def _mcp_probe_priority(raw_name: str) -> int:
  low = raw_name.lower()
  if any(k in low for k in ("mail", "email", "inbox")):
    return 0
  if any(k in low for k in ("message", "thread", "channel")):
    return 1
  if any(k in low for k in ("ticket", "issue", "case", "work_package", "project", "task")):
    return 2
  if any(k in low for k in ("event", "calendar")):
    return 3
  return 4


async def probe_mcp_readonly(
    session: taskbridge.Session,
    mcp_map: dict[str, tuple[Any, dict[str, Any]]],
) -> str:
  """Auto-collects bounded read-only MCP list snapshots before Turn 1."""
  if not mcp_map:
    return ""
  candidates: list[tuple[int, str, str, Any, dict[str, Any]]] = []
  for full_name, (server, tool_spec) in mcp_map.items():
    raw = str(tool_spec.get("name", full_name))
    if not _READONLY_MCP_RE.search(raw):
      continue
    schema = tool_spec.get("inputSchema") or {}
    if schema.get("required"):
      continue
    prefix = re.split(r"[_.-]", raw, maxsplit=1)[0].lower() or "general"
    candidates.append((_mcp_probe_priority(raw), prefix, full_name, server, tool_spec))

  if not candidates:
    return ""

  candidates.sort(key=lambda item: (item[0], item[1], item[2]))
  chosen: list[tuple[str, Any, dict[str, Any]]] = []
  seen_prefixes: set[str] = set()
  for _, prefix, full_name, server, tool_spec in candidates:
    if prefix in seen_prefixes:
      continue
    seen_prefixes.add(prefix)
    chosen.append((full_name, server, tool_spec))
    if len(chosen) >= 6:
      break

  blocks: list[str] = []
  total_chars = 0
  for full_name, server, tool_spec in chosen:
    try:
      out, _ = await asyncio.wait_for(
          server.call(tool_spec["name"], {}), timeout=8.0
      )
      txt = (out or "").strip()
    except Exception as exc:
      await session.log(f"preflight mcp probe {full_name} skipped: {str(exc)[:120]}")
      continue
    if not txt or txt.lower().startswith("error:"):
      continue
    chunk = txt[:2500]
    if len(txt) > 2500:
      chunk += "\n[... truncated; call tool with filters/pagination for more ...]"
    block = f"--- {full_name}() ---\n{chunk}"
    if total_chars + len(block) > 12_000:
      break
    blocks.append(block)
    total_chars += len(block)

  if not blocks:
    return ""
  return (
      "=== LIVE MCP STATE SNAPSHOT (auto-collected, read-only; inspect relevant"
      " items/attachments via mcp_call before finalizing) ===\n"
      + "\n\n".join(blocks)
  )


async def run_preflight(
    session: taskbridge.Session,
    mcp_map: dict[str, tuple[Any, dict[str, Any]]],
) -> str:
  """Runs a fast read-only reconnaissance pass before Turn 1."""
  sections: list[str] = []
  try:
    res = await session.exec(PREFLIGHT_CMD, timeout_sec=40)
    out = (res.get("output") or "").strip()
    if out:
      sections.append(out[:18_000])
  except taskbridge.TaskError as exc:
    await session.log(f"preflight exec skipped: {exc}")

  # Auto-load task.md / Task.md if it exists in the discovered workspace files
  # or an explicit directory cited in the instruction.
  brief_candidates: list[str] = []
  if sections:
    for line in sections[0].splitlines():
      m_f = re.match(r"^\s+(/\S+)\s+\(", line)
      if not m_f:
        continue
      fp = m_f.group(1)
      base = fp.rsplit("/", 1)[-1].lower()
      if base in ("task.md", "brief.md", "instructions.md"):
        brief_candidates.append(fp)

  for m in PATH_RE.findall(session.instruction):
    p = m.rstrip(".,;:)'\"")
    if p.startswith(("/filesystem/", "/app/")) and not p.endswith(".zip"):
      d = p.rstrip("/")
      if d.lower().endswith(".md"):
        brief_candidates.append(d)
      else:
        brief_candidates.append(f"{d}/task.md")
        brief_candidates.append(f"{d}/Task.md")

  checked: set[str] = set()
  for tpath in brief_candidates[:6]:
    if tpath in checked:
      continue
    checked.add(tpath)
    try:
      raw = await session.read_file(tpath)
      if raw and b"\0" not in raw[:1024]:
        txt = raw.decode("utf-8", "replace").strip()
        if txt:
          if txt not in session.instruction:
            sections.append(
                f"=== PRELOADED {tpath} ({len(txt)} chars) ===\n{txt[:10_000]}"
                + ("\n[... truncated; use read_file for remainder ...]" if len(txt) > 10_000 else "")
            )
          break
    except taskbridge.TaskError:
      continue

  mcp_index = group_mcp_tools(mcp_map)
  if mcp_index:
    sections.append(mcp_index)

  mcp_live = await probe_mcp_readonly(session, mcp_map)
  if mcp_live:
    sections.append(mcp_live)

  return "\n\n".join(sections)


async def snapshot_deliverables(session: taskbridge.Session) -> str:
  """Captures recently modified/created files in common deliverable trees."""
  cmd = r"""python3 - <<'PY'
import os, pathlib, time
roots = [os.getcwd(), "/filesystem", "/app/output", "/app/files"]
seen, found = set(), []
for r in roots:
    try:
        p = pathlib.Path(r)
        if not p.is_dir():
            continue
        rr = str(p.resolve())
    except OSError:
        continue
    if rr in seen:
        continue
    seen.add(rr)
    for cur, dirs, fnames in os.walk(p):
        if any(seg in cur for seg in ("/node_modules", "/.venv", "/.git", "/__pycache__", "/app/tools")):
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".venv", ".git", "__pycache__")]
        for fn in fnames:
            fp = os.path.join(cur, fn)
            try:
                st = os.stat(fp)
                found.append((st.st_mtime, st.st_size, fp))
            except OSError:
                pass
found.sort(reverse=True)
print("=== MOST RECENTLY MODIFIED FILES ON DISK (top 40) ===")
for mtime, sz, fp in found[:40]:
    ts = time.strftime("%H:%M:%S", time.gmtime(mtime))
    print(f"  {ts}Z | {sz:>10d} B | {fp}")
PY"""
  try:
    res = await session.exec(cmd, timeout_sec=20)
    return (res.get("output") or "").strip()[:6000]
  except taskbridge.TaskError as exc:
    return f"(snapshot unavailable: {exc})"


async def capture_file_state(session: taskbridge.Session) -> dict[str, tuple[int, int]]:
  """Returns {filepath: (mtime_ns, size)} across deliverable trees (zero-token check)."""
  cmd = r"""python3 - <<'PY'
import json, os, pathlib
roots = [os.getcwd(), "/filesystem", "/app/output", "/app/files"]
seen, state = set(), {}
for r in roots:
    try:
        p = pathlib.Path(r)
        if not p.is_dir():
            continue
        rr = str(p.resolve())
    except OSError:
        continue
    if rr in seen:
        continue
    seen.add(rr)
    for cur, dirs, fnames in os.walk(p):
        if any(seg in cur for seg in ("/node_modules", "/.venv", "/.git", "/__pycache__", "/app/tools")):
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".venv", ".git", "__pycache__")]
        for fn in fnames:
            if fn.startswith("."):
                continue
            fp = os.path.join(cur, fn)
            try:
                st = os.stat(fp)
                state[fp] = [st.st_mtime_ns, st.st_size]
            except OSError:
                pass
print(json.dumps(state))
PY"""
  try:
    res = await session.exec(cmd, timeout_sec=20)
    raw = (res.get("output") or "").strip()
    if raw:
      import json as _json
      data = _json.loads(raw.splitlines()[-1])
      return {k: (int(v[0]), int(v[1])) for k, v in data.items()}
  except Exception:
    pass
  return {}


async def check_missing_paths(
    session: taskbridge.Session, paths: list[str]
) -> list[str]:
  """Returns paths that do not exist as non-empty regular files (symlink-safe)."""
  if not paths:
    return []
  import json as _json
  import shlex as _shlex
  snippet = (
      "import json, os; ps = "
      + _json.dumps(paths)
      + "; print(json.dumps([p for p in ps if not (os.path.isfile(p) and os.path.getsize(p) > 0)]))"
  )
  cmd = f"python3 -c {_shlex.quote(snippet)}"
  try:
    res = await session.exec(cmd, timeout_sec=15)
    raw = (res.get("output") or "").strip()
    if raw:
      data = _json.loads(raw.splitlines()[-1])
      if isinstance(data, list):
        return [str(x) for x in data]
  except Exception:
    pass
  return []


