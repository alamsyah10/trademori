from datetime import datetime, date, time
from unittest import TestCase
from trademori.coverage import audit, index_bars
from trademori.model import Bar, STEP


class CoverageTests(TestCase):
    def test_distinguishes_missing_and_zero_across_jst_day(self):
        day = date(2026, 1, 2)
        start = datetime.combine(day, time(8))
        bars = [Bar.parse(start+i*STEP, [100]*4+[0 if i in (-1, 7) else 1])
                for i in range(-60,24) if i not in (-60, 23)]
        r = audit(index_bars(bars), [day], 8)
        self.assertEqual(r["eligible"], 0)
        self.assertEqual(set(r["excluded"][0]["reasons"]),
                         {"warmup_missing","warmup_zero_volume","session_missing","session_zero_volume"})
        with self.assertRaisesRegex(ValueError, "Duplikat"):
            index_bars(bars+[bars[-1]])
