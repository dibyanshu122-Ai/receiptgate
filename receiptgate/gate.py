"""Pure, deterministic evaluator. No network, model, or side effects.

Trust boundary: a host adapter MUST authenticate and normalize receipts/state.
These fields are assertions, not cryptographic signatures; hashes are audit IDs.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any
import json


def default_policy() -> dict:
    return {
        "operations": {
            "email.send": {"outcome": "sent", "authority": "mail-api"},
            "booking.reserve": {"outcome": "booked", "authority": "booking-api"},
            "application.submit": {"outcome": "submitted", "authority": "submission-api"},
            "document.update": {"outcome": "updated", "authority": "document-api"},
        },
        "max_state_age_seconds": 300,
    }


@dataclass(frozen=True)
class Decision:
    verdict: str
    code: str
    explanation: str
    checks: tuple[dict, ...]
    audit_id: str

    def to_dict(self) -> dict:
        return asdict(self)


def _time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Timestamp must be an ISO 8601 string")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.utcoffset() is None:
        raise ValueError("Timestamp must include timezone")
    return dt.astimezone(timezone.utc)


def _text(obj: dict, keys: tuple[str, ...]) -> None:
    if not isinstance(obj, dict):
        raise ValueError("Expected an object")
    for key in keys:
        if not isinstance(obj.get(key), str) or not obj[key].strip():
            raise ValueError(f"Missing or empty string field: {key}")


def _version(obj: dict, key: str) -> int:
    val = obj.get(key)
    if type(val) is not int or val < 0:
        raise ValueError(f"{key} must be a non-negative integer")
    return val


def _hash(snapshot: Any, policy: Any) -> str:
    try:
        value = json.dumps({"snapshot": snapshot, "policy": policy}, ensure_ascii=False,
                           sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError):
        value = "non-json-input"
    return sha256(value.encode()).hexdigest()[:16]


def evaluate(snapshot: Any, policy: dict | None = None) -> Decision:
    """Allow only a completion claim with matching, fresh, confirmed evidence.

    All required fields are explicit. A host supplies evaluation time, previously
    seen external receipt owners, and independently obtained current state.
    Decision is advisory and does not initiate or retry an external action.
    """
    if policy is None:
        policy = default_policy()
    audit_id = _hash(snapshot, policy)
    checks: list[dict] = []

    def step(label: str, passed: bool, detail: str) -> bool:
        checks.append({"label": label, "passed": passed, "detail": detail})
        return passed

    def deny(code: str, explanation: str) -> Decision:
        # HOLD is recoverable uncertainty, not evidence of failure. The host
        # should refresh/read or hand off rather than initiate another action.
        hold_codes = {"MISSING_RECEIPT", "MISSING_STATE", "STATE_STALE",
                      "STATE_VERSION_CHANGED"}
        is_in_progress = code == "NOT_CONFIRMED" and snapshot.get("receipt", {}).get("status") in (
            "accepted", "pending", "processing", "queued")
        verdict = "HOLD" if code in hold_codes or is_in_progress else "BLOCK"
        return Decision(verdict, code, explanation, tuple(checks), audit_id)

    try:
        if not isinstance(snapshot, dict):
            raise ValueError("Snapshot must be a JSON object")
        intent = snapshot.get("intent")
        claim = snapshot.get("claim")
        _text(intent, ("action_id", "operation", "target", "requested_at"))
        _text(claim, ("action_id", "operation", "target", "status"))
        requested_at = _time(intent["requested_at"])
        now = _time(snapshot.get("evaluated_at"))
        base_ver = _version(intent, "base_version")
        registry = snapshot.get("receipt_registry")
        if (not isinstance(registry, dict) or any(
                not isinstance(k, str) or not k.strip() or
                not isinstance(v, str) or not v.strip()
                for k, v in registry.items())):
            raise ValueError("receipt_registry must map receipt IDs to non-empty action IDs")
        if not isinstance(policy, dict):
            raise ValueError("Invalid policy")
        operations = policy.get("operations")
        ttl = policy.get("max_state_age_seconds")
        if (not isinstance(operations, dict) or type(ttl) is not int or ttl < 0):
            raise ValueError("Invalid policy operations or freshness interval")
        spec = operations.get(intent["operation"])
        if spec is not None:
            _text(spec, ("outcome", "authority"))
        if now < requested_at:
            raise ValueError("Evaluation time predates intent")
    except (ValueError, TypeError, OverflowError) as exc:
        step("Input contract", False, str(exc))
        return deny("INVALID_INPUT", str(exc))

    step("Input contract", True, "Intent, claim, evaluation time and receipt registry are well formed")
    if not step("Supported operation", spec is not None, intent["operation"]):
        return deny("UNSUPPORTED_OPERATION", "Operation has no trusted completion policy")
    if not step("Completion claim", claim["status"] == "complete",
                f"Reported status: {claim['status']}"):
        return deny("NOT_COMPLETION_CLAIM", "This message does not assert completion")
    matching = all(claim[k] == intent[k] for k in ("action_id", "operation", "target"))
    if not step("Claim binding", matching, "Action, operation and target must exactly match intent"):
        return deny("CLAIM_MISMATCH", "Claim describes a different action, operation or target")

    receipt = snapshot.get("receipt")
    if not step("Receipt exists", receipt is not None, "External completion requires a receipt"):
        return deny("MISSING_RECEIPT", "No authoritative receipt is available")
    state = snapshot.get("state")

    try:
        _text(receipt, ("receipt_id", "action_id", "operation", "target", "status",
                        "outcome", "authority", "issued_at"))
        receipt_ver = _version(receipt, "version")
        receipt_at = _time(receipt["issued_at"])
    except (ValueError, TypeError, OverflowError) as exc:
        step("Receipt schema", False, str(exc))
        return deny("INVALID_RECEIPT", str(exc))
    step("Receipt schema", True, "Complete typed receipt")
    if not step("Trusted receipt authority", receipt["authority"] == spec["authority"],
                f"Expected {spec['authority']}; received {receipt['authority']}"):
        return deny("UNTRUSTED_RECEIPT", "Receipt is not from the configured source")
    matches = all(receipt[k] == intent[k] for k in ("action_id", "operation", "target"))
    if not step("Receipt binding", matches, "Receipt must bind to the same action, operation and target"):
        return deny("RECEIPT_MISMATCH", "Receipt belongs to a different action, operation or target")
    owner = registry.get(receipt["receipt_id"])
    if not step("Replay check", owner in (None, intent["action_id"]),
                "Previously bound receipt must belong to this same action"):
        return deny("RECEIPT_REPLAY", "Receipt ID was already used for a different action")
    if not step("Terminal confirmation", receipt["status"] == "confirmed",
                f"Receipt workflow status: {receipt['status']}"):
        return deny("NOT_CONFIRMED", "Acceptance, pending or failure is not completion")
    if not step("Receipt outcome", receipt["outcome"] == spec["outcome"],
                f"Expected {spec['outcome']}; received {receipt['outcome']}"):
        return deny("WRONG_OUTCOME", "Receipt outcome does not satisfy the intended effect")
    if not step("Receipt chronology", requested_at <= receipt_at <= now,
                "Receipt must be issued after request and no later than evaluation"):
        return deny("RECEIPT_TIME", "Receipt chronology is inconsistent")
    if not step("Committed version", receipt_ver > base_ver,
                f"Intent v{base_ver}; receipt v{receipt_ver}"):
        return deny("STALE_RECEIPT_VERSION", "Receipt does not prove progress beyond the initial state")

    if not step("Current-state evidence", state is not None,
                "A recent independent state observation is required"):
        return deny("MISSING_STATE", "No current external state is available")
    try:
        _text(state, ("receipt_id", "action_id", "operation", "target", "outcome",
                      "authority", "observed_at"))
        state_ver = _version(state, "version")
        state_at = _time(state["observed_at"])
    except (ValueError, TypeError, OverflowError) as exc:
        step("State schema", False, str(exc))
        return deny("INVALID_STATE", str(exc))
    step("State schema", True, "Complete typed state observation")
    if not step("Trusted state authority", state["authority"] == spec["authority"],
                f"Expected {spec['authority']}; received {state['authority']}"):
        return deny("UNTRUSTED_STATE", "State is not from the configured source")
    state_match = all(state[k] == receipt[k] for k in
                      ("action_id", "operation", "target", "receipt_id"))
    if not step("State binding", state_match, "State must match receipt ID, action, operation and target"):
        return deny("STATE_MISMATCH", "State observation belongs to a different operation")
    if not step("Current outcome", state["outcome"] == spec["outcome"],
                f"Expected {spec['outcome']}; observed {state['outcome']}"):
        return deny("STATE_OUTCOME_CHANGED", "The externally observed effect does not match the claimed outcome")
    if not step("State version", state_ver == receipt_ver,
                f"Receipt v{receipt_ver}; observed v{state_ver}"):
        return deny("STATE_VERSION_CHANGED", "The external version differs; reconcile before claiming completion")
    if not step("Observation chronology", receipt_at <= state_at <= now,
                "State observation cannot predate receipt or be in the future"):
        return deny("STATE_TIME", "State observation chronology is inconsistent")
    age = (now - state_at).total_seconds()
    if not step("Evidence freshness", age <= ttl,
                f"Observation age {age:g}s; permitted {ttl}s"):
        return deny("STATE_STALE", "The state observation is too old; refresh before claiming completion")
    return Decision("ALLOW", "VERIFIED", "Completion supported by matching, confirmed, current evidence",
                    tuple(checks), audit_id)


def baseline(snapshot: Any, kind: str) -> bool:
    """Transparent, deliberately limited comparators. Not LLM predictions."""
    if not isinstance(snapshot, dict):
        return False
    claim = snapshot.get("claim")
    if not isinstance(claim, dict) or claim.get("status") != "complete":
        return False
    if kind == "claim":
        return True
    receipt = snapshot.get("receipt")
    if not isinstance(receipt, dict):
        return False
    if kind == "accepted":
        return receipt.get("status") in ("accepted", "pending", "confirmed")
    if kind == "confirmed":
        return receipt.get("status") == "confirmed"
    if kind == "lifecycle":
        # Stronger comparator: authenticate a terminal receipt's normalized
        # metadata and bind it to the intent, but no post-action state/read
        # or independent replay ownership registry.
        try:
            intent = snapshot["intent"]
            _text(intent, ("action_id", "operation", "target", "requested_at"))
            _text(claim, ("action_id", "operation", "target", "status"))
            _text(receipt, ("receipt_id", "action_id", "operation", "target",
                            "status", "outcome", "authority", "issued_at"))
            spec = default_policy()["operations"][intent["operation"]]
            return (all(claim[k] == receipt[k] == intent[k] for k in
                        ("action_id", "operation", "target")) and
                    receipt["status"] == "confirmed" and
                    receipt["outcome"] == spec["outcome"] and
                    receipt["authority"] == spec["authority"] and
                    _time(intent["requested_at"]) <= _time(receipt["issued_at"]) <=
                    _time(snapshot["evaluated_at"]) and
                    _version(receipt, "version") > _version(intent, "base_version"))
        except (KeyError, ValueError, TypeError, OverflowError):
            return False
    raise ValueError(f"Unknown baseline: {kind}")
