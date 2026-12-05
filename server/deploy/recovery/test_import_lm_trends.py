import unittest

from import_lm_trends import build_sql


class ImportTests(unittest.TestCase):
    def bundle(self):
        return {
            "start": "2026-11-28T00:00:00",
            "end": "2026-11-30T00:00:00",
            "timezone": "Europe/Moscow",
            "metadata": [
                {"id": 4, "object": 65827, "resolution": 60, "aggregation": "AVERAGE", "units": "W"}
            ],
            "response": [
                {
                    "id": 4,
                    "aggregation": "AVERAGE",
                    "counter": False,
                    "data": [12.5] + [None] * 23 + [0, 12.5] + [None] * 22,
                }
            ],
        }

    def test_preserves_null_gaps_zero_and_bucket_semantics(self):
        sql = build_sql(self.bundle())
        self.assertIn("'32/1/35'", sql)
        self.assertIn("'2026-11-29T00:00:00+03:00','2026-11-29T01:00:00+03:00','AVERAGE',0", sql)
        self.assertNotIn("'2026-11-28T00:00:00+03:00','2026-11-28T01:00:00+03:00'", sql)
        self.assertEqual(sql.count("current_setting('cottage.recovery_source_sha256')"), 2)
        self.assertIn("pg_advisory_xact_lock", sql)
        self.assertIn("WHERE source='logicmachine_rrd' AND payload=", sql)
        self.assertNotIn("INSERT INTO events", sql)
        self.assertIn("ON CONFLICT DO NOTHING", sql)

    def test_rejects_other_dates_and_bad_bucket_lengths(self):
        bundle = self.bundle()
        bundle["start"] = "2026-11-27T00:00:00"
        with self.assertRaises(ValueError):
            build_sql(bundle)
        bundle = self.bundle()
        bundle["response"][0]["data"].pop()
        with self.assertRaises(ValueError):
            build_sql(bundle)


if __name__ == "__main__":
    unittest.main()
