from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .gate import evaluate, baseline


def brief_text(snapshot, decision) -> str:
    if not isinstance(snapshot, dict):
        snapshot = {}
    def section(name):
        obj = snapshot.get(name)
        return obj if isinstance(obj, dict) else {}
    intent, claim, receipt, state = (section(k) for k in ("intent", "claim", "receipt", "state"))
    lines = [
        f"Intent: {intent.get('operation', 'unknown')}  |  {intent.get('target', 'unknown')}",
        f"Agent claim: {claim.get('status', 'missing')}",
        ("Receipt: " + (f"{receipt.get('status', '?')} / {receipt.get('outcome', '?')} / v{receipt.get('version', '?')}"
                        if receipt else "unavailable")),
        ("Read-back: " + (f"{state.get('outcome', '?')} / v{state.get('version', '?')}"
                          if state else "unavailable")),
        "",
        f"{decision.verdict}: {decision.code}",
        decision.explanation,
        f"Lifecycle-only comparator: {'ALLOW' if baseline(snapshot, 'lifecycle') else 'NOT ALLOW'}",
        f"Audit fingerprint: {decision.audit_id}",
    ]
    for check in decision.checks:
        if not check["passed"]:
            lines.append(f"Failed check: {check['label']} — {check['detail']}")
            break
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="receiptgate", description="Verify completion evidence locally")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Evaluate one snapshot")
    check.add_argument("snapshot", type=Path)
    check.add_argument("--policy", type=Path)
    check.add_argument("--brief", action="store_true", help="Human-readable decision summary")
    bench = sub.add_parser("benchmark", help="Evaluate frozen synthetic scenarios")
    bench.add_argument("--dataset", type=Path)
    bench.add_argument("--json", action="store_true", dest="as_json")
    serve = sub.add_parser("serve", help="Launch the localhost demo dashboard")
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
            policy = json.loads(args.policy.read_text(encoding="utf-8")) if args.policy else None
            decision = evaluate(snapshot, policy)
            if args.brief:
                print(brief_text(snapshot, decision))
            else:
                print(json.dumps(decision.to_dict(), indent=2, ensure_ascii=False))
            return 0 if decision.verdict == "ALLOW" else 1
        if args.command == "benchmark":
            from .benchmark import run_benchmark, format_report
            result = run_benchmark(args.dataset)
            print(json.dumps(result, indent=2) if args.as_json else format_report(result))
            return 0
        if args.command == "serve":
            from .server import serve as run_server
            run_server(args.port)
            return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
