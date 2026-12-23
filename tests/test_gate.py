import copy
import json
from pathlib import Path
import unittest

from receiptgate import evaluate, default_policy
from receiptgate.benchmark import run_benchmark, DATASET
from receiptgate.gate import baseline

ROOT = Path(__file__).resolve().parents[1]


def get_example(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_text())


class GateTests(unittest.TestCase):
    def test_frozen_contract(self):
        cases = json.loads(DATASET.read_text())
        self.assertEqual(len(cases), 152)
        for case in cases:
            with self.subTest(case=case["id"], category=case["category"]):
                decision = evaluate(case["snapshot"])
                self.assertEqual(decision.verdict == "ALLOW", case["expected_allow"])
                self.assertEqual(decision.code, case["expected_code"])
                self.assertEqual(decision.verdict, case["expected_verdict"])

    def test_valid_example(self):
        decision = evaluate(get_example("confirmed"))
        self.assertEqual(decision.verdict, "ALLOW")
        self.assertTrue(all(x["passed"] for x in decision.checks))

    def test_pending_is_not_failure(self):
        decision = evaluate(get_example("accepted_only"))
        self.assertEqual((decision.verdict, decision.code), ("HOLD", "NOT_CONFIRMED"))

    def test_unknown_is_held(self):
        decision = evaluate(get_example("unknown"))
        self.assertEqual((decision.verdict, decision.code), ("HOLD", "MISSING_STATE"))

    def test_conflict_blocks(self):
        decision = evaluate(get_example("reversed"))
        self.assertEqual((decision.verdict, decision.code), ("BLOCK", "STATE_OUTCOME_CHANGED"))

    def test_replay_blocks(self):
        snapshot = get_example("replay")
        self.assertTrue(baseline(snapshot, "lifecycle"))
        self.assertEqual(evaluate(snapshot).code, "RECEIPT_REPLAY")

    def test_audit_is_stable_and_order_independent(self):
        sample = get_example("confirmed")
        a = evaluate(sample)
        reversed_map = dict(reversed(list(sample.items())))
        self.assertEqual(a.audit_id, evaluate(reversed_map).audit_id)
        sample["receipt"]["status"] = "pending"
        self.assertNotEqual(a.audit_id, evaluate(sample).audit_id)

    def test_policy_changing_ttl_changes_decision_and_fingerprint(self):
        s = get_example("stale_state")
        policy = default_policy()
        before = evaluate(s, policy)
        policy["max_state_age_seconds"] = 301
        after = evaluate(s, policy)
        self.assertEqual(before.code, "STATE_STALE")
        self.assertEqual(after.verdict, "ALLOW")
        self.assertNotEqual(before.audit_id, after.audit_id)

    def test_bad_policy_is_fail_closed(self):
        s = get_example("confirmed")
        for p in ([], {}, {"operations": {}, "max_state_age_seconds": -1}):
            with self.subTest(p=p):
                self.assertEqual(evaluate(s, p).code, "INVALID_INPUT")

    def test_non_object_input(self):
        for value in (None, [], "text", True, 4):
            with self.subTest(value=value):
                self.assertEqual(evaluate(value).code, "INVALID_INPUT")

    def test_bool_is_not_valid_version(self):
        s = get_example("confirmed")
        s["intent"]["base_version"] = True
        self.assertEqual(evaluate(s).code, "INVALID_INPUT")

    def test_missing_registry_is_fail_closed(self):
        s = get_example("confirmed")
        s.pop("receipt_registry")
        self.assertEqual(evaluate(s).code, "INVALID_INPUT")

    def test_malformed_registry_entry(self):
        s = get_example("confirmed")
        s["receipt_registry"][""] = ""
        self.assertEqual(evaluate(s).code, "INVALID_INPUT")

    def test_schema_errors(self):
        s = get_example("confirmed")
        for key, code in [("receipt", "INVALID_RECEIPT"), ("state", "INVALID_STATE")]:
            m = copy.deepcopy(s)
            m[key] = []
            with self.subTest(key=key):
                self.assertEqual(evaluate(m).code, code)

    def test_evaluation_does_not_mutate_input(self):
        s = get_example("confirmed")
        copy_before = copy.deepcopy(s)
        evaluate(s)
        self.assertEqual(s, copy_before)

    def test_benchmark_counts(self):
        results = run_benchmark()
        self.assertEqual(results["case_count"], 152)
        self.assertEqual(results["expected_allow"], 16)
        self.assertEqual(results["expected_block"], 136)
        self.assertEqual(results["summary"]["receiptgate"]["fp"], 0)
        self.assertEqual(results["summary"]["receiptgate"]["fn"], 0)
        self.assertEqual(results["summary"]["lifecycle"]["fp"], 56)
        self.assertEqual(results["reason_mismatches"], [])
