"""pe-verify-opt: Physical-Engineering Verify-then-Optimize Agent Harness.

Built on a streaming OpenAI-compatible multi-provider core (Gemini, Claude,
GPT-6, and open-weight models) with five togglable engineering modules:
  1. ENABLE_PREFLIGHT: Zero-token workspace, tool, task.md & MCP domain indexing.
  2. ENABLE_VISION:    Multimodal PNG/PDF/DXF drawing inspector with zoom crops
                       and automatic image-history pruning.
  3. ENABLE_PE_WORKFLOW: Five-phase PE discipline (superseding-authority audit,
                       high-precision constraint ledger, SSOT computation,
                       G=1 hard-gate verification, O'->1 optimization).
  4. ENABLE_CRITIC:    Clean-room independent Senior PE Verifier & fix loop.
  5. MAX_TURNS / MAX_CRITIC_ROUNDS: Budget controls for Pareto-frontier scaling.
"""

from __future__ import annotations

import asyncio
import json
import os
import posixpath
import random
import re
import sys
import types
from typing import Any

import openai
import preflight
import prompts
import taskbridge
import vision

MODEL = os.environ.get("MODEL_NAME", "")
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
XHIGH_MODELS = ("gemini-4-neon", "gemini-4-hydrogen", "gemini-helium")


def _default_effort(model_name: str) -> str:
  low = model_name.lower()
  if any(m in low for m in MAX_EFFORT_MODELS):
    return "max"
  if any(m in low for m in XHIGH_MODELS):
    return "xhigh"
  return "high"


EFFORT = os.environ.get("REASONING_EFFORT") or _default_effort(MODEL)
RESPONSES_MODELS = ("gpt-6",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
CACHE_MARK = "claude" in MODEL.lower()


def _env_flag(name: str, default: bool = True) -> bool:
  raw = os.environ.get(name)
  if raw is None:
    return default
  return raw.strip().lower() not in ("0", "false", "no", "off", "")


ENABLE_PREFLIGHT = _env_flag("ENABLE_PREFLIGHT", True)
ENABLE_VISION = _env_flag("ENABLE_VISION", True)
ENABLE_PE_WORKFLOW = _env_flag("ENABLE_PE_WORKFLOW", True)
ENABLE_CRITIC = _env_flag("ENABLE_CRITIC", True)
MAX_CRITIC_ROUNDS = int(os.environ.get("MAX_CRITIC_ROUNDS", "2"))
CRITIC_MAX_TURNS = int(os.environ.get("CRITIC_MAX_TURNS", "12"))
MAX_TURNS = int(os.environ.get("MAX_TURNS", "120"))
MAX_LIVE_IMAGES = int(os.environ.get("MAX_LIVE_IMAGES", "4"))

COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "120000"))
TOOL_RESULT_CHARS = 48_000
DIRECT_MCP_CHARS = 40_000
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = 10
FINISH_MARGIN_SEC = 180
RETRY_WAITS = (5, 12, 25, 45, 75, 120, 180, 240)
DAILY_QUOTA_RE = re.compile(
    r"RequestsPerDay|PerDay|requests per day|daily.*(quota|limit)"
    r"|free-models-per-day|Please retry in \d+h",
    re.I,
)
RETRY_DELAY_RE = re.compile(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", re.I)


def _is_daily_quota(error_text: str) -> bool:
  if DAILY_QUOTA_RE.search(error_text):
    return True
  m = RETRY_DELAY_RE.search(error_text)
  return bool(m and float(m.group(1)) > 600.0)


CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
IMAGE_UNSUPPORTED = re.compile(
    r"image_url|image input|does not support image|multimodal|vision.*not support",
    re.I,
)
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
MIN_OUTPUT = 1024
UNREAD_KEEP = 600
CONTEXT_MARGIN = 1024
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)|extra (inputs|fields)|unexpected|invalid value",
    re.I,
)

CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def _make_client() -> openai.AsyncOpenAI:
  return openai.AsyncOpenAI(
      base_url=os.environ.get("MODEL_BASE_URL"),
      api_key=os.environ.get("MODEL_API_KEY") or "none",
      max_retries=0,
      timeout=900,
  )


client = _make_client()


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


BASE_TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Prefer writing AND executing Python scripts in one bash call"
        " (cat << 'EOF' > /tmp/_pe_work/x.py ... EOF && python3 /tmp/_pe_work/x.py)"
        " instead of separate write_file + bash turns. Starts in workdir.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": "Stop the command after this many seconds (default 240).",
        },
    ),
    tool(
        "read_file",
        "Read a UTF-8 text file from the task container.",
        ["path"],
        path={"type": "string"},
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created automatically.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": "Append to the file instead of overwriting.",
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must match uniquely unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]

VISION_TOOL = tool(
    "view_image",
    "Visually inspect an engineering drawing, schedule, or document page"
    " (.png, .jpg, .webp, .pdf, .dxf). For PDFs, specify 1-based page and dpi."
    " Use normalized crop=[x0, y0, x1, y1] (0.0-1.0) to zoom closely into"
    " callouts, dimensions, title blocks, or congested drawing areas.",
    ["path"],
    path={"type": "string", "description": "Path to .png/.jpg/.pdf/.dxf file."},
    page={"type": "integer", "description": "1-based PDF page number (default 1)."},
    dpi={"type": "integer", "description": "Render DPI for PDF/DXF (default 150, max 300)."},
    crop={
        "type": "array",
        "items": {"type": "number"},
        "description": "Optional normalized [x0, y0, x1, y1] crop box in [0, 1].",
    },
    max_dim={"type": "integer", "description": "Max output pixel dimension (default 1400, max 1800; use 1200 for full-sheet overviews)."},
)

MCP_CATALOG_TOOLS = [
    tool(
        "mcp_find",
        "Search the task's MCP app tools by keyword or name and return their"
        " descriptions and JSON parameter schemas.",
        ["query"],
        query={"type": "string"},
    ),
    tool(
        "mcp_call",
        "Execute one of the task's MCP app tools by exact listed name.",
        ["tool", "arguments"],
        tool={"type": "string"},
        arguments={"type": "object"},
    ),
]

MCP_DIRECT_NOTE = "\n\nThe task also provides local MCP app tools (named <server>__<tool>)."
MCP_CATALOG_NOTE = (
    "\n\nThe task provides local MCP app tools listed below. Call `mcp_find`"
    " to view parameter schemas, then `mcp_call` to run them.\n{catalog}"
)


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str) -> str:
  cleaned = re.sub(r"<(think|thought)>.*?(</\1>|$)", "", text or "", flags=re.S | re.I)
  return cleaned.strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def reasoning_details_merge(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is not None
        and last.get("type") == b.get("type") == "reasoning.text"
        and last.get("index") == b.get("index")
        and not last.get("signature")
        and not b.get("signature")
    ):
      last["text"] = (last.get("text") or "") + (b.get("text") or "")
      continue
    out.append(dict(b))
  return out


def merged(old: Any, new: Any, key: str = "") -> Any:
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if key == "reasoning_details" and isinstance(new, list):
    return reasoning_details_merge(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def signed(block: Any) -> bool:
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def marked(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Adds Claude prompt-cache breakpoints on system prompt and newest message."""
  if not CACHE_MARK or not messages:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    elif isinstance(content, list) and content:
      parts = [dict(p) if isinstance(p, dict) else p for p in content]
      if isinstance(parts[-1], dict):
        parts[-1]["cache_control"] = {"type": "ephemeral"}
      out[i] = {**m, "content": parts}
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      content = m["content"]
      if isinstance(content, list):
        conv = []
        for p in content:
          if isinstance(p, dict) and p.get("type") == "image_url":
            url = (p.get("image_url") or {}).get("url", "")
            conv.append({"type": "input_image", "image_url": url})
          elif isinstance(p, dict) and p.get("type") == "text":
            conv.append({"type": "input_text", "text": p.get("text", "")})
        items.append({"role": m["role"], "content": conv})
      else:
        items.append({"role": m["role"], "content": content})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      items += [
          {
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


class MCPServer(taskbridge.MCPClient):
  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="pe-verify-opt")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(
      self, name: str, arguments: dict[str, Any]
  ) -> tuple[str, list[dict[str, Any]]]:
    result = await self.call_tool(name, arguments)
    parts: list[str] = []
    images: list[dict[str, Any]] = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for idx, item in enumerate(content):
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "image" and item.get("data"):
        mime = item.get("mimeType") or "image/png"
        images.append({
            "label": f"MCP {self.name}.{name} image #{idx + 1}",
            "url": f"data:{mime};base64,{item['data']}",
        })
        parts.append(f"[Attached MCP image #{idx + 1} ({mime}) below]")
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return (f"error: {text}" if result.get("isError") else text), images


class Reply:
  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra: dict[str, Any] = {}
    self._by_index: dict[int, int] = {}
    self._by_id: dict[str, int] = {}
    self._last: int | None = None

  def add_call(self, part: Any) -> None:
    index = getattr(part, "index", None)
    call_id = getattr(part, "id", None) or ""
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if key is not None and call_id and self.calls[key]["id"] not in ("", call_id):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    message: dict[str, Any] = {
        **self.extra,
        "role": "assistant",
        "content": self.text or None,
    }
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):
  pass


class QuotaExhausted(Exception):
  pass


class CutOff(asyncio.TimeoutError):
  pass


class StreamBadRequest(openai.OpenAIError):
  pass


class StreamCut(openai.OpenAIError):
  pass


def stream_error(error: Any) -> openai.OpenAIError:
  def field(name: str) -> Any:
    return error.get(name) if isinstance(error, dict) else getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message) or IMAGE_UNSUPPORTED.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class RoleAgent:
  """Single-role streaming tool-calling agent (Worker or Clean-Room Critic)."""

  def __init__(
      self,
      session: taskbridge.Session,
      mcp_map: dict[str, tuple[MCPServer, dict[str, Any]]],
      mcp_tools_defs: list[dict[str, Any]],
      role: str,
      system_prompt: str,
      read_only: bool = False,
      allow_vision: bool = True,
      max_turns: int = MAX_TURNS,
      update_final: bool = True,
  ):
    self.session = session
    self.mcp = mcp_map
    self.role = role
    self.read_only = read_only
    self.vision_ok = allow_vision
    self.max_turns = max_turns
    self.update_final = update_final
    self.turns = 0
    self.images_viewed = 0
    self.mcp_calls = 0
    self.quota_exhausted = False

    tools = list(BASE_TOOLS[:2] if read_only else BASE_TOOLS)
    if allow_vision:
      tools.append(VISION_TOOL)
    tools += mcp_tools_defs
    self.tools = tools

    self.messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt}
    ]
    self.prompt_tokens = 0
    self.output_ceiling = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    self.context_window: int | None = None
    self.max_output = self.output_ceiling
    self.token_limit = "max_completion_tokens"
    self.effort = {"reasoning_effort": EFFORT}
    self.responses = MODEL.lower().startswith(RESPONSES_MODELS)
    self.finish_margin = FINISH_MARGIN_SEC

  async def run_turn_loop(
      self, user_prompt: str, stop_margin_sec: float
  ) -> str:
    """Appends `user_prompt` and runs until the model answers without tool calls."""
    self.finish_margin = stop_margin_sec
    self.messages.append({"role": "user", "content": user_prompt})
    nudges, head = 0, ""

    while True:
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        return await self.finish("Time budget for this stage is nearly up.")
      if self.turns >= self.max_turns:
        return await self.finish(
            f"Turn budget ({self.max_turns} turns) reached for this stage."
        )
      self.turns += 1
      try:
        reply = await self.complete(head=head)
      except QuotaExhausted as exc:
        self.quota_exhausted = True
        if self.turns >= 2:
          await self.session.log(
              f"{self.role}: daily quota reached after {self.turns - 1} turn(s);"
              " preserving deliverables on disk and closing cleanly."
          )
          return self.session.final_message if self.update_final else ""
        raise
      except OutOfTime:
        return await self.finish("Time is almost up and the model is not answering.")
      except CutOff:
        return await self.finish("Time is almost up.")

      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        self.messages.append(reply.message())
      text = visible(head + reply.text)
      if text and self.update_final:
        self.session.final_message = text

      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        if visible(reply.text) or nudges >= 2:
          return text or (self.session.final_message if self.update_final else "")
        nudges += 1
        self.messages.append({
            "role": "user",
            "content": (
                "Continue the task; when finished, answer with your concise"
                " engineering summary."
            ),
        })
        continue

      nudges, head = 0, ""
      pending_images: list[dict[str, Any]] = []
      for call, args in zip(reply.calls.values(), arguments):
        if isinstance(args, dict):
          result, imgs = await self.run_tool(call["name"], args)
          pending_images.extend(imgs)
        else:
          result = args
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit;"
              " write large files in parts."
          )
        self.messages.append({
            "role": "tool",
            "tool_call_id": call["id"],
            "content": result,
        })

      left = self.session.time_left()
      if left is not None:
        cue = ""
        if self.role == "worker" and ENABLE_PE_WORKFLOW and self.turns in (8, 14):
          cue = (
              " | checkpoint: consolidate extraction into /tmp/_pe_work/ and"
              " ensure a first complete valid deliverable is written on disk"
              " before further refinement"
          )
        self.messages[-1]["content"] += (
            f"\n[{int(left // 60)} min left | {self.role} turn"
            f" {self.turns}/{self.max_turns}{cue}]"
        )

      if pending_images and self.vision_ok:
        parts: list[dict[str, Any]] = []
        for idx, im in enumerate(pending_images, 1):
          parts.append({
              "type": "text",
              "text": f"[Image {idx}/{len(pending_images)}] {im['label']}",
          })
          parts.append({"type": "image_url", "image_url": {"url": im["url"]}})
        self.messages.append({"role": "user", "content": parts})
        pruned = vision.prune_old_images(self.messages, keep_last=MAX_LIVE_IMAGES)
        if pruned:
          await self.session.log(f"{self.role}: pruned {pruned} old image(s)")

      if self.prompt_tokens > self.compact_at():
        await self.compact()

  async def finish(self, why: str) -> str:
    self.messages.append({
        "role": "user",
        "content": (
            f"{why} Stop calling tools now and output your concise final"
            " engineering summary (or verdict)."
        ),
    })
    left = self.session.time_left()
    reserve = (
        0 if left is None else max(0.0, left - max(5.0, taskbridge.time_share(left, 30)))
    )
    try:
      text = visible(
          (await self.complete(tool_choice="none", reserve=reserve, head="")).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime, QuotaExhausted):
      text = ""
    if text and self.update_final:
      self.session.final_message = text
    return text or (self.session.final_message if self.update_final else "")

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> Reply:
    reserve = self.finish_margin if reserve is None else reserve
    waits = iter(RETRY_WAITS)
    while True:
      try:
        reply = await self.stream(self.messages, tool_choice, reserve, head)
        if reply.finish is None and reply.calls:
          all_valid = True
          for c in reply.calls.values():
            try:
              if not isinstance(json.loads(c["arguments"] or "{}"), dict):
                all_valid = False
                break
            except ValueError:
              all_valid = False
              break
          if all_valid:
            reply.finish = "tool_calls"
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        await self.record(reply)
        return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 400 and await self.remedy(str(exc)):
          continue
        if exc.status_code == 429 and _is_daily_quota(str(exc)):
          await self.session.log(
              f"{self.role} hit non-transient daily quota ({str(exc)[:220]});"
              " skipping retries."
          )
          raise QuotaExhausted(str(exc)[:240]) from exc
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if await self.remedy(str(exc)):
          continue
        raise
      except (openai.APIError, StreamCut) as exc:
        failure = exc
      wait = next(waits, None)
      if wait is None:
        raise failure
      if isinstance(failure, (openai.APIConnectionError, StreamCut)):
        global client
        old_client = client
        client = _make_client()
        try:
          await old_client.close()
        except Exception:
          pass
      wait_j = wait + random.uniform(0.0, min(5.0, wait * 0.25))
      left = self.session.time_left()
      if left is not None and left - wait_j < reserve:
        await self.session.log(
            f"{self.role} call failed ({str(failure)[:240]}); no time to wait {wait_j:.1f}s"
        )
        raise OutOfTime(str(failure)[:240]) from failure
      await self.session.log(
          f"{self.role} call failed ({str(failure)[:240]}); retry in {wait_j:.1f}s"
      )
      await asyncio.sleep(wait_j)

  async def remedy(self, error: str) -> bool:
    if IMAGE_UNSUPPORTED.search(error):
      self.vision_ok = False
      stripped = vision.strip_all_images(self.messages)
      self.tools = [t for t in self.tools if t["function"]["name"] != "view_image"]
      if stripped:
        await self.session.log(
            f"{self.role}: endpoint rejected image_url; stripped images and disabled vision"
        )
        return True
    if CONTEXT_FULL.search(error):
      vision.prune_old_images(self.messages, keep_last=1)
      sent, measured = self.max_output, self.learn_context(error)
      if measured and self.room() >= MIN_OUTPUT and self.output_limit() < sent:
        return True
      return bool(
          await self.compact(force=True)
          or (not measured and self.output_limit() < sent)
          or self.cut_unread()
      )
    return (
        self.use_responses(error)
        or self.use_max_tokens(error)
        or self.downgrade_or_drop_effort(error)
        or self.shrink_output(error)
    )

  def use_responses(self, error: str) -> bool:
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def downgrade_or_drop_effort(self, error: str) -> bool:
    if not self.effort or not re.search(r"reasoning[._]effort|thinking", error, re.I):
      return False
    cur = self.effort.get("reasoning_effort")
    if cur in ("xhigh", "max"):
      self.effort = {"reasoning_effort": "high"}
      return True
    self.effort = {}
    return True

  def shrink_output(self, error: str) -> bool:
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed )?(?:number of )?(?:output|completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str) -> bool:
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      self.prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window)

  def room(self) -> int | None:
    return (
        self.context_window - self.prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self) -> int:
    room = self.room()
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    if not self.context_window:
      return COMPACT_AT_TOKENS
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(COMPACT_AT_TOKENS, self.context_window - room - CONTEXT_MARGIN),
    )

  def estimate_prompt_tokens(self) -> int:
    total = 0
    for m in self.messages:
      content = m.get("content")
      if isinstance(content, list):
        for p in content:
          if isinstance(p, dict) and p.get("type") == "image_url":
            total += 1600
          else:
            total += len(json.dumps(p)) // 4
      else:
        total += (
            len(json.dumps({k: v for k, v in m.items() if k != "output_items"}))
            // 4
        )
    return total

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    left = self.session.time_left()
    self.max_output = self.output_limit()
    reply = Reply()

    async def read():
      if self.responses:
        await self.respond(reply, messages, tool_choice)
        return
      stream = await client.chat.completions.create(
          model=MODEL,
          messages=marked(messages),
          tools=self.tools,
          tool_choice=tool_choice,
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          **{self.token_limit: self.max_output},
      )
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(read(), None if left is None else max(1.0, left - reserve))
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None and self.update_final:
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc

    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(self.messages)}"
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def respond(
      self, reply: Reply, messages: list[dict[str, Any]], tool_choice: str
  ) -> None:
    effort = self.effort.get("reasoning_effort")
    stream = await client.responses.create(
        model=MODEL,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False}
            for t in self.tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = chat_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"

  async def record(self, reply: Reply) -> None:
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  async def report(self, reply: Reply) -> None:
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        MODEL, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  async def run_tool(
      self, name: str, args: dict[str, Any]
  ) -> tuple[str, list[dict[str, Any]]]:
    await self.session.log(f"{self.role}:{name} {json.dumps(args)[:350]}")
    try:
      if name == "view_image":
        if not self.vision_ok:
          return "error: vision is unavailable on this model; use bash/python text/OCR tools.", []
        txt, img = await vision.inspect_visual(
            self.session,
            path=str(args.get("path", "")),
            page=int(args.get("page", 1) or 1),
            dpi=int(args.get("dpi", 150) or 150),
            crop=args.get("crop"),
            max_dim=int(args.get("max_dim", 1400) or 1400),
        )
        if img:
          self.images_viewed += 1
          return txt, [img]
        return txt, []
      if name == "mcp_call":
        tname = str(args.get("tool", ""))
        targs = args.get("arguments") or {}
        if isinstance(targs, str):
          targs = json.loads(targs)
        if tname not in self.mcp:
          return f"error: no MCP tool named {tname!r}; use mcp_find", []
        server, t = self.mcp[tname]
        self.mcp_calls += 1
        out, imgs = await server.call(t["name"], targs)
        return clip(out), imgs
      if name in self.mcp:
        server, t = self.mcp[name]
        self.mcp_calls += 1
        out, imgs = await server.call(t["name"], args)
        return clip(out), imgs
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", ""))), []
      if self.read_only and name in ("write_file", "edit_file"):
        return f"error: {name} is disabled in read-only review mode", []
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
      }.get(name)
      if not handler:
        return f"error: there is no tool named {name}", []
      return clip(await handler(**args)), []
    except taskbridge.TaskError as exc:
      return f"error: {exc}", []
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
        OSError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}", []

  def find_mcp(self, query: str) -> str:
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return f"no tool matches {query!r}; check the MCP domain index in the prompt"
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  def path(self, path: str) -> str:
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def bash(self, command: str, timeout_sec: int = 240) -> str:
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - self.finish_margin)))
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 240, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        f"exit code {result['exit_code']}{note}\n"
        f"{result['output'] or '(no output)'}"
    )

  async def read_file(self, path: str) -> str:
    data = await self.session.read_file(self.path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect visual"
          " files with view_image or binary formats via bash python3."
      )
    return data.decode("utf-8", "replace") or "(empty file)"

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context or"
          " set replace_all=true"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  def unread(self) -> list[dict[str, Any]]:
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    vision.prune_old_images(self.messages, keep_last=1 if force else 2)
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    cuts, size = [], max(
        self.estimate_prompt_tokens(), self.prompt_tokens if force else 0
    )
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if force and self.context_window and size <= self.compact_at():
        break
      if isinstance(m["content"], str) and len(m["content"]) > 600 and id(m) not in unread:
        size -= (len(m["content"]) - 400) // 4
        m["content"] = (
            m["content"][:400]
            + "\n[... compacted; rerun tool if needed ...]"
        )
        cuts.append(n)
    if cuts:
      await self.session.log(f"{self.role}: compacted {len(cuts)} old tool outputs")
      self.prompt_tokens = self.estimate_prompt_tokens()
      if (
          not force
          or not self.context_window
          or self.prompt_tokens <= self.compact_at()
      ):
        return True
    cut = len(self.messages) - 6
    while cut > 3 and self.messages[cut]["role"] == "tool":
      cut -= 1
    if cut < 10:
      return bool(cuts)
    try:
      notes = await self.stream(
          self.messages[:cut]
          + [{"role": "user", "content": prompts.SUMMARY_PROMPT}],
          "none",
          self.finish_margin,
      )
    except (openai.APIError, StreamCut, asyncio.TimeoutError) as exc:
      await self.session.log(
          f"{self.role}: compaction notes failed ({str(exc)[:180]})"
      )
      return bool(cuts)
    await self.report(notes)
    text = visible(notes.text) if notes.finish is not None else ""
    if not text:
      return bool(cuts)
    self.messages = (
        self.messages[:2]
        + [{
            "role": "user",
            "content": "Engineering continuity notes from earlier turns:\n" + text,
        }]
        + self.messages[cut:]
    )
    await self.session.log(f"{self.role}: replaced {cut - 2} turns with continuity notes")
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  def cut_unread(self) -> bool:
    unread = [
        m for m in self.unread()
        if isinstance(m["content"], str) and len(m["content"]) > 2 * UNREAD_KEEP
    ]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens()
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


async def connect_mcp(
    session: taskbridge.Session,
) -> tuple[dict[str, tuple[MCPServer, dict[str, Any]]], list[dict[str, Any]], str]:
  """Connects once to all task MCP servers and builds OpenAI tool schemas."""
  mcp_map: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
  for spec in session.mcp_servers:
    server = MCPServer(session, spec)
    try:
      await server.start()
    except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
      await session.log(f"MCP server {server.name} unavailable: {exc}")
      continue
    for t in server.tools:
      name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
      mcp_map[unique_name(name, mcp_map)] = (server, t)
    await session.log(f"MCP server {server.name}: {len(server.tools)} tools")
  if not mcp_map:
    return mcp_map, [], ""

  functions = [
      {
          "type": "function",
          "function": {
              "name": name,
              "description": (t.get("description") or t["name"])[:1024],
              "parameters": (
                  {
                      k: v
                      for k, v in (t.get("inputSchema") or {}).items()
                      if k != "$schema"
                  }
                  or {"type": "object", "properties": {}}
              ),
          },
      }
      for name, (_, t) in mcp_map.items()
  ]
  if (
      len(json.dumps(functions)) <= DIRECT_MCP_CHARS
      and len(BASE_TOOLS) + 1 + len(functions) <= MAX_TOOLS
  ):
    return mcp_map, functions, MCP_DIRECT_NOTE
  servers: dict[str, list[str]] = {}
  for name, (server, _) in mcp_map.items():
    servers.setdefault(server.name, []).append(name)
  catalog = "\n".join(f"{s}: {', '.join(names)}" for s, names in servers.items())
  return mcp_map, list(MCP_CATALOG_TOOLS), MCP_CATALOG_NOTE.format(catalog=catalog)


def _critic_passed(verdict_text: str) -> bool:
  head = verdict_text.strip().splitlines()[0].strip().upper() if verdict_text.strip() else ""
  if head == "PASS" or "VERDICT: PASS" in verdict_text.upper()[:160]:
    return True
  return False


_DELIV_PATH_RE = re.compile(
    r"(/(?:filesystem|app/files|app/output|workspace)/[^\s`'\"(),;]+\.(?:zip|ifc|py|xlsx|docx|pdf|dxf))"
)
_DELIV_CTX_RE = re.compile(
    r"\b(write|deliver|deliverable|save|submit|submission|output|package|produce|place|create)\b",
    re.I,
)
_INPUT_SEG_RE = re.compile(
    r"/(?:input|templates?|reference|standards|drawings)/|SUPERSEDED|TEMPLATE",
    re.I,
)


def _expected_deliverable_paths(
    instruction: str, initial_files: dict[str, tuple[int, int]]
) -> list[str]:
  """Extracts explicit non-preexisting deliverable file paths cited in the prompt."""
  out: list[str] = []
  seen: set[str] = set()
  for m in _DELIV_PATH_RE.finditer(instruction):
    p = m.group(1).rstrip(".,;:)'\"")
    if p in seen or p in initial_files or _INPUT_SEG_RE.search(p):
      continue
    ctx = instruction[max(0, m.start() - 120):m.start()]
    if "/output/" in p or "/submission/" in p or _DELIV_CTX_RE.search(ctx):
      seen.add(p)
      out.append(p)
  return out


async def solve(session: taskbridge.Session) -> str:
  """Orchestrates Preflight -> PE Worker -> Clean-Room Critic -> Fix Loop."""
  await session.log(
      f"pe-verify-opt start: model={MODEL} effort={EFFORT} "
      f"flags(preflight={int(ENABLE_PREFLIGHT)}, vision={int(ENABLE_VISION)}, "
      f"pe_wf={int(ENABLE_PE_WORKFLOW)}, critic={int(ENABLE_CRITIC)}x{MAX_CRITIC_ROUNDS})"
  )
  mcp_map, mcp_tool_defs, mcp_note = await connect_mcp(session)

  manifest = ""
  if ENABLE_PREFLIGHT:
    manifest = await preflight.run_preflight(session, mcp_map)
    await session.log(f"preflight manifest collected ({len(manifest)} chars)")

  left = session.time_left()
  base_margin = (
      FINISH_MARGIN_SEC
      if left is None
      else min(FINISH_MARGIN_SEC, max(left, 0.0) / 4.0)
  )
  minutes = int(left / 60) if left else "unlimited"

  if ENABLE_PE_WORKFLOW:
    worker_sys = prompts.PE_WORKER_SYSTEM.format(
        workdir=session.workdir,
        vision_tools=", and view_image (multimodal PNG/PDF/DXF drawing inspector with zoom crop)" if ENABLE_VISION else "",
        mcp=mcp_note,
        minutes=minutes,
    )
  else:
    worker_sys = prompts.BASELINE_SYSTEM.format(
        workdir=session.workdir,
        vision_note=" You also have `view_image` for PNG/PDF/DXF drawings." if ENABLE_VISION else "",
        mcp=mcp_note,
        minutes=minutes,
    )

  opening = session.instruction
  if manifest:
    opening = (
        f"{session.instruction}\n\n"
        f"--- PREFLIGHT WORKSPACE & TOOL MANIFEST (auto-collected, read-only) ---\n"
        f"{manifest}"
    )

  # Skip heavy Critic rounds on tiny smoke/MCP check tasks (< 900s limit or < 200 chars).
  run_critic = (
      ENABLE_CRITIC
      and MAX_CRITIC_ROUNDS > 0
      and len(session.instruction) >= 200
      and (left is None or left >= 900)
  )

  # Reserve 20% of task time (capped at 2400s) for Clean-Room Critic + Fix passes.
  worker_margin = (
      base_margin
      if (not run_critic or left is None)
      else max(base_margin, min(2400.0, left * 0.20))
  )

  initial_files = (
      await preflight.capture_file_state(session)
      if len(session.instruction) >= 200
      else {}
  )

  worker = RoleAgent(
      session=session,
      mcp_map=mcp_map,
      mcp_tools_defs=mcp_tool_defs,
      role="worker",
      system_prompt=worker_sys,
      read_only=False,
      allow_vision=ENABLE_VISION,
      max_turns=MAX_TURNS,
      update_final=True,
  )
  worker_failed_transient = False
  summary = ""
  try:
    summary = await worker.run_turn_loop(opening, stop_margin_sec=worker_margin)
  except (openai.APIError, StreamCut) as exc:
    if len(session.instruction) >= 200 and worker.turns >= 2:
      post_err = await preflight.capture_file_state(session)
      err_changed = [p for p, st in post_err.items() if initial_files.get(p) != st]
      if err_changed or worker.mcp_calls > 0:
        worker_failed_transient = True
        summary = session.final_message
        await session.log(
            f"worker stopped on transient API error ({str(exc)[:180]}) after"
            f" {worker.turns} turns; preserving {len(err_changed)} modified file(s)"
        )
      else:
        raise
    else:
      raise

  # Deterministic deliverable-existence & path-mismatch guard: catches both
  # premature zero-file stops AND relative-path mistakes (e.g., writing
  # /filesystem/output/submission.zip instead of /filesystem/<task>/output/submission.zip).
  changed_files: list[str] = []
  expected_targets = (
      _expected_deliverable_paths(session.instruction, initial_files)
      if len(session.instruction) >= 200
      else []
  )
  missing_targets: list[str] = []
  if len(session.instruction) >= 200 and not worker.quota_exhausted and not worker_failed_transient:
    post_files = await preflight.capture_file_state(session)
    changed_files = sorted(
        p for p, st in post_files.items() if initial_files.get(p) != st
    )
    missing_targets = await preflight.check_missing_paths(session, expected_targets)
    if (not changed_files and worker.mcp_calls == 0) or missing_targets:
      rem_guard = session.time_left()
      if rem_guard is None or rem_guard > base_margin + 120:
        if missing_targets:
          await session.log(
              f"deliverable-path guard triggered: missing {missing_targets};"
              f" worker modified {len(changed_files)} other file(s); resuming worker"
          )
          wrote_hint = (
              "\nFiles you actually created/modified:\n"
              + "\n".join(f"  - {p}" for p in changed_files[:20])
              if changed_files
              else "\nZero files were created or modified on disk."
          )
          guard_msg = (
              "CRITICAL DELIVERABLE PATH MISMATCH: The following required"
              " deliverable path(s) DO NOT EXIST (or are empty) on disk:\n"
              + "\n".join(f"  - {p}" for p in missing_targets)
              + wrote_hint
              + "\nYou likely used a relative path from workdir instead of the"
              " exact absolute path required. Generate/copy and verify the"
              " complete required deliverable(s) at the EXACT target path(s)"
              " above right now, then output your concise closing summary."
          )
        else:
          await session.log(
              "zero-deliverable guard triggered (0 files modified, 0 MCP calls); resuming worker"
          )
          guard_msg = (
              "CRITICAL DELIVERABLE CHECK: Zero files were created or modified on disk"
              " yet and zero MCP actions were performed. Do NOT stop with a status note"
              " — build and execute your SSOT script now to write the complete required"
              " deliverable(s) at the exact path(s) requested, verify them on disk,"
              " and then output your final engineering summary."
          )
        worker.max_turns = max(worker.max_turns, worker.turns + 15)
        try:
          summary = await worker.run_turn_loop(guard_msg, stop_margin_sec=worker_margin)
        except (QuotaExhausted, openai.APIError, StreamCut) as exc:
          worker_failed_transient = True
          await session.log(f"deliverable recovery stopped ({str(exc)[:160]})")
        post_files = await preflight.capture_file_state(session)
        changed_files = sorted(
            p for p, st in post_files.items() if initial_files.get(p) != st
        )
        missing_targets = await preflight.check_missing_paths(session, expected_targets)

  critic_rounds_done = 0
  if run_critic and not worker.quota_exhausted and not worker_failed_transient:
    critic_sys = prompts.PE_CRITIC_SYSTEM.format(
        workdir=session.workdir,
        vision_note=" Use `view_image` to inspect source drawings and rendered PDFs/plots." if ENABLE_VISION else "",
        mcp=mcp_note,
    )
    for rnd in range(1, MAX_CRITIC_ROUNDS + 1):
      rem = session.time_left()
      if rem is not None and rem < base_margin + 240:
        await session.log(f"critic round {rnd} skipped: only {rem:.0f}s remaining")
        break
      critic_rounds_done = rnd
      disk_snap = await preflight.snapshot_deliverables(session)
      changed_block = (
          "\n".join(f"  {p}" for p in changed_files[:60])
          if changed_files
          else "  (NONE — zero workspace files modified!)"
      )
      missing_block = (
          "\n=== MISSING REQUIRED DELIVERABLE PATHS (AUTOMATIC FAIL IF STILL MISSING) ===\n"
          + "\n".join(f"  MISSING: {p}" for p in missing_targets)
          + "\n"
          if missing_targets
          else ""
      )
      critic_prompt = (
          f"=== TASK BRIEF ===\n{session.instruction}\n\n"
          f"=== WORKSPACE MANIFEST ===\n{manifest[:6000]}\n\n"
          f"=== FILES CREATED/MODIFIED BY WORKER ({len(changed_files)}) ===\n{changed_block}\n"
          f"{missing_block}\n"
          f"=== CURRENT FILES ON DISK ===\n{disk_snap}\n\n"
          f"=== WORKER CLOSING SUMMARY ===\n{summary[:8000]}\n\n"
          "Audit the deliverables on disk by executing /tmp/_pe_critic/audit.py"
          " against raw project inputs (exact required target paths, template"
          " fidelity, spatial partition, physics recomputation, superseding"
          " records, MCP state, and optimization headroom). Return VERDICT: PASS"
          " or VERDICT: FAIL with numbered defects."
      )
      critic_margin = (
          base_margin
          if rem is None
          else max(base_margin, rem * 0.50)
      )
      critic = RoleAgent(
          session=session,
          mcp_map=mcp_map,
          mcp_tools_defs=mcp_tool_defs,
          role=f"critic{rnd}",
          system_prompt=critic_sys,
          read_only=True,
          allow_vision=worker.vision_ok,
          max_turns=CRITIC_MAX_TURNS,
          update_final=False,
      )
      try:
        verdict = await critic.run_turn_loop(critic_prompt, stop_margin_sec=critic_margin)
      except (QuotaExhausted, openai.APIError, StreamCut) as exc:
        await session.log(
            f"critic round {rnd} stopped ({str(exc)[:180]}); preserving worker deliverables"
        )
        break
      await session.log(
          f"critic round {rnd} finished ({critic.turns} turns, {critic.images_viewed} imgs): "
          f"{verdict[:200].replace(chr(10), ' ')}"
      )
      if critic.quota_exhausted:
        break
      if missing_targets and (_critic_passed(verdict) or not verdict):
        await session.log(
            f"critic round {rnd}: overriding PASS because required path(s) missing: {missing_targets}"
        )
        verdict = (
            "VERDICT: FAIL\n1. [CRITICAL-G0] Required deliverable path(s) do NOT"
            " exist on disk: "
            + ", ".join(missing_targets)
            + ". Write and verify the complete deliverable(s) at the EXACT"
            " required path(s) immediately."
        )
      elif _critic_passed(verdict):
        await session.log(f"critic round {rnd}: PASS")
        break
      if not verdict:
        if changed_files or worker.mcp_calls > 0:
          break
        verdict = (
            "VERDICT: FAIL\n1. [CRITICAL-G0] Zero deliverable files were created"
            " or modified on disk. Create and verify all required deliverables at"
            " the exact target paths immediately."
        )

      # Feed concrete defects back into Worker for targeted fix in place.
      rem2 = session.time_left()
      if rem2 is not None and rem2 < base_margin + 120:
        await session.log(f"worker fix round {rnd} skipped: only {rem2:.0f}s remaining")
        break
      worker.max_turns = worker.turns + max(25, MAX_TURNS // 3)
      fix_margin = (
          base_margin
          if rnd == MAX_CRITIC_ROUNDS or rem2 is None
          else max(base_margin, min(1200.0, rem2 * 0.35))
      )
      try:
        summary = await worker.run_turn_loop(
            prompts.WORKER_FIX_PROMPT.format(defects=verdict),
            stop_margin_sec=fix_margin,
        )
      except (QuotaExhausted, openai.APIError, StreamCut) as exc:
        await session.log(
            f"worker fix round {rnd} stopped ({str(exc)[:180]}); preserving deliverables"
        )
        break
      if worker.quota_exhausted:
        break
      post_fix = await preflight.capture_file_state(session)
      changed_files = sorted(
          p for p, st in post_fix.items() if initial_files.get(p) != st
      )
      missing_targets = await preflight.check_missing_paths(session, expected_targets)

  await session.log(
      f"pe-verify-opt done: worker_turns={worker.turns} "
      f"critic_rounds={critic_rounds_done} imgs={worker.images_viewed} "
      f"mcp_calls={worker.mcp_calls}"
  )
  return summary or session.final_message


if __name__ == "__main__":
  taskbridge.run(solve)
