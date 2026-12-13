from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

MT5=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(MT5))
from gold_adverse_lab import DecisionTrace, RecoveryGate, synthetic_drill, verify_trace


class GoldAdverseTests(unittest.TestCase):
    def setUp(self):
        self.report=synthetic_drill()
        self.rows=self.report["journal"]
        self.head=self.report["checkpoint_candidate_for_external_custody"]
        self.run=self.head["run_id"]

    def test_bad_day_scenarios_wait_and_fresh_breakout_is_research_only(self):
        expected={
            "COLD_START":"WAITING_FOR_TWO_NEW_HEALTHY_CLOSES",
            "DISCONNECTED":"FEED_UNAVAILABLE",
            "OLD_AFTER_RECONNECT":"DUPLICATE_OR_OLDER_CLOSE",
            "MISSING_BAR":"INVALID_OR_INCOMPLETE_BARS",
            "HIGH_COST":"EXCESSIVE_OR_UNKNOWN_COST_OR_FLAT_VOLATILITY",
            "NEWS_UNKNOWN":"NEWS_BLOCKED_OR_UNKNOWN",
            "FIRST_NEW_RECOVERY_BAR":"WAITING_FOR_TWO_NEW_HEALTHY_CLOSES",
            "DUPLICATE_RECOVERY_BAR":"DUPLICATE_OR_OLDER_CLOSE",
        }
        seen=dict(zip(self.report["scenario_labels"],[r["decision"] for r in self.rows],strict=True))
        for label,code in expected.items():
            self.assertEqual(seen[label]["verdict"],"NO_TRADE")
            self.assertIn(code,seen[label]["reason_codes"])
            self.assertEqual(seen[label]["research_pattern_ids"],[])
        self.assertEqual(seen["SECOND_NEW_RECOVERY_BAR"]["state"],"READY")
        self.assertEqual(seen["FRESH_BREAKOUT"]["research_pattern_ids"],["RANGE_BREAKOUT"])
        self.assertTrue(all(not r["execution_allowed"] and not r["promotion_allowed"] for r in seen.values()))

    def test_journal_snapshot_is_repeatable_and_evidence_only_hashed(self):
        self.assertEqual(synthetic_drill(),self.report)
        self.assertEqual(verify_trace(self.rows,self.head,self.run)["verified_records"],11)
        row=self.rows[-1]["decision"]
        self.assertRegex(row["evidence_sha256"],r"^[a-f0-9]{64}$")
        self.assertNotIn("bars",row)

    def test_valid_tail_deletion_context_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"record count"):
            verify_trace(self.rows[:-1],self.head,self.run)
        # A writer can make a new candidate for a shorter file; it isn't
        # equivalent to the previously retained expected checkpoint.
        truncated={"run_id":self.run,"count":len(self.rows)-1,"head_sha256":self.rows[-2]["record_sha256"]}
        self.assertNotEqual(truncated,self.head)

    def test_change_reorder_and_rewrite_rejected_by_retained_head(self):
        changed=deepcopy(self.rows)
        changed[2]["decision"]["reason_codes"]=[]
        with self.assertRaisesRegex(ValueError,"record changed"):
            verify_trace(changed,self.head,self.run)
        changed[0],changed[1]=changed[1],changed[0]
        with self.assertRaisesRegex(ValueError,"structure"):
            verify_trace(changed,self.head,self.run)
        rewrite=DecisionTrace(self.run)
        for i,row in enumerate(self.rows):
            decision=deepcopy(row["decision"])
            if i==0: decision["reason_codes"]=[]
            rewrite.append(decision)
        with self.assertRaisesRegex(ValueError,"head differs"):
            verify_trace(rewrite.snapshot(),self.head,self.run)

    def test_cannot_verify_missing_checkpoint_or_wrong_run(self):
        for head,run in ((None,self.run),(self.head,"another-run"),
                         ({**self.head,"count":True},self.run)):
            with self.assertRaises(ValueError):
                verify_trace(self.rows,head,run)

    def test_broken_evaluation_clock_blocks_and_disconnect_is_strict(self):
        gate=RecoveryGate()
        d=gate.check(observed_at_utc="2025-02-03T12:00:00Z",feed_connected=1,case={})
        self.assertEqual(d["reason_codes"],["FEED_UNAVAILABLE"])
        d=gate.check(observed_at_utc="2025-02-03T11:00:00Z",feed_connected=True,case={})
        self.assertEqual(d["reason_codes"],["NON_MONOTONIC_EVALUATION_CLOCK"])
        self.assertEqual(d["state"],"RECOVERY_REQUIRED")

    def test_cli_matches_separate_head_and_rejects_embedded_or_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            trace,head=root/"trace.json",root/"head.json"
            trace.write_text(json.dumps(self.report))
            head.write_text(json.dumps(self.head))
            base=[sys.executable,str(MT5/"gold_adverse_lab.py"),"verify","--report",str(trace),
                  "--run-id",self.run,"--trusted-head"]
            ok=subprocess.run([*base,str(head)],capture_output=True,check=True)
            self.assertEqual(json.loads(ok.stdout)["verified_records"],11)
            bad=subprocess.run([*base,str(trace)],capture_output=True)
            self.assertEqual(bad.returncode,2)
            self.assertFalse(bad.stdout)
            self.report["journal"].pop()
            trace.write_text(json.dumps(self.report))
            bad=subprocess.run([*base,str(head)],capture_output=True)
            self.assertEqual(bad.returncode,2)
            self.assertIn(b"retained checkpoint",bad.stderr)
