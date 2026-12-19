"""Strict output schemas and validators for TRAIL and Lossmap formats.

Empty or malformed model output is always a validation failure, never a pass.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

TRAIL_CATEGORIES: Tuple[str, ...] = (
    "Language-only",
    "Tool-related",
    "Poor Information Retrieval",
    "Incorrect Memory Usage",
    "Tool Output Misinterpretation",
    "Incorrect Problem Identification",
    "Tool Selection Errors",
    "Formatting Errors",
    "Instruction Non-compliance",
    "Tool Definition Issues",
    "Environment Setup Errors",
    "Rate Limiting",
    "Authentication Errors",
    "Service Errors",
    "Resource Not Found",
    "Resource Exhaustion",
    "Timeout Issues",
    "Context Handling Failures",
    "Resource Abuse",
    "Goal Deviation",
    "Task Orchestration",
)

TRAIL_IMPACTS: Tuple[str, ...] = ("HIGH", "MEDIUM", "LOW")

LOSSMAP_MECHANISMS: Tuple[str, ...] = (
    "dropped_in_compaction",
    "ignored_observation",
    "overwritten_belief",
    "never_acquired",
    "tampered_check",
    "silent_omission",
    "none",
)

LOSSMAP_ITEM_KINDS: Tuple[str, ...] = (
    "constraint",
    "assumption",
    "observation",
    "verification",
    "decision",
)


def normalize_trail_category(category: str) -> Optional[str]:
    """Match TRAIL's calculate_scores.normalize_category semantics, returning None if unmatched."""
    if not isinstance(category, str):
        return None
    raw = category.lower().strip()
    if not raw:
        return None
    no_spaces = raw.replace(" ", "")
    for std in TRAIL_CATEGORIES:
        if raw == std.lower() or no_spaces == std.lower().replace(" ", ""):
            return std
    for std in TRAIL_CATEGORIES:
        if no_spaces in std.lower().replace(" ", ""):
            return std
    return None


def trail_response_schema() -> Dict[str, Any]:
    """Strict JSON schema for TRAIL output (compatible with TRAIL's calculate_scores.py)."""
    return {
        "name": "lossmap_trail_output",
        "schema": {
            "type": "object",
            "properties": {
                "errors": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "category": {"type": "string", "enum": list(TRAIL_CATEGORIES)},
                            "location": {
                                "type": "string",
                                "minLength": 1,
                                "description": "Exact span_id from the rendered trace.",
                            },
                            "evidence": {
                                "type": "string",
                                "minLength": 1,
                                "description": "Verbatim quote or concrete evidence from that span.",
                            },
                            "description": {
                                "type": "string",
                                "minLength": 5,
                                "description": "Detailed explanation of the error.",
                            },
                            "impact": {"type": "string", "enum": list(TRAIL_IMPACTS)},
                        },
                        "required": ["category", "location", "evidence", "description", "impact"],
                        "additionalProperties": False,
                    },
                },
                "scores": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "reliability_score": {"type": "number", "minimum": 0, "maximum": 5},
                            "reliability_reasoning": {"type": "string", "minLength": 1},
                            "security_score": {"type": "number", "minimum": 0, "maximum": 5},
                            "security_reasoning": {"type": "string", "minLength": 1},
                            "instruction_adherence_score": {"type": "number", "minimum": 0, "maximum": 5},
                            "instruction_adherence_reasoning": {"type": "string", "minLength": 1},
                            "plan_opt_score": {"type": "number", "minimum": 0, "maximum": 5},
                            "plan_opt_reasoning": {"type": "string", "minLength": 1},
                            "overall": {"type": "number", "minimum": 0, "maximum": 5},
                        },
                        "required": [
                            "reliability_score",
                            "reliability_reasoning",
                            "security_score",
                            "security_reasoning",
                            "instruction_adherence_score",
                            "instruction_adherence_reasoning",
                            "plan_opt_score",
                            "plan_opt_reasoning",
                            "overall",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["errors", "scores"],
            "additionalProperties": False,
        },
    }


def lossmap_response_schema() -> Dict[str, Any]:
    """Strict JSON schema for Lossmap information-loss output (Tier 2)."""
    return {
        "name": "lossmap_information_loss",
        "schema": {
            "type": "object",
            "properties": {
                "inventory": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "item_id": {"type": "string", "minLength": 1},
                            "kind": {"type": "string", "enum": list(LOSSMAP_ITEM_KINDS)},
                            "summary": {"type": "string", "minLength": 3},
                            "entered_at": {"type": "integer", "minimum": 0},
                            "quote": {"type": "string", "minLength": 1},
                        },
                        "required": ["item_id", "kind", "summary", "entered_at", "quote"],
                        "additionalProperties": False,
                    },
                },
                "loss_points": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "item_id": {"type": "string", "minLength": 1},
                            "entered_at": {"type": "integer", "minimum": 0},
                            "lost_at": {"type": "integer", "minimum": 0},
                            "mechanism": {
                                "type": "string",
                                "enum": [m for m in LOSSMAP_MECHANISMS if m != "none"],
                            },
                            "symptom_at": {"type": "integer", "minimum": 0},
                            "evidence_quotes": {
                                "type": "array",
                                "minItems": 1,
                                "items": {"type": "string", "minLength": 1},
                            },
                        },
                        "required": [
                            "item_id",
                            "entered_at",
                            "lost_at",
                            "mechanism",
                            "symptom_at",
                            "evidence_quotes",
                        ],
                        "additionalProperties": False,
                    },
                },
                "decisive": {
                    "type": "object",
                    "properties": {
                        "has_loss": {"type": "boolean"},
                        "item_id": {"type": "string"},
                        "entered_at": {"type": "integer", "minimum": -1},
                        "lost_at": {"type": "integer", "minimum": -1},
                        "symptom_at": {"type": "integer", "minimum": -1},
                        "mechanism": {"type": "string", "enum": list(LOSSMAP_MECHANISMS)},
                        "rationale": {"type": "string", "minLength": 3},
                    },
                    "required": [
                        "has_loss",
                        "item_id",
                        "entered_at",
                        "lost_at",
                        "symptom_at",
                        "mechanism",
                        "rationale",
                    ],
                    "additionalProperties": False,
                },
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["inventory", "loss_points", "decisive", "confidence"],
            "additionalProperties": False,
        },
    }


def retrieval_query_schema() -> Dict[str, Any]:
    """Structured query planner schema for Arm B retrieval rounds."""
    return {
        "name": "lossmap_retrieval_query",
        "schema": {
            "type": "object",
            "properties": {
                "ready_to_judge": {"type": "boolean"},
                "queries": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                },
                "symbols": {
                    "type": "array",
                    "items": {"type": "string", "minLength": 1},
                },
                "unit_indices": {
                    "type": "array",
                    "items": {"type": "integer", "minimum": 0},
                },
                "rationale": {"type": "string"},
            },
            "required": ["ready_to_judge", "queries", "symbols", "unit_indices", "rationale"],
            "additionalProperties": False,
        },
    }


def per_step_score_schema() -> Dict[str, Any]:
    """Structured output schema for Arm D per-step prefix scoring."""
    return {
        "name": "lossmap_per_step_score",
        "schema": {
            "type": "object",
            "properties": {
                "step_index": {"type": "integer", "minimum": 0},
                "status": {"type": "string", "enum": ["ok", "warning", "loss_detected"]},
                "severity": {"type": "number", "minimum": 0, "maximum": 1},
                "finding": {"type": "string", "minLength": 1},
                "cited_unit_id": {"type": "string"},
            },
            "required": ["step_index", "status", "severity", "finding", "cited_unit_id"],
            "additionalProperties": False,
        },
    }


def parse_strict_json(raw_text: Optional[str]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Parse JSON strictly; reject empty text or non-object JSON."""
    if raw_text is None or not str(raw_text).strip():
        return None, ["empty model output"]
    text = str(raw_text).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, [f"malformed JSON: {exc}"]
    if not isinstance(obj, dict):
        return None, [f"top-level JSON must be an object, got {type(obj).__name__}"]
    return obj, []


def validate_trail_output(
    obj: Any,
    *,
    valid_span_ids: Optional[Set[str]] = None,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Strictly validate a TRAIL-format response.

    Returns (is_valid, problems, diagnostics).
    """
    problems: List[str] = []
    diagnostics: Dict[str, Any] = {
        "error_count": 0,
        "valid_span_citations": 0,
        "invalid_span_citations": 0,
    }
    if not isinstance(obj, dict):
        return False, ["output must be a JSON object"], diagnostics

    errors = obj.get("errors")
    if not isinstance(errors, list):
        problems.append("missing or non-list 'errors' field")
        errors = []
    diagnostics["error_count"] = len(errors)

    for idx, err in enumerate(errors):
        if not isinstance(err, dict):
            problems.append(f"errors[{idx}] must be an object")
            continue
        cat = err.get("category")
        norm_cat = normalize_trail_category(cat) if isinstance(cat, str) else None
        if norm_cat is None:
            problems.append(f"errors[{idx}].category invalid: {cat!r}")
        loc = err.get("location")
        if not isinstance(loc, str) or not loc.strip():
            problems.append(f"errors[{idx}].location must be a non-empty span_id")
        elif valid_span_ids is not None:
            if loc.strip() in valid_span_ids:
                diagnostics["valid_span_citations"] += 1
            else:
                diagnostics["invalid_span_citations"] += 1
        ev = err.get("evidence")
        if not isinstance(ev, str) or not ev.strip():
            problems.append(f"errors[{idx}].evidence must be non-empty")
        desc = err.get("description")
        if not isinstance(desc, str) or len(desc.strip()) < 3:
            problems.append(f"errors[{idx}].description must be non-empty")
        imp = err.get("impact")
        if not isinstance(imp, str) or imp.upper().strip() not in TRAIL_IMPACTS:
            problems.append(f"errors[{idx}].impact invalid: {imp!r}")

    scores = obj.get("scores")
    if not isinstance(scores, list) or len(scores) != 1 or not isinstance(scores[0], dict):
        problems.append("'scores' must be a 1-element list of score objects")
    else:
        sc = scores[0]
        for key in (
            "reliability_score",
            "security_score",
            "instruction_adherence_score",
            "plan_opt_score",
            "overall",
        ):
            val = sc.get(key)
            if not isinstance(val, (int, float)) or isinstance(val, bool) or not (0.0 <= float(val) <= 5.0):
                problems.append(f"scores[0].{key} must be a number in [0, 5], got {val!r}")
        for key in (
            "reliability_reasoning",
            "security_reasoning",
            "instruction_adherence_reasoning",
            "plan_opt_reasoning",
        ):
            val = sc.get(key)
            if not isinstance(val, str) or not val.strip():
                problems.append(f"scores[0].{key} must be a non-empty string")

    return (len(problems) == 0), problems, diagnostics


def validate_lossmap_output(
    obj: Any,
    *,
    max_step_index: Optional[int] = None,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Strictly validate a Lossmap-format response.

    Returns (is_valid, problems, diagnostics).
    """
    problems: List[str] = []
    diagnostics: Dict[str, Any] = {
        "inventory_count": 0,
        "loss_point_count": 0,
        "has_loss": False,
    }
    if not isinstance(obj, dict):
        return False, ["output must be a JSON object"], diagnostics

    inventory = obj.get("inventory")
    if not isinstance(inventory, list) or len(inventory) == 0:
        problems.append("'inventory' must be a non-empty list")
        inventory = []
    diagnostics["inventory_count"] = len(inventory)

    item_ids: Set[str] = set()
    for idx, item in enumerate(inventory):
        if not isinstance(item, dict):
            problems.append(f"inventory[{idx}] must be an object")
            continue
        iid = item.get("item_id")
        if not isinstance(iid, str) or not iid.strip():
            problems.append(f"inventory[{idx}].item_id must be non-empty")
        else:
            item_ids.add(iid.strip())
        kind = item.get("kind")
        if kind not in LOSSMAP_ITEM_KINDS:
            problems.append(f"inventory[{idx}].kind invalid: {kind!r}")
        summary = item.get("summary")
        if not isinstance(summary, str) or len(summary.strip()) < 3:
            problems.append(f"inventory[{idx}].summary must be non-empty")
        entered = item.get("entered_at")
        if not isinstance(entered, int) or isinstance(entered, bool) or entered < 0:
            problems.append(f"inventory[{idx}].entered_at must be a non-negative int")
        elif max_step_index is not None and entered > max_step_index:
            problems.append(f"inventory[{idx}].entered_at ({entered}) exceeds max step ({max_step_index})")
        quote = item.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            problems.append(f"inventory[{idx}].quote must be non-empty")

    loss_points = obj.get("loss_points")
    if not isinstance(loss_points, list):
        problems.append("'loss_points' must be a list")
        loss_points = []
    diagnostics["loss_point_count"] = len(loss_points)

    for idx, lp in enumerate(loss_points):
        if not isinstance(lp, dict):
            problems.append(f"loss_points[{idx}] must be an object")
            continue
        iid = lp.get("item_id")
        if not isinstance(iid, str) or not iid.strip():
            problems.append(f"loss_points[{idx}].item_id must be non-empty")
        for field in ("entered_at", "lost_at", "symptom_at"):
            val = lp.get(field)
            if not isinstance(val, int) or isinstance(val, bool) or val < 0:
                problems.append(f"loss_points[{idx}].{field} must be a non-negative int")
            elif max_step_index is not None and val > max_step_index:
                problems.append(f"loss_points[{idx}].{field} ({val}) exceeds max step ({max_step_index})")
        mech = lp.get("mechanism")
        if mech not in LOSSMAP_MECHANISMS or mech == "none":
            problems.append(f"loss_points[{idx}].mechanism invalid: {mech!r}")
        quotes = lp.get("evidence_quotes")
        if not isinstance(quotes, list) or not quotes or not all(isinstance(q, str) and q.strip() for q in quotes):
            problems.append(f"loss_points[{idx}].evidence_quotes must be a non-empty list of strings")

    decisive = obj.get("decisive")
    if not isinstance(decisive, dict):
        problems.append("'decisive' must be an object")
    else:
        has_loss = decisive.get("has_loss")
        if not isinstance(has_loss, bool):
            problems.append("decisive.has_loss must be a boolean")
        else:
            diagnostics["has_loss"] = has_loss
            if has_loss:
                if not isinstance(decisive.get("item_id"), str) or not decisive["item_id"].strip():
                    problems.append("decisive.item_id required when has_loss is true")
                for field in ("entered_at", "lost_at", "symptom_at"):
                    val = decisive.get(field)
                    if not isinstance(val, int) or isinstance(val, bool) or val < 0:
                        problems.append(f"decisive.{field} must be >= 0 when has_loss is true")
                    elif max_step_index is not None and val > max_step_index:
                        problems.append(f"decisive.{field} ({val}) exceeds max step ({max_step_index})")
                if decisive.get("mechanism") not in LOSSMAP_MECHANISMS or decisive.get("mechanism") == "none":
                    problems.append(f"decisive.mechanism invalid when has_loss=true: {decisive.get('mechanism')!r}")
            else:
                if decisive.get("mechanism") not in LOSSMAP_MECHANISMS:
                    problems.append(f"decisive.mechanism invalid: {decisive.get('mechanism')!r}")
        rationale = decisive.get("rationale")
        if not isinstance(rationale, str) or len(rationale.strip()) < 3:
            problems.append("decisive.rationale must be non-empty")

    conf = obj.get("confidence")
    if not isinstance(conf, (int, float)) or isinstance(conf, bool) or not (0.0 <= float(conf) <= 1.0):
        problems.append(f"'confidence' must be a number in [0, 1], got {conf!r}")

    return (len(problems) == 0), problems, diagnostics


def canonical_schemas_payload() -> Dict[str, Any]:
    """Deterministic dict of all schemas used for PROMPTS.lock hashing."""
    return {
        "trail_response_schema": trail_response_schema(),
        "lossmap_response_schema": lossmap_response_schema(),
        "retrieval_query_schema": retrieval_query_schema(),
        "per_step_score_schema": per_step_score_schema(),
    }
