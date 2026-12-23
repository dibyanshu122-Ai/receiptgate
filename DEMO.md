# Live walkthrough (about 2:15)

Record the actual browser and the actual local CLI. Do not use fabricated
console output or imply the synthetic snapshots come from real accounts.

1. 0:00–0:15 — Open the localhost app (`python -m receiptgate serve`). Explain:
   a tool accepting an action does not prove the user received the outcome.
2. 0:15–0:35 — Select Sent Email and hit Verify evidence. The intended action,
   exact target, confirmed terminal receipt and fresh read-back align: VERIFIED.
3. 0:35–0:55 — Select Booking accepted. The status is accepted, not confirmed:
   HOLD. Explain we can report the pending booking, but not say it is booked.
4. 0:55–1:15 — Select No read-back. Lifecycle-only would allow: it has a
   terminal receipt, but current state is unavailable. ReceiptGate returns HOLD.
5. 1:15–1:30 — Select Receipt reused or Wrong application: BLOCK.
   Show the failed binding or ownership check.
6. 1:30–1:50 — Select Stale document: HOLD because evidence is 301 seconds old.
   Optionally open JSON editor, reset a valid example, change state authority to
   a different string, run and show why the evaluator blocks.
7. 1:50–2:05 — Scroll to the frozen benchmark. Explain 152 deliberately
   policy-aligned synthetic cases, 16 valid, 136 non-allow. Lifecycle-only
   falsely allowed 56/136; ReceiptGate allowed 0 of the 136, with 16/16 valid.
   This is implementation contract coverage, not model accuracy or a real-world
   safety guarantee.
8. 2:05–2:15 — Show the README, MIT license and CLI tests. Explain that a
   trusted host adapter must authenticate receipts and state. End with the
   public repository link once the user has approved and created it.

## Suggested submission responses

**Name:** ReceiptGate

**One or two sentences:** A lightweight, CPU-only local verifier for
tool-using AI agents, checking whether an asserted completion matches the
intended external operation, a terminal receipt, and fresh authoritative
state. It distinguishes unknown/pending evidence from contradictions without
performing or retrying an external action.

**Built on:** Other (Python standard library; original local prototype). If a
specific live Irys adapter is built and verified later, update this field and
the description; currently there is none.

**Coolest thing:** A receipt can be genuinely marked confirmed and still be
insufficient: wrong target, replayed receipt, stale observation or changed
state. In our 152 deterministic, explicitly labeled synthetic fixtures, the
strong lifecycle comparator falsely allowed 56 of 136 non-allow cases;
ReceiptGate allowed none, while all 16 valid cases passed. These are contract
tests, not results on a production agent or model benchmark.

**Elevator pitch:** AI agents should be able to distinguish “the service
accepted my request” from “the requested effect is truly supported by the
evidence I have.” ReceiptGate provides a small, inspectable local completion
gate that binds intent, receipt and fresh read-back, returning ALLOW, HOLD or
BLOCK with an audit trace; teams can place it at the point where an agent is
about to report success. The initial version uses synthetic adapters and a
reproducible test corpus, so every result can be inspected without an API key.

Repo and demo URL: leave blank until public availability is verified and
Dibyanshu approves publication.
