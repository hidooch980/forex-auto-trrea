import json
import tempfile
import unittest
from pathlib import Path

from mgx.prop_firm_review_workflow import (
    ReviewWorkflowError,
    append_review_step,
    verify_review_workflow,
)
from mgx.tests.test_prop_firm_owner_review import identity_envelope, setup_evidence
from mgx.prop_firm_owner_review import build_owner_review_package


class MultiStagePropReviewTests(unittest.TestCase):
    def make_inputs(self, base):
        root, candidate, ledger = setup_evidence(base)
        package = build_owner_review_package(identity_envelope(), candidate, ledger, evidence_root=root)
        return package, root, candidate, ledger

    def append_all(self, journal, package):
        stages = [
            ("IDENTITY_REVIEW", "identity-reviewer"),
            ("PRODUCT_PHASE_REVIEW", "scope-reviewer"),
            ("RULE_CHANGE_REVIEW", "change-reviewer"),
            ("OWNER_DECISION", "owner-reviewer"),
        ]
        for index, (stage, actor) in enumerate(stages, start=1):
            append_review_step(
                journal, package, stage=stage, decision="ACCEPT",
                actor_label=actor, recorded_at_utc=f"2026-12-09T10:0{index}:00Z",
            )

    def test_ordered_four_stage_workflow_reaches_review_only_terminal_state(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, _, _, _ = self.make_inputs(base)
            journal = base / "review.jsonl"
            self.assertEqual(verify_review_workflow(journal, package)["state"], "IDENTITY_PENDING")
            self.append_all(journal, package)
            report = verify_review_workflow(journal, package)
            self.assertTrue(report["valid"])
            self.assertEqual(report["state"], "ACCEPTED_FOR_LATER_REVIEW")
            self.assertEqual(report["event_count"], 4)
            self.assertTrue(report["terminal"])
            self.assertFalse(report["rules_activated"])
            self.assertFalse(report["execution_allowed"])

    def test_out_of_order_stage_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, _, _, _ = self.make_inputs(base)
            with self.assertRaisesRegex(ReviewWorkflowError, "stage_out_of_order"):
                append_review_step(base / "review.jsonl", package, stage="RULE_CHANGE_REVIEW",
                    decision="ACCEPT", actor_label="reviewer", recorded_at_utc="2026-12-09T10:00:00Z")

    def test_same_reviewer_label_cannot_approve_multiple_stages(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, _, _, _ = self.make_inputs(base)
            journal = base / "review.jsonl"
            append_review_step(journal, package, stage="IDENTITY_REVIEW", decision="ACCEPT",
                actor_label="same-person", recorded_at_utc="2026-12-09T10:00:00Z")
            with self.assertRaisesRegex(ReviewWorkflowError, "distinct"):
                append_review_step(journal, package, stage="PRODUCT_PHASE_REVIEW", decision="ACCEPT",
                    actor_label="same-person", recorded_at_utc="2026-12-09T10:01:00Z")

    def test_rejection_is_terminal_and_cannot_be_overridden(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, _, _, _ = self.make_inputs(base)
            journal = base / "review.jsonl"
            result = append_review_step(journal, package, stage="IDENTITY_REVIEW", decision="REJECT",
                actor_label="reviewer", recorded_at_utc="2026-12-09T10:00:00Z")
            self.assertEqual(result["state"], "REJECTED")
            with self.assertRaisesRegex(ReviewWorkflowError, "terminal"):
                append_review_step(journal, package, stage="IDENTITY_REVIEW", decision="ACCEPT",
                    actor_label="another", recorded_at_utc="2026-12-09T10:01:00Z")

    def test_non_utc_timestamp_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, _, _, _ = self.make_inputs(base)
            with self.assertRaisesRegex(ReviewWorkflowError, "must_be_utc"):
                append_review_step(base / "review.jsonl", package, stage="IDENTITY_REVIEW", decision="ACCEPT",
                    actor_label="reviewer", recorded_at_utc="2026-12-09T11:00:00+01:00")

    def test_tampered_event_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, _, _, _ = self.make_inputs(base)
            journal = base / "review.jsonl"
            append_review_step(journal, package, stage="IDENTITY_REVIEW", decision="ACCEPT",
                actor_label="reviewer", recorded_at_utc="2026-12-09T10:00:00Z")
            event = json.loads(journal.read_text(encoding="utf-8").splitlines()[0])
            event["decision"] = "REJECT"
            journal.write_text(json.dumps(event) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ReviewWorkflowError, "event_hash_mismatch"):
                verify_review_workflow(journal, package)

    def test_journal_is_bound_to_exact_package_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, root, candidate, ledger = self.make_inputs(base)
            journal = base / "review.jsonl"
            append_review_step(journal, package, stage="IDENTITY_REVIEW", decision="ACCEPT",
                actor_label="reviewer", recorded_at_utc="2026-12-09T10:00:00Z")
            other = build_owner_review_package(
                identity_envelope(), candidate, ledger, evidence_root=root,
                owner_decision="ACCEPT_FOR_REVIEW", owner_actor="owner",
                decision_at_utc="2026-12-09T11:00:00Z",
            )
            with self.assertRaisesRegex(ReviewWorkflowError, "package_hash_mismatch"):
                verify_review_workflow(journal, other)

    def test_invalid_owner_package_fails_before_journal_write(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            package, _, _, _ = self.make_inputs(base)
            package["execution_allowed"] = True
            journal = base / "review.jsonl"
            with self.assertRaisesRegex(ReviewWorkflowError, "package_audit_failed"):
                append_review_step(journal, package, stage="IDENTITY_REVIEW", decision="ACCEPT",
                    actor_label="reviewer", recorded_at_utc="2026-12-09T10:00:00Z")
            self.assertFalse(journal.exists())


if __name__ == "__main__":
    unittest.main()
