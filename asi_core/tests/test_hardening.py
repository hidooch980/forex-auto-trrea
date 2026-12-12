"""Regression tests for defensive input validation and concurrent mutation fixes."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
import tempfile
import unittest
from pathlib import Path

from asi_core import (
    ActionClass, BenchmarkCase, CauseAssessment, Claim, ControlOpinion,
    CouncilResult, CorrectionJournal, Ed25519ProposalAuthenticator,
    Ed25519ProposalSigner, EvidenceLabel,
    EvidenceLedger, EvidenceRecord, EpisodicMemory, KnowledgeEdge,
    KnowledgeGraph, KnowledgeNode, LearningCorrection, MemoryEpisode,
    PlanStep, PromotionGate, ReviewOpinion, SQLiteCouncilJournal,
    SQLiteEd25519KeyRegistry, assess_hypotheses, build_plan,
    detect_conflicts, evaluate_risk_compliance, review_claim, run_benchmark,
)
from asi_core.reasoning import Hypothesis


class InputHardeningTests(unittest.TestCase):
    def test_evidence_record_rejects_non_string_fields_cleanly(self):
        with self.assertRaises(TypeError):
            EvidenceRecord(None, "feed", EvidenceLabel.OBSERVED,
                           "2026-12-12T10:00:00Z", "body")
        with self.assertRaises(TypeError):
            EvidenceRecord("e1", "feed", EvidenceLabel.OBSERVED,
                           None, "body")

    def test_council_rejects_malformed_quorum_and_opinions(self):
        with self.assertRaises(ValueError):
            review_claim((), available_evidence_ids=set(), min_independent_reviewers=True)
        with self.assertRaises(TypeError):
            review_claim((object(),), available_evidence_ids=set())
        with self.assertRaises(ValueError):
            review_claim(
                (ReviewOpinion("r1", "g1", "c1", [], ("e1",)),),
                available_evidence_ids={"e1"},
            )

    def test_abstaining_reviewer_does_not_contribute_evidence(self):
        result = review_claim(
            (
                ReviewOpinion("r1", "g1", "c1", "SUPPORT", ("e1",)),
                ReviewOpinion("r2", "g2", "c1", "ABSTAIN", ()),
            ),
            available_evidence_ids={"e1"},
        )
        self.assertEqual(result.status, "INSUFFICIENT_REVIEW")
        self.assertEqual(result.accepted_evidence_ids, ("e1",))
        self.assertFalse(result.execution_authorized)

    def test_risk_compliance_rejects_bad_evidence_container(self):
        with self.assertRaises(TypeError):
            evaluate_risk_compliance("p1", (), available_evidence_ids=["e1"])

    def test_planner_rejects_bool_bounds_and_mutable_dependencies(self):
        with self.assertRaises(ValueError):
            build_plan((), max_steps=True)
        with self.assertRaises(TypeError):
            build_plan((PlanStep("a", "A", ["b"]),))

    def test_graph_rejects_malformed_node_and_bool_traversal_limit(self):
        graph = KnowledgeGraph()
        with self.assertRaises(TypeError):
            graph.add_node(object())
        graph.add_node(KnowledgeNode("a", "ASSET", "Asset"))
        with self.assertRaises(ValueError):
            graph.traverse("a", max_hops=True)

    def test_conflict_detector_rejects_non_claim_items(self):
        with self.assertRaises(TypeError):
            detect_conflicts((object(),))

    def test_hypothesis_assessment_rejects_mismatched_evidence_mapping(self):
        record = EvidenceRecord("e1", "feed", EvidenceLabel.OBSERVED,
                                "2026-12-12T10:00:00Z", "body")
        with self.assertRaises(ValueError):
            assess_hypotheses(
                (Hypothesis("h1", "statement", ("e1",)),),
                {"other": record},
                as_of=datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc),
                max_age_seconds=60,
            )

    def test_benchmark_rejects_mutated_report_before_comparison(self):
        from asi_core.evaluation import compare_reports
        now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
        record = EvidenceRecord("e1", "feed", EvidenceLabel.OBSERVED,
                                "2026-12-12T09:59:30Z", "body")
        case = BenchmarkCase(
            "c1", Hypothesis("h1", "statement", ("e1",)),
            "EVIDENCE_AVAILABLE", ("e1",),
        )
        report = run_benchmark("suite", (case,), {"e1": record},
                               as_of=now, max_age_seconds=60)
        with self.assertRaises(ValueError):
            compare_reports(report, replace(report, passed_count=0))


    def test_ed25519_verifier_rejects_future_envelope_and_clock_failure(self):
        signer, public = Ed25519ProposalSigner.generate("MGX", "key-future")
        future = signer.sign(
            "proposal-future", "nonce-future",
            "2026-12-12T10:01:00+00:00", "signed proposal", ("e1",),
        )
        now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
        valid_key = {("MGX", "key-future"): public}
        verifier = Ed25519ProposalAuthenticator(valid_key, clock=lambda: now)
        self.assertEqual(verifier.verify(future).reason, "FUTURE_DATED_ENVELOPE")

        def broken_clock():
            raise RuntimeError("clock unavailable")

        clock_failure = Ed25519ProposalAuthenticator(valid_key, clock=broken_clock)
        self.assertEqual(clock_failure.verify(future).reason, "TRUSTED_CLOCK_UNAVAILABLE")

    def test_promotion_gate_blocks_malformed_report_instead_of_crashing(self):
        from dataclasses import replace
        now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
        record = EvidenceRecord("e1", "feed", EvidenceLabel.OBSERVED,
                                "2026-12-12T09:59:30Z", "body")
        case = BenchmarkCase(
            "c1", Hypothesis("h1", "statement", ("e1",)),
            "EVIDENCE_AVAILABLE", ("e1",),
        )
        report = run_benchmark("suite", (case,), {"e1": record},
                               as_of=now, max_age_seconds=60)
        gate = PromotionGate()
        result = gate.assess(
            "p1", report, replace(report, passed_count=0), reviewer_id="reviewer",
            required_evidence_ids=("audit",), available_evidence_ids=("audit",),
        )
        self.assertEqual(result.status, "BLOCKED")
        self.assertIn("INVALID_CANDIDATE_REPORT", result.blockers)
        self.assertFalse(result.promotion_performed)


class ConcurrencyHardeningTests(unittest.TestCase):
    def test_ledger_concurrent_appends_keep_a_valid_chain(self):
        ledger = EvidenceLedger()
        with ThreadPoolExecutor(max_workers=24) as pool:
            list(pool.map(lambda i: ledger.append("event", {"i": i}), range(500)))
        self.assertTrue(ledger.verify())
        self.assertEqual(len(ledger.events), 500)

    def test_episodic_memory_concurrent_appends_preserve_unique_ids(self):
        memory = EpisodicMemory(max_episodes=200)
        def add(i):
            return memory.append(
                MemoryEpisode(
                    f"ep-{i}", "2026-12-12T10:00:00+00:00",
                    "audit", "fixture", "SUCCESS", (),
                ),
                available_evidence_ids=(),
            )
        with ThreadPoolExecutor(max_workers=16) as pool:
            list(pool.map(add, range(200)))
        self.assertEqual(memory.episode_count, 200)
        self.assertTrue(memory.verify())

    def test_duplicate_episode_race_has_exactly_one_winner(self):
        memory = EpisodicMemory()
        episode = MemoryEpisode(
            "same", "2026-12-12T10:00:00+00:00", "audit", "fixture",
            "SUCCESS", (),
        )
        def add(_):
            try:
                memory.append(episode, available_evidence_ids=())
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=16) as pool:
            outcomes = list(pool.map(add, range(16)))
        self.assertEqual(sum(outcomes), 1)
        self.assertTrue(memory.verify())


class DurableJournalHardeningTests(unittest.TestCase):
    def test_journal_rejects_malformed_council_result_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = SQLiteCouncilJournal(str(Path(directory) / "journal.db"))
            try:
                bad = CouncilResult("c1", "CONFLICTED", ["r1"], (), (), (), False)
                with self.assertRaises(TypeError):
                    journal.append("p1", bad, recorded_at="2026-12-12T10:00:00Z")
                bad_status = CouncilResult("c1", [], ("r1",), (), (), (), False)
                with self.assertRaises(ValueError):
                    journal.append("p1", bad_status, recorded_at="2026-12-12T10:00:00Z")
            finally:
                journal.close()

    def test_key_registry_detects_created_and_revoked_timestamp_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "keys.db")
            signer, public = Ed25519ProposalSigner.generate("MGX", "key-1")
            registry = SQLiteEd25519KeyRegistry(database, authorize=lambda *args: True)
            try:
                self.assertTrue(registry.provision(
                    "MGX", "key-1", public,
                    "2026-12-01T00:00:00+00:00", "2027-01-01T00:00:00+00:00",
                    actor_id="admin",
                ))
                self.assertTrue(registry.verify_audit_chain())
                registry._connection.execute(
                    "UPDATE asi_ed25519_keys SET created_at='2026-12-13T00:00:00+00:00'"
                )
                self.assertFalse(registry.verify_audit_chain())
            finally:
                registry.close()


if __name__ == "__main__":
    unittest.main()
