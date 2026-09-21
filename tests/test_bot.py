import unittest
from datetime import datetime, timezone

from bot import next_schedule_time, parse_owner_ids, parse_schedule_slots


class OwnerSecurityTests(unittest.TestCase):
    def test_parses_multiple_owner_ids(self):
        self.assertEqual(parse_owner_ids("123, 456"), {123, 456})

    def test_empty_owner_list_is_closed_by_default(self):
        self.assertEqual(parse_owner_ids(None), set())

    def test_rejects_invalid_owner_ids(self):
        with self.assertRaisesRegex(ValueError, "OWNER_USER_IDS"):
            parse_owner_ids("123,ahmed")

    def test_rejects_non_positive_owner_ids(self):
        with self.assertRaisesRegex(ValueError, "OWNER_USER_IDS"):
            parse_owner_ids("-1")


class SchedulingTests(unittest.TestCase):
    def test_normalizes_posting_times(self):
        self.assertEqual(parse_schedule_slots("9:00, 16:30"), ["09:00", "16:30"])

    def test_rejects_times_with_seconds(self):
        with self.assertRaisesRegex(ValueError, "ميعاد نشر"):
            parse_schedule_slots("10:00:30")

    def test_schedules_next_configured_slot_today(self):
        now = datetime(2026, 9, 21, 8, 0, tzinfo=timezone.utc)
        scheduled = next_schedule_time(now, ["10:00", "16:00"])

        self.assertEqual(scheduled, datetime(2026, 9, 21, 10, 0, tzinfo=timezone.utc))

    def test_rolls_to_first_slot_tomorrow(self):
        now = datetime(2026, 9, 21, 20, 0, tzinfo=timezone.utc)
        scheduled = next_schedule_time(now, ["10:00", "16:00"])

        self.assertEqual(scheduled, datetime(2026, 9, 22, 10, 0, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
