from datetime import datetime, timezone
import unittest

from mgx.session_calendar import (
    SessionCalendarError, SessionDefinition, evaluate_sessions,
)


class SessionCalendarTests(unittest.TestCase):
    def session(self, **kwargs):
        values = dict(
            session_id="new-york", timezone_name="America/New_York",
            weekdays=(0, 1, 2, 3, 4), open_local="09:30",
            close_local="16:00", version="2026.1",
        )
        values.update(kwargs)
        return SessionDefinition(**values)

    def test_dst_summer_uses_iana_offset(self):
        session = self.session()
        self.assertTrue(session.is_open(datetime(2026, 7, 6, 14, 0, tzinfo=timezone.utc)))
        self.assertFalse(session.is_open(datetime(2026, 7, 6, 13, 0, tzinfo=timezone.utc)))

    def test_dst_winter_uses_iana_offset(self):
        session = self.session()
        self.assertTrue(session.is_open(datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)))
        self.assertFalse(session.is_open(datetime(2026, 1, 5, 14, 0, tzinfo=timezone.utc)))

    def test_close_is_exclusive(self):
        session = self.session()
        self.assertFalse(session.is_open(datetime(2026, 7, 6, 20, 0, tzinfo=timezone.utc)))

    def test_overnight_session_checks_previous_local_date(self):
        session = self.session(
            session_id="tokyo", timezone_name="Asia/Tokyo",
            weekdays=(0,), open_local="22:00", close_local="02:00",
        )
        self.assertTrue(session.is_open(datetime(2026, 1, 5, 16, 59, tzinfo=timezone.utc)))

    def test_holiday_excludes_session_start_date(self):
        session = self.session(holidays=("2026-07-06",))
        self.assertFalse(session.is_open(datetime(2026, 7, 6, 14, 0, tzinfo=timezone.utc)))

    def test_naive_evaluation_time_rejected(self):
        with self.assertRaisesRegex(SessionCalendarError, "timezone_aware"):
            self.session().is_open(datetime(2026, 7, 6, 14, 0))

    def test_invalid_timezone_and_weekday_rejected(self):
        with self.assertRaisesRegex(SessionCalendarError, "iana_timezone"):
            self.session(timezone_name="Not/AZone").validate()
        with self.assertRaisesRegex(SessionCalendarError, "weekday_out_of_range"):
            self.session(weekdays=(7,)).validate()

    def test_nonexistent_dst_boundary_rejected_on_affected_date(self):
        session = self.session(
            session_id="dst-edge", timezone_name="America/New_York",
            weekdays=(6,), open_local="02:30", close_local="04:00",
        )
        with self.assertRaisesRegex(SessionCalendarError, "ambiguous_or_nonexistent"):
            session.is_open(datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc))

    def test_ambiguous_dst_boundary_requires_correct_fold(self):
        session = self.session(
            session_id="dst-fold", timezone_name="America/New_York",
            weekdays=(6,), open_local="01:30", close_local="03:00",
        )
        with self.assertRaisesRegex(SessionCalendarError, "ambiguous_or_nonexistent"):
            session.is_open(datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc))
        explicit = SessionDefinition(
            session_id="dst-fold", timezone_name="America/New_York",
            weekdays=(6,), open_local="01:30", close_local="03:00",
            version="2026.1", open_fold=1,
        )
        self.assertTrue(explicit.is_open(datetime(2026, 11, 1, 6, 45, tzinfo=timezone.utc)))

    def test_fold_one_is_ignored_when_boundary_is_not_ambiguous(self):
        session = self.session(open_fold=1)
        self.assertTrue(session.is_open(datetime(2026, 7, 6, 14, 0, tzinfo=timezone.utc)))

    def test_fold_boolean_is_rejected(self):
        with self.assertRaisesRegex(SessionCalendarError, "dst_fold_must_be_none_zero_or_one"):
            self.session(open_fold=True).validate()

    def test_definition_types_and_strict_holiday_format_are_validated(self):
        with self.assertRaisesRegex(SessionCalendarError, "session_id_and_version_required"):
            self.session(session_id=None).validate()
        with self.assertRaisesRegex(SessionCalendarError, "weekdays_must_be_nonempty_tuple"):
            self.session(weekdays=[0, 1, 2, 3, 4]).validate()
        with self.assertRaisesRegex(SessionCalendarError, "holiday_must_use_yyyy_mm_dd"):
            self.session(holidays=("20260706",)).validate()

    def test_evaluator_rejects_non_definition_and_non_datetime(self):
        with self.assertRaisesRegex(SessionCalendarError, "definitions_must_be_session_definitions"):
            evaluate_sessions([object()], datetime(2026, 7, 6, 14, 0, tzinfo=timezone.utc))
        with self.assertRaisesRegex(SessionCalendarError, "timezone_aware"):
            evaluate_sessions([], "2026-07-06T14:00:00Z")

    def test_snapshot_is_deterministic_and_rejects_duplicate_ids(self):
        at = datetime(2026, 7, 6, 14, 0, tzinfo=timezone.utc)
        definition = self.session()
        snapshot = evaluate_sessions([definition], at)
        self.assertEqual(snapshot.open_session_ids, ("new-york",))
        self.assertEqual(snapshot.as_of_utc, "2026-07-06T14:00:00Z")
        with self.assertRaisesRegex(SessionCalendarError, "duplicate_session_id"):
            evaluate_sessions([definition, definition], at)


if __name__ == "__main__":
    unittest.main()
