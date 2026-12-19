"""Full-context, adaptive search and running-summary methods from the experiment.

The CLI selects an explicit method. The prompts are standalone release prompts;
the archived benchmark used its previously frozen research prompt set.
"""
from __future__ import annotations

import json
import math
import re
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .savant import SAVANT, estimate_tokens
from .instructions import (
    COMPACTION_JUDGE_USER_TEMPLATE_LOSSMAP, COMPACTION_JUDGE_USER_TEMPLATE_TRAIL,
    COMPACTION_SUMMARIZER_SYSTEM_PROMPT, COMPACTION_SUMMARIZER_USER_TEMPLATE,
    LOSSMAP_SYSTEM_PROMPT, LOSSMAP_USER_TEMPLATE,
    RETRIEVAL_JUDGE_USER_TEMPLATE_LOSSMAP, RETRIEVAL_JUDGE_USER_TEMPLATE_TRAIL,
    RETRIEVAL_PLANNER_SYSTEM_PROMPT, RETRIEVAL_PLANNER_USER_TEMPLATE,
    TRAIL_SYSTEM_PROMPT, TRAIL_TAXONOMY, TRAIL_USER_TEMPLATE,
)
from .render import RenderedTrace, TraceUnit
from .schema import (
    lossmap_response_schema, parse_strict_json, retrieval_query_schema,
    trail_response_schema, validate_lossmap_output, validate_trail_output,
)

WORD_RE = re.compile(r"[A-Za-z0-9_./:-]{2,}")
SYMBOL_RE = re.compile(
    r"(?:[A-Za-z0-9_-]+/[A-Za-z0-9_./-]+(?:\.[A-Za-z0-9]+)?)|"
    r"(?:[a-z]+_[a-z0-9_]+)|"
    r"(?:[A-Z][a-z]+[A-Z][A-Za-z0-9]*)|"
    r"(?:[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*)"
)

SEED_QUERY_TERMS = [
    "error exception traceback failed assertion timeout 404 429 500",
    "must not never modify constraint rule requirement policy",
    "summary handoff context compacted pytest skip assert",
]


def _tokenize(text: str) -> List[str]:
    return [tok.lower() for tok in WORD_RE.findall(text)]


def _extract_symbols(text: str) -> Set[str]:
    return {m.group(0).lower() for m in SYMBOL_RE.finditer(text)}


class TraceRetriever:
    """Pure-stdlib BM25 + symbol/keyword index over TraceUnits."""

    def __init__(self, units: Sequence[TraceUnit], *, k1: float = 1.5, b: float = 0.75):
        self.units = list(units)
        self.k1 = k1
        self.b = b
        self.doc_tfs: List[Counter[str]] = []
        self.doc_lens: List[int] = []
        self.df: Counter[str] = Counter()
        self.symbol_index: Dict[str, Set[int]] = defaultdict(set)

        for idx, unit in enumerate(self.units):
            toks = _tokenize(unit.body)
            tf = Counter(toks)
            self.doc_tfs.append(tf)
            self.doc_lens.append(len(toks))
            for term in tf:
                self.df[term] += 1
            for sym in _extract_symbols(unit.body):
                self.symbol_index[sym].add(idx)

        self.n_docs = len(self.units)
        self.avg_dl = (sum(self.doc_lens) / self.n_docs) if self.n_docs else 1.0

    def score_bm25(self, query: str) -> List[Tuple[int, float]]:
        q_terms = _tokenize(query)
        if not q_terms or not self.n_docs:
            return []
        scores: Dict[int, float] = defaultdict(float)
        for term in set(q_terms):
            df = self.df.get(term, 0)
            if df == 0:
                continue
            idf = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))
            for idx, tf_map in enumerate(self.doc_tfs):
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                dl = self.doc_lens[idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / max(1.0, self.avg_dl)))
                scores[idx] += idf * ((tf * (self.k1 + 1.0)) / max(1e-9, denom))
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))

    def lookup_symbols(self, symbols: Sequence[str]) -> List[int]:
        hits: Counter[int] = Counter()
        for raw in symbols:
            needle = raw.strip().lower()
            if not needle:
                continue
            if needle in self.symbol_index:
                for idx in self.symbol_index[needle]:
                    hits[idx] += 3
            else:
                for sym, idxs in self.symbol_index.items():
                    if needle in sym or sym in needle:
                        for idx in idxs:
                            hits[idx] += 1
        return [idx for idx, _ in hits.most_common()]

    def search(
        self,
        queries: Sequence[str],
        symbols: Sequence[str] = (),
        *,
        exclude: Set[int] = frozenset(),
        top_k: int = 10,
    ) -> List[int]:
        combined: Dict[int, float] = defaultdict(float)
        for q in queries:
            for idx, sc in self.score_bm25(q)[: top_k * 2]:
                combined[idx] += sc
        for rank, idx in enumerate(self.lookup_symbols(symbols)[: top_k * 2]):
            combined[idx] += 5.0 / (1.0 + 0.25 * rank)
        ordered = [idx for idx, _ in sorted(combined.items(), key=lambda x: (-x[1], x[0])) if idx not in exclude]
        return ordered[:top_k]


def _pack_units_within_budget(
    units: Sequence[TraceUnit],
    indices: Sequence[int],
    *,
    max_tokens: int,
) -> Tuple[List[int], str]:
    """Select units in order (truncating individual giant units if needed) within max_tokens."""
    chosen: List[int] = []
    blocks: List[str] = []
    used = 0
    seen: Set[int] = set()
    # Keep deterministic chronological order among selected indices, while prioritizing earlier indices if budget tight.
    selected_indices: List[int] = []
    for idx in indices:
        if idx < 0 or idx >= len(units) or idx in seen:
            continue
        seen.add(idx)
        u = units[idx]
        if used + u.estimated_tokens <= max_tokens:
            selected_indices.append(idx)
            used += u.estimated_tokens
        elif not selected_indices and max_tokens > 200:
            # Always include at least a head+tail excerpt of the first prioritized unit if it alone exceeds budget
            selected_indices.append(idx)
            used = max_tokens
            break

    selected_indices.sort()
    remaining_budget = max_tokens
    for idx in selected_indices:
        u = units[idx]
        txt = u.body
        if estimate_tokens(txt) > remaining_budget:
            max_chars = max(400, int(remaining_budget * 2.8))
            half = max_chars // 2
            txt = txt[:half] + "\n... [unit excerpted to fit 60K retrieval budget] ...\n" + txt[-half:]
        blocks.append(txt)
        chosen.append(idx)
        remaining_budget = max(0, remaining_budget - estimate_tokens(txt))
    return chosen, "\n".join(blocks)


def _usage_from_response(resp: Dict[str, Any]) -> Dict[str, int]:
    usage = (resp.get("raw") or {}).get("usage") or {}
    pt = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0)
    ct = int(usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0)
    details = usage.get("prompt_tokens_details") or {}
    cached = int(details.get("cached_tokens", 0) or 0)
    return {"prompt_tokens": pt, "completion_tokens": ct, "cached_tokens": cached}


def _aggregate_calls(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "call_count": len(calls),
        "prompt_tokens": sum(c["usage"]["prompt_tokens"] for c in calls),
        "completion_tokens": sum(c["usage"]["completion_tokens"] for c in calls),
        "cached_tokens": sum(c["usage"]["cached_tokens"] for c in calls),
        "elapsed_seconds": round(sum(c["elapsed_seconds"] for c in calls), 3),
        "calls": calls,
    }


def _validate_by_mode(
    mode: str,
    parsed: Optional[Dict[str, Any]],
    trace: RenderedTrace,
) -> Tuple[bool, List[str], Dict[str, Any]]:
    if parsed is None:
        return False, ["no parsed JSON output"], {}
    if mode == "trail":
        return validate_trail_output(parsed, valid_span_ids=set(trace.span_ids))
    return validate_lossmap_output(parsed, max_step_index=max(0, len(trace.units) - 1))


def _format_arm_result(
    *,
    arm: str,
    mode: str,
    trace: RenderedTrace,
    raw_content: Optional[str],
    calls: List[Dict[str, Any]],
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    parsed, parse_problems = parse_strict_json(raw_content)
    if parse_problems:
        is_valid, problems, diagnostics = False, parse_problems, {}
    else:
        is_valid, problems, diagnostics = _validate_by_mode(mode, parsed, trace)
    return {
        "arm": arm,
        "mode": mode,
        "trace_id": trace.trace_id,
        "status": "ok" if is_valid else "invalid_output",
        "schema_valid": is_valid,
        "validation_problems": problems,
        "diagnostics": diagnostics,
        "output": parsed,
        "raw_content": raw_content,
        "telemetry": _aggregate_calls(calls),
        "extra": extra or {},
    }


def run_arm_a_full(
    client: Any,
    trace: RenderedTrace,
    *,
    mode: str,
    model: str = SAVANT,
    reasoning_effort: str = "medium",
    max_tokens: int = 32_000,
    label_prefix: str = "armA",
    cache_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Arm A: single full-context Savant streaming call with the complete rendered trace."""
    if mode == "trail":
        sys_prompt = TRAIL_SYSTEM_PROMPT
        user_prompt = TRAIL_USER_TEMPLATE.format(taxonomy=TRAIL_TAXONOMY, trace_text=trace.text)
        schema = trail_response_schema()
    else:
        sys_prompt = LOSSMAP_SYSTEM_PROMPT
        user_prompt = LOSSMAP_USER_TEMPLATE.format(trace_text=trace.text)
        schema = lossmap_response_schema()

    t0 = time.time()
    resp = client.chat(
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        label=f"{label_prefix}:{trace.trace_id}",
        model=model,
        reasoning_effort=reasoning_effort,
        max_tokens=max_tokens,
        response_schema=schema,
        prompt_cache_key=cache_key or f"lossmap-{mode}-{trace.trace_id}",
        stream=True,
    )
    elapsed = time.time() - t0
    calls = [
        {
            "stage": "full_judge",
            "label": f"{label_prefix}:{trace.trace_id}",
            "elapsed_seconds": round(elapsed, 3),
            "usage": _usage_from_response(resp),
            "finish_reason": ((resp.get("raw") or {}).get("choices") or [{}])[0].get("finish_reason"),
        }
    ]
    return _format_arm_result(
        arm="A",
        mode=mode,
        trace=trace,
        raw_content=resp.get("content"),
        calls=calls,
    )


def run_arm_b_retrieval(
    client: Any,
    trace: RenderedTrace,
    *,
    mode: str,
    model: str = SAVANT,
    reasoning_effort: str = "low",
    max_rounds: int = 5,
    max_tokens_per_round: int = 60_000,
    max_tokens: int = 16_000,
    label_prefix: str = "armB",
) -> Dict[str, Any]:
    """Arm B: iterative BM25 + symbol retrieval, <=5 rounds, <=60K tokens per round."""
    retriever = TraceRetriever(trace.units)
    n_units = len(trace.units)
    # Prompt overhead reserve so total prompt + excerpts stays <= max_tokens_per_round
    excerpt_budget = max(4_000, max_tokens_per_round - 4_000)

    # Round 1 seed: initial context (unit 0..1), tail/symptom (last 2 units), and BM25 error/rule hits
    seed_indices: List[int] = []
    for idx in (0, 1, n_units - 2, n_units - 1):
        if 0 <= idx < n_units and idx not in seed_indices:
            seed_indices.append(idx)
    for hit in retriever.search(SEED_QUERY_TERMS, top_k=12):
        if hit not in seed_indices:
            seed_indices.append(hit)

    inspected: List[int] = list(seed_indices)
    seen: Set[int] = set(inspected)
    calls: List[Dict[str, Any]] = []
    search_rounds = max(1, min(max_rounds, 5) - 1)  # reserve final round for judgment
    round_trace: List[Dict[str, Any]] = []

    for r in range(1, search_rounds + 1):
        packed_ids, excerpts = _pack_units_within_budget(trace.units, inspected, max_tokens=excerpt_budget)
        user_msg = RETRIEVAL_PLANNER_USER_TEMPLATE.format(
            task_mode=mode,
            total_units=n_units,
            max_index=max(0, n_units - 1),
            total_tokens=trace.estimated_tokens,
            round_num=r,
            max_rounds=search_rounds,
            seen_indices=sorted(packed_ids)[:60],
            excerpts_text=excerpts,
        )
        t0 = time.time()
        resp = client.chat(
            [
                {"role": "system", "content": RETRIEVAL_PLANNER_SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            label=f"{label_prefix}:{trace.trace_id}:r{r}",
            model=model,
            reasoning_effort="low",
            max_tokens=4_096,
            response_schema=retrieval_query_schema(),
            stream=True,
        )
        elapsed = time.time() - t0
        calls.append(
            {
                "stage": f"retrieval_round_{r}",
                "label": f"{label_prefix}:{trace.trace_id}:r{r}",
                "elapsed_seconds": round(elapsed, 3),
                "usage": _usage_from_response(resp),
                "finish_reason": ((resp.get("raw") or {}).get("choices") or [{}])[0].get("finish_reason"),
            }
        )
        plan, _ = parse_strict_json(resp.get("content"))
        if not plan:
            round_trace.append({"round": r, "parsed": False})
            break
        round_trace.append(
            {
                "round": r,
                "ready_to_judge": bool(plan.get("ready_to_judge")),
                "queries": plan.get("queries") or [],
                "symbols": plan.get("symbols") or [],
                "unit_indices": plan.get("unit_indices") or [],
            }
        )
        if plan.get("ready_to_judge"):
            break

        new_hits: List[int] = []
        for idx in plan.get("unit_indices") or []:
            if isinstance(idx, int) and 0 <= idx < n_units and idx not in seen:
                new_hits.append(idx)
        bm25_hits = retriever.search(
            [str(q) for q in (plan.get("queries") or [])[:4]],
            [str(s) for s in (plan.get("symbols") or [])[:4]],
            exclude=seen,
            top_k=8,
        )
        for h in bm25_hits:
            if h not in new_hits:
                new_hits.append(h)
        # Include ±1 immediate neighbors for top hits
        expanded: List[int] = []
        for h in new_hits[:6]:
            for nb in (h - 1, h, h + 1):
                if 0 <= nb < n_units and nb not in seen and nb not in expanded:
                    expanded.append(nb)
        if not expanded:
            break
        for idx in expanded:
            inspected.append(idx)
            seen.add(idx)

    # Final judgment round (strictly <= max_tokens_per_round)
    final_ids, final_excerpts = _pack_units_within_budget(trace.units, inspected, max_tokens=excerpt_budget)
    if mode == "trail":
        sys_prompt = TRAIL_SYSTEM_PROMPT
        judge_msg = RETRIEVAL_JUDGE_USER_TEMPLATE_TRAIL.format(
            taxonomy=TRAIL_TAXONOMY,
            total_units=n_units,
            retrieved_count=len(final_ids),
            rounds_used=len(round_trace) + 1,
            excerpts_text=final_excerpts,
        )
        schema = trail_response_schema()
    else:
        sys_prompt = LOSSMAP_SYSTEM_PROMPT
        judge_msg = RETRIEVAL_JUDGE_USER_TEMPLATE_LOSSMAP.format(
            total_units=n_units,
            retrieved_count=len(final_ids),
            rounds_used=len(round_trace) + 1,
            excerpts_text=final_excerpts,
        )
        schema = lossmap_response_schema()

    t0 = time.time()
    judge_resp = client.chat(
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": judge_msg},
        ],
        label=f"{label_prefix}:{trace.trace_id}:judge",
        model=model,
        reasoning_effort=reasoning_effort,
        max_tokens=max_tokens,
        response_schema=schema,
        stream=True,
    )
    elapsed = time.time() - t0
    calls.append(
        {
            "stage": "retrieval_judge",
            "label": f"{label_prefix}:{trace.trace_id}:judge",
            "elapsed_seconds": round(elapsed, 3),
            "usage": _usage_from_response(judge_resp),
            "finish_reason": ((judge_resp.get("raw") or {}).get("choices") or [{}])[0].get("finish_reason"),
        }
    )
    return _format_arm_result(
        arm="B",
        mode=mode,
        trace=trace,
        raw_content=judge_resp.get("content"),
        calls=calls,
        extra={
            "rounds_used": len(round_trace) + 1,
            "retrieved_unit_indices": final_ids,
            "retrieved_unit_count": len(final_ids),
            "total_unit_count": n_units,
            "max_tokens_per_round": max_tokens_per_round,
            "round_trace": round_trace,
        },
    )


def _chunk_units(units: Sequence[TraceUnit], *, chunk_tokens: int = 100_000) -> List[str]:
    chunks: List[str] = []
    cur_blocks: List[str] = []
    cur_tokens = 0
    for unit in units:
        if cur_blocks and cur_tokens + unit.estimated_tokens > chunk_tokens:
            chunks.append("\n".join(cur_blocks))
            cur_blocks = []
            cur_tokens = 0
        if unit.estimated_tokens > chunk_tokens * 1.5:
            # Split an unusually huge single span along line boundaries losslessly
            lines = unit.body.splitlines()
            buf: List[str] = []
            buf_tok = 0
            for ln in lines:
                ln_tok = estimate_tokens(ln)
                if buf and buf_tok + ln_tok > chunk_tokens:
                    chunks.append("\n".join(buf))
                    buf = []
                    buf_tok = 0
                buf.append(ln)
                buf_tok += ln_tok
            if buf:
                chunks.append("\n".join(buf))
        else:
            cur_blocks.append(unit.body)
            cur_tokens += unit.estimated_tokens
    if cur_blocks:
        chunks.append("\n".join(cur_blocks))
    return chunks or [""]


def run_arm_c_compacted(
    client: Any,
    trace: RenderedTrace,
    *,
    mode: str,
    model: str = SAVANT,
    chunk_tokens: int = 100_000,
    reasoning_effort: str = "low",
    max_tokens: int = 16_000,
    label_prefix: str = "armC",
) -> Dict[str, Any]:
    """Arm C: running summary in ~100K-token chunks (low reasoning), then judge from summary."""
    chunks = _chunk_units(trace.units, chunk_tokens=chunk_tokens)
    running_summary = "(empty — start of trace)"
    calls: List[Dict[str, Any]] = []

    for idx, chunk_text in enumerate(chunks, start=1):
        user_msg = COMPACTION_SUMMARIZER_USER_TEMPLATE.format(
            chunk_num=idx,
            total_chunks=len(chunks),
            task_mode=mode,
            previous_summary=running_summary,
            chunk_text=chunk_text,
        )
        t0 = time.time()
        resp = client.chat(
            [
                {"role": "system", "content": COMPACTION_SUMMARIZER_SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            label=f"{label_prefix}:{trace.trace_id}:chunk{idx}",
            model=model,
            reasoning_effort="low",
            max_tokens=8_000,
            stream=True,
        )
        elapsed = time.time() - t0
        calls.append(
            {
                "stage": f"compaction_chunk_{idx}",
                "label": f"{label_prefix}:{trace.trace_id}:chunk{idx}",
                "elapsed_seconds": round(elapsed, 3),
                "usage": _usage_from_response(resp),
                "finish_reason": ((resp.get("raw") or {}).get("choices") or [{}])[0].get("finish_reason"),
            }
        )
        summary_out = (resp.get("content") or "").strip()
        if summary_out:
            running_summary = summary_out

    if mode == "trail":
        sys_prompt = TRAIL_SYSTEM_PROMPT
        judge_msg = COMPACTION_JUDGE_USER_TEMPLATE_TRAIL.format(
            taxonomy=TRAIL_TAXONOMY,
            total_chunks=len(chunks),
            summary_text=running_summary,
        )
        schema = trail_response_schema()
    else:
        sys_prompt = LOSSMAP_SYSTEM_PROMPT
        judge_msg = COMPACTION_JUDGE_USER_TEMPLATE_LOSSMAP.format(
            total_chunks=len(chunks),
            summary_text=running_summary,
        )
        schema = lossmap_response_schema()

    t0 = time.time()
    judge_resp = client.chat(
        [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": judge_msg},
        ],
        label=f"{label_prefix}:{trace.trace_id}:judge",
        model=model,
        reasoning_effort=reasoning_effort,
        max_tokens=max_tokens,
        response_schema=schema,
        stream=True,
    )
    elapsed = time.time() - t0
    calls.append(
        {
            "stage": "compaction_judge",
            "label": f"{label_prefix}:{trace.trace_id}:judge",
            "elapsed_seconds": round(elapsed, 3),
            "usage": _usage_from_response(judge_resp),
            "finish_reason": ((judge_resp.get("raw") or {}).get("choices") or [{}])[0].get("finish_reason"),
        }
    )
    return _format_arm_result(
        arm="C",
        mode=mode,
        trace=trace,
        raw_content=judge_resp.get("content"),
        calls=calls,
        extra={
            "chunk_count": len(chunks),
            "chunk_tokens_target": chunk_tokens,
            "final_summary_tokens": estimate_tokens(running_summary),
        },
    )
