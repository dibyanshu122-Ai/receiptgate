"""Minimal host-adapter interface (not an Irys implementation).

The caller is responsible for authenticating the tool response, normalizing
provider-specific terminal states, and obtaining an independent state read.
Do not call this with model-authored receipts and treat them as trusted.
"""
from copy import deepcopy
from datetime import datetime, timezone
from typing import Mapping, Any


def assemble_snapshot(*, intent: Mapping[str, Any], claim: Mapping[str, Any],
                      receipt: Mapping[str, Any] | None,
                      state: Mapping[str, Any] | None,
                      receipt_registry: Mapping[str, str],
                      evaluated_at: datetime | None = None) -> dict:
    """Assemble a detached JSON-compatible snapshot from normalized records.

    No I/O or remote verification occurs here. Unknown receipt/state may be
    represented as None and the evaluator will hold the completion claim.
    The caller should own the receipt registry, independent of the agent.
    """
    when = evaluated_at or datetime.now(timezone.utc)
    if when.utcoffset() is None:
        raise ValueError("Evaluation time must include timezone")
    return {
        "intent": deepcopy(dict(intent)),
        "claim": deepcopy(dict(claim)),
        "receipt": deepcopy(dict(receipt)) if receipt is not None else None,
        "state": deepcopy(dict(state)) if state is not None else None,
        "receipt_registry": deepcopy(dict(receipt_registry)),
        "evaluated_at": when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
