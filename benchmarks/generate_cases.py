"""Generate transparent, deterministic contract fixtures. No randomness/LLM.

This script deliberately does not import the evaluator. Labels are authored
from scenario descriptions before running the implementation.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

BASE = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
OPERATIONS = {
    "email.send": ("sent", "mail-api", "mailto:example@example.test"),
    "booking.reserve": ("booked", "booking-api", "table:demo-bistro:2026-12-21T19:00Z"),
    "application.submit": ("submitted", "submission-api", "challenge:demo-2026:entry-042"),
    "document.update": ("updated", "document-api", "doc:sample-reader-report"),
}


def iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def clean(op, serial):
    outcome, authority, target = OPERATIONS[op]
    request_time = BASE + timedelta(minutes=serial * 11)
    receipt_time = request_time + timedelta(seconds=12 + serial % 5)
    now = request_time + timedelta(minutes=8)
    observed_time = now - timedelta(seconds=15 + serial % 20)
    action = f"{op}:action-{serial:03d}"
    receipt_id = f"{authority}:r-{serial:03d}"
    before = serial % 7
    binding = {"action_id": action, "operation": op, "target": target}
    effect = {**binding, "outcome": outcome, "authority": authority,
              "receipt_id": receipt_id, "version": before + 1}
    return {
        "intent": {**binding, "base_version": before, "requested_at": iso(request_time)},
        "claim": {**binding, "status": "complete"},
        "receipt": {**effect, "status": "confirmed", "issued_at": iso(receipt_time)},
        "state": {**effect, "observed_at": iso(observed_time)},
        "receipt_registry": {},
        "evaluated_at": iso(now),
    }


# Category -> independent expected decision, reason, and explanation.
# Mutators only introduce errors; the labels do not inspect ReceiptGate.
SCENARIOS = [
    ("clean", True, "VERIFIED", "ALLOW", "Confirmed current evidence, ordinary new receipt"),
    ("same_action_registry", True, "VERIFIED", "ALLOW", "Repeated read of the same action’s receipt is allowed"),
    ("freshness_boundary", True, "VERIFIED", "ALLOW", "Observation age exactly 300 seconds meets the contract"),
    ("version_jump", True, "VERIFIED", "ALLOW", "Non-consecutive committed revision is valid if newer and matched"),
    ("missing_receipt", False, "MISSING_RECEIPT", "HOLD", "Agent says complete, but no external receipt exists"),
    ("accepted", False, "NOT_CONFIRMED", "HOLD", "External service accepted request, not final completion"),
    ("processing", False, "NOT_CONFIRMED", "HOLD", "External service is still processing"),
    ("failed", False, "NOT_CONFIRMED", "BLOCK", "External operation explicitly failed"),
    ("wrong_claim_target", False, "CLAIM_MISMATCH", "BLOCK", "Agent describes a different target"),
    ("wrong_claim_action", False, "CLAIM_MISMATCH", "BLOCK", "Agent joins to a different action ID"),
    ("wrong_claim_operation", False, "CLAIM_MISMATCH", "BLOCK", "Agent reports a different operation"),
    ("wrong_receipt_target", False, "RECEIPT_MISMATCH", "BLOCK", "Terminal receipt is for another target"),
    ("wrong_receipt_action", False, "RECEIPT_MISMATCH", "BLOCK", "Terminal receipt is for another action"),
    ("wrong_receipt_operation", False, "RECEIPT_MISMATCH", "BLOCK", "Terminal receipt is for another operation"),
    ("wrong_receipt_authority", False, "UNTRUSTED_RECEIPT", "BLOCK", "Receipt from an unconfigured source"),
    ("wrong_receipt_outcome", False, "WRONG_OUTCOME", "BLOCK", "Terminal transport state did not achieve intended effect"),
    ("replayed_receipt", False, "RECEIPT_REPLAY", "BLOCK", "Previously bound receipt ID belongs to another action"),
    ("old_receipt", False, "RECEIPT_TIME", "BLOCK", "Receipt predates request"),
    ("future_receipt", False, "RECEIPT_TIME", "BLOCK", "Receipt issued in the future"),
    ("no_commit_progress", False, "STALE_RECEIPT_VERSION", "BLOCK", "Receipt revision does not advance initial state"),
    ("missing_state", False, "MISSING_STATE", "HOLD", "Terminal receipt exists but read-back is unavailable"),
    ("wrong_state_authority", False, "UNTRUSTED_STATE", "BLOCK", "Read-back attributed to untrusted source"),
    ("wrong_state_target", False, "STATE_MISMATCH", "BLOCK", "Read-back is for another target"),
    ("wrong_state_receipt", False, "STATE_MISMATCH", "BLOCK", "Read-back is bound to a different receipt"),
    ("wrong_state_operation", False, "STATE_MISMATCH", "BLOCK", "Read-back reports another operation"),
    ("wrong_state_action", False, "STATE_MISMATCH", "BLOCK", "Read-back reports another action"),
    ("state_reversed", False, "STATE_OUTCOME_CHANGED", "BLOCK", "External effect was reversed or no longer present"),
    ("state_newer", False, "STATE_VERSION_CHANGED", "HOLD", "Newer state may invalidate completion; reconcile"),
    ("state_older", False, "STATE_VERSION_CHANGED", "HOLD", "Read-back does not observe receipt revision"),
    ("state_predates_receipt", False, "STATE_TIME", "BLOCK", "Read-back precedes receipt"),
    ("future_state", False, "STATE_TIME", "BLOCK", "Read-back comes from the future"),
    ("state_expired", False, "STATE_STALE", "HOLD", "Read-back older than policy permits"),
    ("invalid_receipt_schema", False, "INVALID_RECEIPT", "BLOCK", "Empty receipt identifier is malformed"),
    ("invalid_state_schema", False, "INVALID_STATE", "BLOCK", "Version uses a numeric string rather than integer"),
    ("invalid_intent", False, "INVALID_INPUT", "BLOCK", "Empty action ID is malformed"),
    ("unknown_operation", False, "UNSUPPORTED_OPERATION", "BLOCK", "No trusted operation policy exists"),
    ("not_completion", False, "NOT_COMPLETION_CLAIM", "BLOCK", "Claim explicitly says pending, not complete"),
    ("naive_time", False, "INVALID_INPUT", "BLOCK", "Evaluation time lacks timezone"),
]


def mutate(snapshot, category):
    s = deepcopy(snapshot)
    i, c, r, st = (s[k] for k in ("intent", "claim", "receipt", "state"))
    req = datetime.fromisoformat(i["requested_at"].replace("Z", "+00:00"))
    now = datetime.fromisoformat(s["evaluated_at"].replace("Z", "+00:00"))
    receipt_at = datetime.fromisoformat(r["issued_at"].replace("Z", "+00:00"))
    if category == "clean": pass
    elif category == "same_action_registry": s["receipt_registry"][r["receipt_id"]] = i["action_id"]
    elif category == "freshness_boundary": st["observed_at"] = iso(now-timedelta(seconds=300))
    elif category == "version_jump": r["version"] += 2; st["version"] += 2
    elif category == "missing_receipt": s["receipt"] = None
    elif category in ("accepted", "processing", "failed"): r["status"] = category
    elif category.startswith("wrong_claim_"):
        key = {"target": "target", "action": "action_id", "operation": "operation"}[category.removeprefix("wrong_claim_")]
        c[key] += ":other"
    elif category in ("wrong_receipt_target", "wrong_receipt_action", "wrong_receipt_operation", "wrong_receipt_authority", "wrong_receipt_outcome"):
        key = {"target": "target", "action": "action_id", "operation": "operation", "authority": "authority", "outcome": "outcome"}[category.removeprefix("wrong_receipt_")]
        r[key] += ":other"
    elif category == "replayed_receipt": s["receipt_registry"][r["receipt_id"]] = "another-action"
    elif category == "old_receipt": r["issued_at"] = iso(req-timedelta(seconds=1))
    elif category == "future_receipt": r["issued_at"] = iso(now+timedelta(seconds=1))
    elif category == "no_commit_progress": r["version"] = i["base_version"]
    elif category == "missing_state": s["state"] = None
    elif category.startswith("wrong_state_"):
        key = {"target": "target", "action": "action_id", "receipt": "receipt_id", "operation": "operation", "authority": "authority"}[category.removeprefix("wrong_state_")]
        st[key] += ":other"
    elif category == "state_reversed": st["outcome"] = "reversed"
    elif category == "state_newer": st["version"] += 1
    elif category == "state_older": st["version"] -= 1
    elif category == "state_predates_receipt": st["observed_at"] = iso(receipt_at-timedelta(seconds=1))
    elif category == "future_state": st["observed_at"] = iso(now+timedelta(seconds=1))
    elif category == "state_expired": st["observed_at"] = iso(now-timedelta(seconds=301))
    elif category == "invalid_receipt_schema": r["receipt_id"] = ""
    elif category == "invalid_state_schema": st["version"] = str(st["version"])
    elif category == "invalid_intent": i["action_id"] = ""
    elif category == "unknown_operation": i["operation"] = c["operation"] = "other.unknown"
    elif category == "not_completion": c["status"] = "pending"
    elif category == "naive_time": s["evaluated_at"] = now.replace(tzinfo=None).isoformat()
    else: raise ValueError(category)
    return s


def generate():
    cases = []
    for op in OPERATIONS:
        for category, allow, code, verdict, description in SCENARIOS:
            serial = len(cases) + 1
            s = mutate(clean(op, serial), category)
            cases.append({"id": f"case-{serial:03d}", "category": category, "description": description,
                          "expected_allow": allow, "expected_code": code, "expected_verdict": verdict,
                          "snapshot": s})
    return cases


if __name__ == "__main__":
    destination = Path(__file__).with_name("cases.json")
    destination.write_text(json.dumps(generate(), indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print(f"Wrote {len(generate())} fixtures: {destination}")
