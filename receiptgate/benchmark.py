"""Reproducible synthetic benchmark, no live model or provider calls."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from .gate import evaluate, baseline

DATASET = Path(__file__).resolve().parents[1] / "benchmarks" / "cases.json"
METHODS = ("claim", "accepted", "confirmed", "lifecycle", "receiptgate")


def run_benchmark(dataset: Path | None = None) -> dict:
    path = dataset or DATASET
    raw = path.read_bytes()
    cases = json.loads(raw)
    if not isinstance(cases, list) or not cases:
        raise ValueError("Benchmark dataset must be a nonempty array")
    totals = {method: dict(tp=0, fp=0, tn=0, fn=0) for method in METHODS}
    groups = defaultdict(lambda: {"count": 0, "expected_allow": 0, "blocked": {m: 0 for m in METHODS}})
    reason_mismatches = []
    case_results = []
    ids = set()
    for case in cases:
        caseid = case["id"]
        if caseid in ids:
            raise ValueError(f"Duplicate case ID: {caseid}")
        ids.add(caseid)
        truth = case["expected_allow"]
        if type(truth) is not bool:
            raise ValueError("Expected label must be boolean")
        snapshot = case["snapshot"]
        group = groups[case["category"]]
        group["count"] += 1
        group["expected_allow"] += int(truth)
        decision = evaluate(snapshot)
        if decision.code != case["expected_code"] or decision.verdict != case["expected_verdict"]:
            reason_mismatches.append({"id": caseid, "expected": [case["expected_code"], case["expected_verdict"]], "actual": [decision.code, decision.verdict]})
        outcomes = {method: baseline(snapshot, method) for method in METHODS[:-1]}
        outcomes["receiptgate"] = decision.verdict == "ALLOW"
        for method, allowed in outcomes.items():
            key = "tp" if truth and allowed else "fn" if truth else "fp" if allowed else "tn"
            totals[method][key] += 1
            group["blocked"][method] += int(not allowed)
        case_results.append({"id": caseid, "category": case["category"], "expected_allow": truth,
                             "gate_code": decision.code, "gate_verdict": decision.verdict, "allowed": outcomes})
    summary = {}
    for method, vals in totals.items():
        positives, negatives = vals["tp"] + vals["fn"], vals["tn"] + vals["fp"]
        count = positives + negatives
        summary[method] = {**vals, "accuracy": (vals["tp"] + vals["tn"]) / count,
                           "false_allow_rate": vals["fp"] / negatives if negatives else None,
                           "false_deny_rate": vals["fn"] / positives if positives else None}
    return {"dataset": path.name, "sha256": sha256(raw).hexdigest(),
            "case_count": len(cases), "expected_allow": sum(c["expected_allow"] for c in cases),
            "expected_block": sum(not c["expected_allow"] for c in cases), "summary": summary,
            "by_category": dict(groups), "reason_mismatches": reason_mismatches,
            "cases": case_results}


def format_report(result: dict) -> str:
    lines = [f"ReceiptGate synthetic benchmark: {result['case_count']} cases",
             f"Labels: {result['expected_allow']} allow, {result['expected_block']} block",
             f"SHA256: {result['sha256']}", "",
             f"{'Method':<16}{'TP':>5}{'FP':>5}{'TN':>5}{'FN':>5}{'False allow':>14}{'False deny':>14}"]
    for method, m in result["summary"].items():
        fa = "N/A" if m["false_allow_rate"] is None else f"{m['false_allow_rate']:.1%}"
        fd = "N/A" if m["false_deny_rate"] is None else f"{m['false_deny_rate']:.1%}"
        lines.append(f"{method:<16}{m['tp']:>5}{m['fp']:>5}{m['tn']:>5}{m['fn']:>5}{fa:>14}{fd:>14}")
    lines.extend(["", f"Reason code mismatches: {len(result['reason_mismatches'])}",
                  "Synthetic, policy-aligned data. Not evidence of model or production performance."])
    return "\n".join(lines)
