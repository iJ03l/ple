"""Zero-token preflight reconnaissance and MCP domain indexer."""

from __future__ import annotations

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
    p = pathlib.Path(cand)
    if p.is_dir() and p.resolve() != workdir.resolve():
        roots.append(p)

seen_dirs = set()
files = []
for root in roots:
    rres = str(root.resolve())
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
bins = ["pdftoppm", "pdftotext", "pdfinfo", "soffice", "libreoffice", "tesseract", "zip", "unzip", "gs"]
avail_bins = [b for b in bins if shutil.which(b)]
print(f"=== PYTHON PACKAGES: {', '.join(avail_pkgs) or 'none'} ===")
print(f"=== CLI TOOLS: {', '.join(avail_bins) or 'none'} ===")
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


async def run_preflight(
    session: taskbridge.Session,
    mcp_map: dict[str, tuple[Any, dict[str, Any]]],
) -> str:
  """Runs a fast read-only reconnaissance pass before Turn 1."""
  sections: list[str] = []
  try:
    res = await session.exec(PREFLIGHT_CMD, timeout_sec=30)
    out = (res.get("output") or "").strip()
    if out:
      sections.append(out[:12_000])
  except taskbridge.TaskError as exc:
    await session.log(f"preflight exec skipped: {exc}")

  # Auto-load task.md if it exists in workdir or an explicit directory cited in
  # the instruction (common across PLE engineering task briefs).
  candidate_dirs = [session.workdir]
  for m in PATH_RE.findall(session.instruction):
    p = m.rstrip(".,;:)'\"")
    if p.startswith(("/filesystem/", "/app/")) and not p.endswith(".zip"):
      candidate_dirs.append(p.rstrip("/"))
  checked: set[str] = set()
  for d in candidate_dirs[:4]:
    tpath = d if d.endswith("task.md") else f"{d}/task.md"
    if tpath in checked:
      continue
    checked.add(tpath)
    try:
      raw = await session.read_file(tpath)
      if raw and b"\0" not in raw[:1024]:
        txt = raw.decode("utf-8", "replace").strip()
        if txt and txt not in session.instruction:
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

  return "\n\n".join(sections)


async def snapshot_deliverables(session: taskbridge.Session) -> str:
  """Captures recently modified/created files in common deliverable trees."""
  cmd = r"""python3 - <<'PY'
import os, pathlib, time
roots = [os.getcwd(), "/filesystem", "/app/output", "/app/files"]
seen, found = set(), []
for r in roots:
    p = pathlib.Path(r)
    if not p.is_dir():
        continue
    rr = str(p.resolve())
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
