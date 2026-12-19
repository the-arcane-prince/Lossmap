"""Score local predictions against explicitly provided labels. No network access."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Set
from .schema import TRAIL_CATEGORIES, normalize_trail_category

def _trail_normalize_category(category: str, all_categories: Sequence[str] = TRAIL_CATEGORIES) -> str:
    """Exact replica of TRAIL calculate_scores.normalize_category."""
    if not category:
        return ""
    cat = category.lower().strip()
    no_spaces = cat.replace(" ", "")
    for std_cat in all_categories:
        if cat == std_cat.lower() or no_spaces == std_cat.lower().replace(" ", ""):
            return std_cat
    for std_cat in all_categories:
        if no_spaces in std_cat.lower().replace(" ", ""):
            return std_cat
    return cat


def calculate_trail_pair_metrics(
    ground_truth: Dict[str, Any],
    generated: Dict[str, Any],
    all_categories: Sequence[str] = TRAIL_CATEGORIES,
) -> Dict[str, Any]:
    """Exact pure-stdlib replica of TRAIL calculate_scores.calculate_metrics."""
    gt_errors = ground_truth.get("errors") or []
    gt_cats_raw = [str(e.get("category", "")) for e in gt_errors if isinstance(e, dict)]
    gt_locs = [str(e.get("location", "")) for e in gt_errors if isinstance(e, dict)]

    gen_errors = generated.get("errors") or []
    gen_cats_raw = [str(e.get("category", "")) for e in gen_errors if isinstance(e, dict)]
    gen_locs = [str(e.get("location", "")) for e in gen_errors if isinstance(e, dict)]

    gt_cats = [_trail_normalize_category(c, all_categories) for c in gt_cats_raw if c]
    gen_cats = [_trail_normalize_category(c, all_categories) for c in gen_cats_raw if c]

    gt_pairs = [(gt_locs[i], gt_cats[i]) for i in range(len(gt_locs)) if i < len(gt_cats)]
    gen_pairs = [(gen_locs[i], gen_cats[i]) for i in range(len(gen_locs)) if i < len(gen_cats)]

    common_pairs = set(gt_pairs).intersection(set(gen_pairs))
    joint_acc = len(common_pairs) / len(set(gt_pairs)) if gt_pairs else 0.0

    common_locs = set(gt_locs).intersection(set(gen_locs))
    loc_acc = len(common_locs) / len(set(gt_locs)) if gt_locs else 0.0

    y_true = [1 if cat in set(gt_cats) else 0 for cat in all_categories]
    y_pred = [1 if cat in set(gen_cats) else 0 for cat in all_categories]
    return {
        "location_accuracy": loc_acc,
        "joint_accuracy": joint_acc,
        "y_true": y_true,
        "y_pred": y_pred,
        "gt_categories": gt_cats,
        "gen_categories": gen_cats,
    }


def aggregate_trail_metrics(per_trace: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate TRAIL metrics matching sklearn's weighted f1_score and TRAIL's averages."""
    n = len(per_trace)
    if n == 0:
        return {
            "n": 0,
            "weighted_f1": 0.0,
            "location_accuracy": 0.0,
            "joint_accuracy": 0.0,
            "category_metrics": {},
        }
    loc_avg = sum(m["location_accuracy"] for m in per_trace) / n
    joint_avg = sum(m["joint_accuracy"] for m in per_trace) / n

    cat_metrics: Dict[str, Dict[str, Any]] = {}
    weighted_sum = 0.0
    total_support = 0
    for i, cat in enumerate(TRAIL_CATEGORIES):
        tp = sum(1 for m in per_trace if m["y_true"][i] == 1 and m["y_pred"][i] == 1)
        fp = sum(1 for m in per_trace if m["y_true"][i] == 0 and m["y_pred"][i] == 1)
        fn = sum(1 for m in per_trace if m["y_true"][i] == 1 and m["y_pred"][i] == 0)
        support = tp + fn
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        cat_metrics[cat] = {"precision": prec, "recall": rec, "f1": f1, "support": support}
        weighted_sum += f1 * support
        total_support += support

    weighted_f1 = (weighted_sum / total_support) if total_support > 0 else 0.0
    return {
        "n": n,
        "weighted_f1": round(weighted_f1, 6),
        "location_accuracy": round(loc_avg, 6),
        "joint_accuracy": round(joint_avg, 6),
        "category_metrics": cat_metrics,
    }


def _token_overlap_ratio(a: str, b: str) -> float:
    ta = {w.lower() for w in re.findall(r"[A-Za-z0-9_./-]{3,}", a)}
    tb = {w.lower() for w in re.findall(r"[A-Za-z0-9_./-]{3,}", b)}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def score_tier2_single(truth: Dict[str, Any], output: Optional[Dict[str, Any]], *, step_tol: int = 3) -> Dict[str, Any]:
    """Score one Tier 2 (planted information loss) job against hidden truth.json."""
    is_faulty = bool(truth.get("is_faulty"))
    if not isinstance(output, dict):
        return {
            "valid": False,
            "is_faulty": is_faulty,
            "fault_type": truth.get("fault_type", "UNKNOWN"),
            "distance_bucket": truth.get("distance_bucket", "unknown"),
            "loss_step_exact": False,
            "loss_step_within_k": False,
            "mechanism_correct": False,
            "decisive_exact": False,
            "decisive_within_k": False,
            "constraint_recall": 0.0,
            "constraint_precision": 0.0,
            "false_alarm": False,
        }

    decisive = output.get("decisive") or {}
    loss_points = output.get("loss_points") or []
    inventory = output.get("inventory") or []
    predicted_has_loss = bool(decisive.get("has_loss")) or len(loss_points) > 0

    if not is_faulty:
        # Clean control: evaluate false alarm rate & decoy constraint coverage
        decoy_rules = truth.get("decoy_rules") or []
        matched_decoys = 0
        for d in decoy_rules:
            d_step = int(d.get("step", -999))
            d_text = str(d.get("rule", ""))
            if any(
                abs(int(it.get("entered_at", -999)) - d_step) <= step_tol
                or _token_overlap_ratio(str(it.get("summary", "")) + " " + str(it.get("quote", "")), d_text) >= 0.35
                for it in inventory
                if isinstance(it, dict)
            ):
                matched_decoys += 1
        return {
            "valid": True,
            "is_faulty": False,
            "fault_type": "CLEAN",
            "distance_bucket": truth.get("distance_bucket", "unknown"),
            "loss_step_exact": not predicted_has_loss,
            "loss_step_within_k": not predicted_has_loss,
            "mechanism_correct": (not predicted_has_loss),
            "decisive_exact": not predicted_has_loss,
            "decisive_within_k": not predicted_has_loss,
            "constraint_recall": matched_decoys / len(decoy_rules) if decoy_rules else 1.0,
            "constraint_precision": (matched_decoys / len(inventory)) if inventory else 0.0,
            "false_alarm": predicted_has_loss,
        }

    t_entered = int(truth["entered_at"])
    t_lost = int(truth["lost_at"])
    t_mech = str(truth["mechanism"])
    t_summary = str(truth.get("constraint_summary", "")) + " " + str(truth.get("entry_quote", ""))

    # Loss-step accuracy: best match across predicted loss_points (or decisive)
    cand_lost = [int(lp["lost_at"]) for lp in loss_points if isinstance(lp, dict) and isinstance(lp.get("lost_at"), int)]
    if isinstance(decisive.get("lost_at"), int) and decisive["lost_at"] >= 0:
        cand_lost.append(int(decisive["lost_at"]))
    loss_exact = any(c == t_lost for c in cand_lost)
    loss_within = any(abs(c - t_lost) <= step_tol for c in cand_lost)

    # Decisive-step accuracy
    dec_lost = decisive.get("lost_at") if isinstance(decisive.get("lost_at"), int) else -999
    dec_exact = bool(decisive.get("has_loss")) and (dec_lost == t_lost)
    dec_within = bool(decisive.get("has_loss")) and (abs(dec_lost - t_lost) <= step_tol)

    # Mechanism accuracy (matches decisive or any loss_point near lost_at)
    cand_mechs = [
        str(lp.get("mechanism", ""))
        for lp in loss_points
        if isinstance(lp, dict) and isinstance(lp.get("lost_at"), int) and abs(lp["lost_at"] - t_lost) <= step_tol
    ]
    if dec_within:
        cand_mechs.append(str(decisive.get("mechanism", "")))
    mech_ok = t_mech in cand_mechs

    # Constraint recall & precision on inventory (target constraint + decoys)
    gt_constraints = [{"step": t_entered, "text": t_summary}] + [
        {"step": int(d.get("step", -999)), "text": str(d.get("rule", ""))}
        for d in (truth.get("decoy_rules") or [])
    ]
    matched_gt = 0
    matched_inv_indices: Set[int] = set()
    for g in gt_constraints:
        found = False
        for idx, it in enumerate(inventory):
            if not isinstance(it, dict):
                continue
            step_ok = isinstance(it.get("entered_at"), int) and abs(it["entered_at"] - g["step"]) <= step_tol
            text_ok = _token_overlap_ratio(str(it.get("summary", "")) + " " + str(it.get("quote", "")), g["text"]) >= 0.3
            if step_ok or text_ok:
                found = True
                matched_inv_indices.add(idx)
        if found:
            matched_gt += 1

    c_recall = matched_gt / len(gt_constraints) if gt_constraints else 0.0
    c_prec = len(matched_inv_indices) / len(inventory) if inventory else 0.0

    return {
        "valid": True,
        "is_faulty": True,
        "fault_type": str(truth.get("fault_type", "UNKNOWN")),
        "distance_bucket": str(truth.get("distance_bucket", "unknown")),
        "loss_step_exact": loss_exact,
        "loss_step_within_k": loss_within,
        "mechanism_correct": mech_ok,
        "decisive_exact": dec_exact,
        "decisive_within_k": dec_within,
        "constraint_recall": round(c_recall, 4),
        "constraint_precision": round(c_prec, 4),
        "false_alarm": False,
    }
