"""Lossless rendering of TRAIL OpenTelemetry traces and SWE-agent trajectories.

No sampling or dropping of spans/messages. Every TRAIL span_id is preserved in a
clear, machine-parseable header alongside line-numbered content.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .savant import estimate_tokens

ERROR_SIGNAL_RE = re.compile(
    r"\b("
    r"error|exception|traceback|failed|failure|assert(?:ion)?error|keyerror|typeerror|"
    r"valueerror|indexerror|attributeerror|timeout|timed out|404|401|403|429|500|502|503|"
    r"permission denied|not found|invalid|syntaxerror|fatal|nonzero exit|exit code [1-9]"
    r")\b",
    re.IGNORECASE,
)


@dataclass
class TraceUnit:
    """One atomic span (TRAIL) or step (SWE-agent / Tier 2) in a rendered trace."""

    index: int
    unit_id: str  # span_id for TRAIL, or step index string e.g. "0042" for SWE-agent
    header: str
    body: str
    start_line: int
    end_line: int
    estimated_tokens: int
    role: str = ""
    parent_id: str = ""
    depth: int = 0
    has_error_signal: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def render_block(self) -> str:
        return self.body


@dataclass
class RenderedTrace:
    """Complete line-numbered rendering of a trace plus per-unit index."""

    trace_id: str
    source: str  # "trail" | "swe_agent" | "planted"
    text: str
    units: List[TraceUnit]
    span_ids: List[str]
    estimated_tokens: int
    line_count: int
    metadata: Dict[str, Any] = field(default_factory=dict)

    def unit_by_id(self, unit_id: str) -> Optional[TraceUnit]:
        for unit in self.units:
            if unit.unit_id == unit_id:
                return unit
        return None


def _flatten_trail_spans(spans: List[Dict[str, Any]], depth: int = 0) -> List[Tuple[int, Dict[str, Any]]]:
    out: List[Tuple[int, Dict[str, Any]]] = []
    for span in spans:
        if not isinstance(span, dict):
            continue
        out.append((depth, span))
        children = span.get("child_spans") or []
        if isinstance(children, list) and children:
            out.extend(_flatten_trail_spans(children, depth + 1))
    return out


def _stringify_value(val: Any) -> str:
    if isinstance(val, str):
        return val
    return json.dumps(val, ensure_ascii=False, sort_keys=True)


def _format_numbered_lines(raw_lines: List[str], start_line: int) -> Tuple[str, int]:
    numbered = []
    line_no = start_line
    for line in raw_lines:
        numbered.append(f"L{line_no:06d} {line}")
        line_no += 1
    return "\n".join(numbered), line_no - 1


def render_trail_data(data: Dict[str, Any], *, trace_id: Optional[str] = None) -> RenderedTrace:
    """Losslessly render a TRAIL OpenTelemetry JSON dict into line-numbered span text."""
    tid = str(trace_id or data.get("trace_id") or "unknown")
    flat = _flatten_trail_spans(data.get("spans") or [])

    units: List[TraceUnit] = []
    span_ids: List[str] = []
    blocks: List[str] = []
    cur_line = 1

    header_block, end_header = _format_numbered_lines(
        [f"=== TRACE trace_id={tid} | source=trail | total_spans={len(flat)} ==="],
        cur_line,
    )
    blocks.append(header_block)
    cur_line = end_header + 1

    for idx, (depth, span) in enumerate(flat):
        sid = str(span.get("span_id") or f"span_{idx:04d}")
        parent = str(span.get("parent_span_id") or "root")
        span_name = str(span.get("span_name") or "")
        span_kind = str(span.get("span_kind") or "")
        status_code = str(span.get("status_code") or "")
        status_msg = str(span.get("status_message") or "")
        timestamp = str(span.get("timestamp") or "")
        service = str(span.get("service_name") or "")
        duration = span.get("duration")

        span_ids.append(sid)
        header = (
            f"=== SPAN {idx:04d} | span_id={sid} | parent={parent} | depth={depth} "
            f"| name={span_name} | kind={span_kind} | status={status_code} | ts={timestamp} ==="
        )
        raw_lines: List[str] = [header]
        if service or duration is not None or status_msg:
            meta_parts = []
            if service:
                meta_parts.append(f"service={service}")
            if duration is not None:
                meta_parts.append(f"duration={duration}")
            if status_msg:
                meta_parts.append(f"status_message={status_msg}")
            raw_lines.append("meta: " + " | ".join(meta_parts))

        attrs = span.get("span_attributes")
        if isinstance(attrs, dict) and attrs:
            for key in sorted(attrs.keys()):
                val_str = _stringify_value(attrs[key])
                val_lines = val_str.splitlines() or [""]
                raw_lines.append(f"attr.{key}: {val_lines[0]}")
                for cont in val_lines[1:]:
                    raw_lines.append(f"  {cont}")

        events = span.get("events")
        if isinstance(events, list) and events:
            for e_idx, ev in enumerate(events):
                ev_str = _stringify_value(ev)
                for l_idx, ev_line in enumerate(ev_str.splitlines() or [""]):
                    prefix = f"event[{e_idx}]: " if l_idx == 0 else "  "
                    raw_lines.append(f"{prefix}{ev_line}")

        logs = span.get("logs")
        if isinstance(logs, list) and logs:
            for l_idx, lg in enumerate(logs):
                lg_str = _stringify_value(lg)
                for s_idx, lg_line in enumerate(lg_str.splitlines() or [""]):
                    prefix = f"log[{l_idx}]: " if s_idx == 0 else "  "
                    raw_lines.append(f"{prefix}{lg_line}")

        links = span.get("links")
        if isinstance(links, list) and links:
            raw_lines.append(f"links: {_stringify_value(links)}")

        start_line = cur_line
        block_text, end_line = _format_numbered_lines(raw_lines, start_line)
        cur_line = end_line + 1

        has_err = (
            status_code.upper() in {"ERROR", "STATUS_CODE_ERROR"}
            or bool(status_msg.strip())
            or bool(ERROR_SIGNAL_RE.search(block_text))
        )
        units.append(
            TraceUnit(
                index=idx,
                unit_id=sid,
                header=header,
                body=block_text,
                start_line=start_line,
                end_line=end_line,
                estimated_tokens=estimate_tokens(block_text),
                role=span_name,
                parent_id=parent,
                depth=depth,
                has_error_signal=has_err,
                metadata={"status_code": status_code, "timestamp": timestamp},
            )
        )
        blocks.append(block_text)

    full_text = "\n".join(blocks) + "\n"
    return RenderedTrace(
        trace_id=tid,
        source="trail",
        text=full_text,
        units=units,
        span_ids=span_ids,
        estimated_tokens=estimate_tokens(full_text),
        line_count=cur_line - 1,
        metadata={"span_count": len(units)},
    )


def render_trail_file(path: Path) -> RenderedTrace:
    data = json.loads(path.read_text(encoding="utf-8"))
    return render_trail_data(data, trace_id=path.stem)


def render_swe_steps(
    steps: List[Dict[str, Any]],
    *,
    trace_id: str,
    source: str = "swe_agent",
    session_meta: Optional[Dict[str, Any]] = None,
) -> RenderedTrace:
    """Losslessly render SWE-agent messages or stitched Tier 2 workday steps."""
    units: List[TraceUnit] = []
    unit_ids: List[str] = []
    blocks: List[str] = []
    cur_line = 1

    meta_str = ""
    if session_meta:
        parts = [f"{k}={v}" for k, v in sorted(session_meta.items()) if k not in {"truth", "fault_type"}]
        if parts:
            meta_str = " | " + " | ".join(parts)

    top_header, end_top = _format_numbered_lines(
        [f"=== SESSION id={trace_id} | source={source} | total_steps={len(steps)}{meta_str} ==="],
        cur_line,
    )
    blocks.append(top_header)
    cur_line = end_top + 1

    for idx, step in enumerate(steps):
        role = str(step.get("role") or "unknown")
        task_id = str(step.get("task_id") or step.get("instance_id") or "")
        step_tag = f"STEP {idx:04d}"
        uid = str(idx)
        unit_ids.append(uid)

        header_parts = [f"=== {step_tag}", f"role={role}"]
        if task_id:
            header_parts.append(f"task={task_id}")
        header = " | ".join(header_parts) + " ==="

        content_parts: List[str] = [header]
        sys_prompt = step.get("system_prompt")
        if isinstance(sys_prompt, str) and sys_prompt.strip():
            for line in sys_prompt.splitlines():
                content_parts.append(line)
        text = step.get("text")
        if text is None:
            text = step.get("content")
        if isinstance(text, str) and text:
            for line in text.splitlines():
                content_parts.append(line)
        elif text is not None and not isinstance(text, str):
            for line in _stringify_value(text).splitlines():
                content_parts.append(line)

        start_line = cur_line
        block_text, end_line = _format_numbered_lines(content_parts, start_line)
        cur_line = end_line + 1

        has_err = bool(ERROR_SIGNAL_RE.search(block_text))
        units.append(
            TraceUnit(
                index=idx,
                unit_id=uid,
                header=header,
                body=block_text,
                start_line=start_line,
                end_line=end_line,
                estimated_tokens=estimate_tokens(block_text),
                role=role,
                has_error_signal=has_err,
                metadata={"task_id": task_id},
            )
        )
        blocks.append(block_text)

    full_text = "\n".join(blocks) + "\n"
    return RenderedTrace(
        trace_id=trace_id,
        source=source,
        text=full_text,
        units=units,
        span_ids=unit_ids,
        estimated_tokens=estimate_tokens(full_text),
        line_count=cur_line - 1,
        metadata={"step_count": len(units)},
    )


def load_and_render(path: Path, *, trace_id: Optional[str] = None) -> RenderedTrace:
    """Auto-detect TRAIL vs SWE-agent/planted JSON file and render losslessly."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "spans" in data:
        return render_trail_data(data, trace_id=trace_id or path.stem)
    if isinstance(data, dict) and "steps" in data:
        return render_swe_steps(
            data["steps"],
            trace_id=str(trace_id or data.get("run_id") or path.stem),
            source=str(data.get("source") or "planted"),
            session_meta=data.get("session_meta") or {},
        )
    if isinstance(data, dict) and "trajectory" in data:
        return render_swe_steps(
            data["trajectory"],
            trace_id=str(trace_id or data.get("instance_id") or path.stem),
            source="swe_agent",
            session_meta={"model": data.get("model_name", "")},
        )
    raise ValueError(f"Unrecognized trace JSON structure in {path}")
