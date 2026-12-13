import unittest
from mgx.market_halls import HALLS, ResearchJob, WorkStatus, route_research_job, shard_for_instrument, validate_halls

class MarketHallTests(unittest.TestCase):
    def setUp(self):
        self.job=ResearchJob("job-1","H01","EURUSD","H1","2026-12-04T10:00:00Z","ds-1","src-1","PASS",("D01","D02"),provided_data_fields=("bid","ask","timestamp_utc","venue","contract_spec"))
    def test_six_unique_halls(self):
        self.assertEqual(len(HALLS),6)
        self.assertEqual(validate_halls(),())
    def test_valid_job_accepted_as_research_only(self):
        self.assertEqual(route_research_job(self.job,active_load=0,available_departments=("D01","D02"))[0],WorkStatus.ACCEPTED)
    def test_quality_gate_blocks_job(self):
        bad=ResearchJob("j","H01","EURUSD","H1","2026-12-04T10:00:00Z","ds","src","QUARANTINE",("D01",),provided_data_fields=("bid","ask","timestamp_utc","venue","contract_spec"))
        self.assertEqual(route_research_job(bad,active_load=0,available_departments=("D01",))[0],WorkStatus.BLOCKED)
    def test_capacity_queues_job(self):
        self.assertEqual(route_research_job(self.job,active_load=100,available_departments=("D01","D02"))[0],WorkStatus.QUEUED)
    def test_unauthorized_department_rejected(self):
        bad=ResearchJob("j","H01","EURUSD","H1","2026-12-04T10:00:00Z","ds","src","PASS",("D08",),provided_data_fields=("bid","ask","timestamp_utc","venue","contract_spec"))
        self.assertEqual(route_research_job(bad,active_load=0,available_departments=("D08",))[0],WorkStatus.REJECTED)
    def test_missing_department_blocks(self):
        self.assertEqual(route_research_job(self.job,active_load=0,available_departments=("D01",))[0],WorkStatus.BLOCKED)
    def test_missing_hall_data_fields_blocks_route(self):
        bad=ResearchJob("j","H01","EURUSD","H1","2026-12-04T10:00:00Z","ds","src","PASS",("D01",),provided_data_fields=("bid","ask"))
        status, reasons=route_research_job(bad,active_load=0,available_departments=("D01",))
        self.assertEqual(status,WorkStatus.BLOCKED)
        self.assertIn("required_hall_data_fields_missing",reasons)

    def test_non_utc_timestamp_rejected(self):
        bad=ResearchJob("j","H01","EURUSD","H1","2026-12-04T10:00:00+02:00","ds","src","PASS",("D01",),provided_data_fields=("bid","ask","timestamp_utc","venue","contract_spec"))
        self.assertEqual(route_research_job(bad,active_load=0,available_departments=("D01",))[0],WorkStatus.REJECTED)

    def test_boolean_active_load_rejected(self):
        self.assertEqual(route_research_job(self.job,active_load=True,available_departments=("D01","D02"))[0],WorkStatus.REJECTED)

    def test_shard_stable_and_bounded(self):
        self.assertEqual(shard_for_instrument("EURUSD",16),shard_for_instrument("EURUSD",16))
        self.assertLess(shard_for_instrument("EURUSD",16),16)
    def test_invalid_shard_count_rejected(self):
        with self.assertRaises(ValueError): shard_for_instrument("EURUSD",0)

if __name__=="__main__": unittest.main()
