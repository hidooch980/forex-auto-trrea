import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone

from mgx.orchestrator import CanonicalState, MGXCore, ResearchRequest
from mgx.statistical_capability_adapters import (
    StatisticalObservation, StatisticalResearchContext, build_statistical_capabilities,
    _sign_test_two_sided,
)
from mgx.think_tank import DossierStatus


ASOF = "2026-12-11T00:00:00Z"


def observations(*, split="OOS", future=False, one_fold=False):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(40):
        stamp = base + timedelta(days=i)
        if future and i == 39:
            stamp = datetime(2026, 12, 12, tzinfo=timezone.utc)
        rows.append(StatisticalObservation(
            observed_at_utc=stamp.isoformat().replace("+00:00", "Z"),
            fold_id="fold-1" if one_fold or i < 20 else "fold-2",
            split=split,
            net_return=(0.012 if i % 3 else -0.006) + (i % 5) * 0.0002,
        ))
    return tuple(rows)


def dataset_hash(rows):
    canonical = []
    for item in rows:
        stamp = datetime.fromisoformat(item.observed_at_utc.replace("Z", "+00:00"))
        canonical.append({
            "observed_at_utc": stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "fold_id": item.fold_id,
            "split": item.split,
            "net_return": float(item.net_return),
        })
    canonical.sort(key=lambda row: (row["observed_at_utc"], row["fold_id"], row["net_return"]))
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def context(**overrides):
    rows = observations()
    values = dict(
        strategy_id="strategy-v1",
        feature_version_hash="a" * 64,
        dataset_id="frozen-oos-dataset",
        dataset_hash=dataset_hash(rows),
        observations=rows,
        frozen_dataset=True,
        source_ids=("operator-import:mt5-oos",),
        evidence_ids=("oos-evidence:001",),
        trial_family_id="strategy-family-v1",
        trials_tested=12,
        seed=1701,
        bootstrap_resamples=300,
        monte_carlo_simulations=100,
        horizon_periods=10,
        drawdown_limit=0.2,
    )
    values.update(overrides)
    return StatisticalResearchContext(**values)


def request(statistical_context=None):
    return ResearchRequest(
        request_id="d02-test",
        instrument_id="EURUSD",
        hall_id="H01",
        as_of_utc=ASOF,
        required_departments=("D02",),
        minimum_evidence_packets=1,
        statistical_context=statistical_context,
    )


class StatisticalCapabilityAdapterTests(unittest.TestCase):
    def core(self):
        return MGXCore(build_statistical_capabilities())

    def test_valid_frozen_oos_statistics_enter_single_core(self):
        result = self.core().run_research(request(context()))
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)
        self.assertIn("D02", result.dossier.departments_covered)
        lineage = result.dossier.packet_lineage[0]
        self.assertIn("operator-import:mt5-oos", lineage.source_ids)
        self.assertIn("statistical-report:", " ".join(lineage.evidence_ids))

    def test_missing_context_fails_closed(self):
        result = self.core().run_research(request())
        self.assertEqual(result.failed_capabilities, ("quantitative_statistical_research",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_unfrozen_dataset_fails_closed(self):
        result = self.core().run_research(request(context(frozen_dataset=False)))
        self.assertEqual(result.failed_capabilities, ("quantitative_statistical_research",))

    def test_dataset_hash_mismatch_fails_closed(self):
        result = self.core().run_research(request(context(dataset_hash="b" * 64)))
        self.assertEqual(result.failed_capabilities, ("quantitative_statistical_research",))

    def test_non_oos_observation_fails_closed(self):
        rows = observations(split="TRAIN")
        result = self.core().run_research(request(context(
            observations=rows, dataset_hash=dataset_hash(rows)
        )))
        self.assertEqual(result.failed_capabilities, ("quantitative_statistical_research",))

    def test_future_observation_fails_closed(self):
        rows = observations(future=True)
        result = self.core().run_research(request(context(
            observations=rows, dataset_hash=dataset_hash(rows)
        )))
        self.assertEqual(result.failed_capabilities, ("quantitative_statistical_research",))

    def test_single_oos_fold_fails_closed(self):
        rows = observations(one_fold=True)
        result = self.core().run_research(request(context(
            observations=rows, dataset_hash=dataset_hash(rows)
        )))
        self.assertEqual(result.failed_capabilities, ("quantitative_statistical_research",))

    def test_report_contains_multiple_testing_and_reproducibility(self):
        packet = build_statistical_capabilities()[0].run(request(context()))
        report = next(item for item in packet.limitations
                      if item.startswith("statistical_report_json:"))
        self.assertIn('"bonferroni_adjusted_p_value"', report)
        self.assertIn('"bootstrap_mean_ci_95"', report)
        self.assertIn('"terminal_return_cvar_95"', report)
        self.assertIn("statistical_run_id:", " ".join(packet.limitations))
        self.assertIn("execution_authority_not_granted", packet.limitations)
        self.assertEqual(packet.stance.value, "NO_VIEW")

    def test_sign_test_is_numerically_stable_for_large_balanced_samples(self):
        self.assertGreater(_sign_test_two_sided(1000, 1000), 0.9)

    def test_report_is_reproducible_for_identical_inputs(self):
        adapter = build_statistical_capabilities()[0]
        first = adapter.run(request(context()))
        second = adapter.run(request(context()))
        first_id = next(x for x in first.limitations if x.startswith("statistical_run_id:"))
        second_id = next(x for x in second.limitations if x.startswith("statistical_run_id:"))
        self.assertEqual(first_id, second_id)


if __name__ == "__main__":
    unittest.main()
