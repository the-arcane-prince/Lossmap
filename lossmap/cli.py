"""Command line interface. Local commands never initialize the network client."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .arms import run_arm_a_full, run_arm_b_retrieval, run_arm_c_compacted
from .example import toy_replay
from .render import load_and_render
from .savant import SavantClient, SavantError
from .schema import validate_lossmap_output, validate_trail_output
from .scoring import calculate_trail_pair_metrics, score_tier2_single


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _emit(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _mode(trace):
    return "trail" if trace.source == "trail" and trace.metadata.get("span_count") is not None else "lossmap"


def _validate(trace, obj):
    if _mode(trace) == "trail":
        return validate_trail_output(obj, valid_span_ids=set(trace.span_ids))
    return validate_lossmap_output(obj, max_step_index=len(trace.units)-1)


def main(argv=None):
    p = argparse.ArgumentParser(prog="lossmap", description="Find candidate loss points in long agent histories.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the deterministic miniature replay; offline")
    render = sub.add_parser("render", help="print the indexed, model-facing history; offline")
    render.add_argument("trace", type=Path)
    check = sub.add_parser("check", help="validate a prediction and its index ranges; offline")
    check.add_argument("trace", type=Path)
    check.add_argument("prediction", type=Path)
    score = sub.add_parser("score", help="score a prediction against your own local labels; offline")
    score.add_argument("trace", type=Path)
    score.add_argument("prediction", type=Path)
    score.add_argument("truth", type=Path)
    analyze = sub.add_parser("inspect", help="send a history to SubQ Savant; requires opt-in")
    analyze.add_argument("trace", type=Path)
    analyze.add_argument("--method", choices=("full","retrieval","summary"), default="full")
    analyze.add_argument("--effort", choices=("low","medium","high"), default="high")
    analyze.add_argument("--max-tokens", type=int, choices=range(1,65537), metavar="1..65536", default=65536)
    analyze.add_argument("--send-to-subq", action="store_true", help="authorize sending this history to SubQ")
    args = p.parse_args(argv)
    try:
        if args.cmd == "demo":
            _emit(toy_replay())
            return 0
        trace = load_and_render(args.trace)
        if not trace.units:
            raise ValueError("History has no steps or spans.")
        if args.cmd == "render":
            print(trace.text, end="")
            return 0
        if args.cmd in {"check", "score"}:
            result = _json(args.prediction)
            valid, problems, diagnostics = _validate(trace, result)
            if args.cmd == "check" or not valid:
                _emit({"valid":valid, "problems":problems, "diagnostics":diagnostics})
                return 0 if valid else 2
            labels = _json(args.truth)
            if _mode(trace) == "trail":
                scored = calculate_trail_pair_metrics(labels, result)
                _emit({k:scored[k] for k in ("location_accuracy","joint_accuracy")})
            else:
                _emit(score_tier2_single(labels, result))
            return 0
        if not args.send_to_subq:
            raise ValueError("No request sent. Review the indexed trace with 'render', then pass --send-to-subq.")
        method = {"full":run_arm_a_full, "retrieval":run_arm_b_retrieval, "summary":run_arm_c_compacted}[args.method]
        record = method(SavantClient(), trace, mode=_mode(trace), reasoning_effort=args.effort,
                        max_tokens=args.max_tokens)
        if not record["schema_valid"]:
            raise ValueError("Invalid model output: " + "; ".join(record["validation_problems"]))
        _emit(record["output"])
        return 0
    except (OSError, ValueError, SavantError, KeyError, TypeError) as exc:
        print("lossmap: " + str(exc), file=sys.stderr)
        return 2
