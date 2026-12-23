# ReceiptGate

A small, CPU-only verification layer for AI agent completion claims.

An API accepting a request is not the same thing as completing it. An agent can
also have a valid receipt for the wrong booking, or a once-valid observation
that no longer describes external state. ReceiptGate checks the evidence before
the agent reports an action as complete. It is deliberately a narrow,
deterministic component, rather than another model or orchestration framework.

**Status:** v0.1 working local prototype. The four example integrations are
simulations, not live adapters. No production data, credentials, network
provider calls or external side effects are needed.

## Try it

Requires Python 3.10 or newer; no third-party runtime dependencies. From the
repository root:

```bash
python -m receiptgate serve
```

Open **http://127.0.0.1:8765**. Select a scenario and press **Verify evidence**.
The decision trace shows the checks and the terminal-receipt-only comparison.
The JSON editor lets you alter a target, revision, or timestamp and test the
same Python implementation. Nothing is sent to an external service.

CLI:

```bash
python -m receiptgate check examples/confirmed.json
python -m receiptgate check examples/accepted_only.json
python -m receiptgate check examples/replay.json
python -m receiptgate check examples/unknown.json
python -m receiptgate benchmark
python -m unittest discover -s tests -v
```

The CLI returns exit code 0 for an allowed completion, 1 for a held or blocked
claim, and 2 for a file/usage error. Output includes a JSON reason code, check
trace and a short SHA-256 fingerprint of the submitted snapshot and policy.

## What it checks

```
                host-controlled evidence
                        |
    intent ---- claim ---- terminal receipt ---- current state
      |           |          |        |             |
      +-----------+----------+--------+-------------+
                             |
                       ReceiptGate
                  ALLOW / HOLD / BLOCK
                             |
                     completion reporter
```

| Check | Why it matters |
|---|---|
| Exact binding | Intent, agent claim, receipt and read-back must identify the same action, operation and target. |
| Source authority | Receipt and state must name the source configured for this operation. |
| Actual terminal state | Processing, pending or accepted is not confirmed; committed outcome must match intent. |
| Receipt ownership | A receipt ID registered for a different action blocks a replay. The same action can be checked more than once. |
| Revision | Receipt must advance the initial revision. Read-back must match the receipt revision. A changed revision requires reconciliation. |
| Chronology and age | Request ≤ receipt ≤ observation ≤ evaluation; default maximum observation age is 300 seconds. |

ALLOW means the submitted records support completion under the configured
contract. HOLD means evidence is missing, pending, stale, or needs
reconciliation; refresh the evidence or escalate instead of repeating the
effect. BLOCK means the contract was contradicted, invalid, failed or cannot
be evaluated. A block is not a rollback command. The tool never performs,
retries or reverses an action.

### Example interface

The caller supplies one JSON snapshot:

```json
{
  "intent": {
    "action_id": "email.send:action-001",
    "operation": "email.send",
    "target": "mailto:example@example.test",
    "base_version": 1,
    "requested_at": "2026-12-20T10:11:00Z"
  },
  "claim": {
    "action_id": "email.send:action-001",
    "operation": "email.send",
    "target": "mailto:example@example.test",
    "status": "complete"
  },
  "receipt": {
    "receipt_id": "mail-api:r-001",
    "action_id": "email.send:action-001",
    "operation": "email.send",
    "target": "mailto:example@example.test",
    "authority": "mail-api",
    "status": "confirmed",
    "outcome": "sent",
    "version": 2,
    "issued_at": "2026-12-20T10:11:13Z"
  },
  "state": {
    "receipt_id": "mail-api:r-001",
    "action_id": "email.send:action-001",
    "operation": "email.send",
    "target": "mailto:example@example.test",
    "authority": "mail-api",
    "outcome": "sent",
    "version": 2,
    "observed_at": "2026-12-20T10:18:44Z"
  },
  "evaluated_at": "2026-12-20T10:19:00Z",
  "receipt_registry": {}
}
```

There are four default operation policies: email send, reservation, application
submission and document update. Each names an authority and intended external
outcome. They are synthetic examples. An adapter for a real provider would
normalize provider-specific statuses, target identities, version numbers and
timestamps into the schema. A provider may lack a stable read-back or revision:
in that case this specific contract cannot confirm the effect.

Use `--policy path.json` with the CLI for a custom operation map and integer
`max_state_age_seconds`. In Python call `receiptgate.evaluate(snapshot, policy)`;
`receiptgate.adapter.assemble_snapshot` is a minimal normalization boundary.
It does not implement or call any provider API.

### Trust boundary (important)

The agent may propose the claim, but the host must obtain the intent, receipt
and current-state records independently. It must authenticate the source and
bind those records to the actual provider request. Version and timestamps are
adapter-provided facts, not evidence manufactured by a model. The receipt
registry must be host-owned and persisted across actions if replay protection
is desired; this pure evaluator does not store it itself.

The authority string comparison does **not** authenticate a provider. The
short fingerprint identifies a particular input/policy combination for
debugging; it is not a signature, secret, or proof of provenance. If a caller
fabricates mutually consistent evidence, the verifier cannot determine that
the external world differs. Authorization, idempotency at execution time,
concurrency control, cryptographic receipts, and external truth are outside
this prototype's trust boundary.

## Reproducible test evidence

The frozen JSON fixture set contains **152** cases: 38 authored scenario types
applied to each of four synthetic operations. It has 16 expected-allow and
136 expected-not-allow cases. The scenario authoring script does not import
the evaluator; each scenario has explicit expected reason and verdict labels.
The dataset is policy-aligned by design and not a random sample.

Results from `python -m receiptgate benchmark` on Python 3.12:

| Comparator | False allows (of 136) | False denies (of 16) |
|---|---:|---:|
| Agent claim only | 132 | 0 |
| Accepted / pending / confirmed receipt | 120 | 0 |
| Confirmed receipt status only | 116 | 0 |
| Lifecycle-only: matched trusted terminal receipt, outcome, timing, revision | 56 | 0 |
| ReceiptGate: lifecycle + replay binding + independent state and freshness | 0 | 0 |

All 152 expected reason/verdict pairs matched. The gate held pending or
missing/stale evidence without treating it as an allowed completion. It also
permitted all 16 valid examples. The stronger baseline intentionally lacks
post-action state and receipt ownership; it isolates those contributions. None
of the comparators are empirical baselines from existing vendor frameworks.

Raw case-level results and the complete category breakdown are in
[benchmarks/results.json](benchmarks/results.json); see
[benchmarks/cases.json](benchmarks/cases.json) for all inputs. SHA-256 of the
frozen dataset as tested:

```
814c81a41c0823be6d2e63479be3e0f97d3d2e3bcf2f03763e347f7069113d88
```

Run tests:

```bash
python -m unittest discover -s tests -v
python -m receiptgate benchmark
# Optional reproduction of the authored fixture file:
python benchmarks/generate_cases.py
```

These results establish behavior on the stated contract, not model accuracy,
real service integration success, a population error rate, or security against
forged evidence. The smallest useful next experiment is a real adapter with
independently captured request IDs, receipts and read-back, followed by replay
of actual traces and manually verified ground truth. Conservative freshness and
revision rules may hold correct completions in real deployments; this
trade-off requires evaluation.

### Optional browser smoke test

The app server and API have standard-library HTTP coverage. For a rendered
browser check, install Playwright separately and use a real local Chromium
binary:

```bash
# only needed for the optional browser test
pip install playwright
playwright install chromium
CHROMIUM_PATH=/path/to/chromium python tests/ui_smoke.py
```

If no system executable is set, the smoke test uses Playwright's installed browser.
This optional dependency is not used by ReceiptGate at runtime.

## Relation to Irys and prior work

This is not a new multi-agent framework and does not claim that existing
libraries cannot implement the same policy. Irys Stateful Swarms already
models typed state, source custody and provenance, and supports verification
and convergence workflows. ReceiptGate focuses on a specific external-action
lifecycle question that a host can check at a completion boundary.

A future Irys adapter could consume trusted, normalized evidence from the
state store and write the decision back as a typed observation; this version
only provides a generic JSON/Python contract. It does not claim live Irys,
Stateful Swarms, or Long-Context API integration.

See the [Irys Stateful Swarms repository](https://github.com/dl1683/irys-stateful-swarms)
and [OpenAI's agent workflow evaluation guidance](https://developers.openai.com/api/docs/guides/agent-evals)
for related approaches to provenance and trace evaluation.

## License and attribution

MIT. See [LICENSE](LICENSE).

Project entry: Dibyanshu Singh. Development and documentation assisted by
OpenAI ChatGPT/Codex. The fixtures and reported results are independently
inspectable and reproducible with the commands above. No paid API, private
dataset, live customer data, or externally generated benchmark score was used.
