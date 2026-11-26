# -*- coding: utf-8 -*-
"""Ánh xạ đài theo thứ: suy ra từ DB, ngưỡng loại lệch, lịch dự phòng, Mega Tư/Sáu/CN."""
from __future__ import annotations

import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.predict import filter_source_rows, load_predict_source
from xsxs.weekday_map import (
    FALLBACK_STATIONS_BY_WEEKDAY,
    MEGA_WEEKDAYS,
    MIN_DRAWS,
    SHARE,
    load_schedule,
    mega_weekdays_from_dates,
    schedule_from_pairs,
)
from xsxs.xsmn_stations import CODE_TO_NAME

# Lịch thường lệ kỳ vọng (trùng lịch dự phòng).
EXPECTED = {
    0: frozenset(("HCMC", "DT", "CM")),
    1: frozenset(("BTR", "VT", "BL")),
    2: frozenset(("DN", "CT", "ST")),
    3: frozenset(("TN", "AG", "BTH")),
    4: frozenset(("VL", "BD", "TV")),
    5: frozenset(("HCMC", "LA", "BP", "HG")),
    6: frozenset(("KG", "TG", "DL")),
}


class FallbackAndRulesTests(unittest.TestCase):
    def test_fallback_matches_official_schedule(self):
        for w, expect in EXPECTED.items():
            self.assertEqual(set(FALLBACK_STATIONS_BY_WEEKDAY[w]), expect, msg=w)
        # không trùng đài giữa các thứ, trừ HCMC (Thứ 2 và Thứ 7)
        all_codes = []
        for sts in FALLBACK_STATIONS_BY_WEEKDAY.values():
            all_codes.extend(sts)
        self.assertEqual(all_codes.count("HCMC"), 2)
        others = [c for c in all_codes if c != "HCMC"]
        self.assertEqual(len(others), len(set(others)))

    def test_empty_pairs_use_fallback(self):
        sched = schedule_from_pairs([])
        self.assertEqual(sched.source, "fallback")
        self.assertEqual(sched.n_draws, 0)
        self.assertEqual(tuple(sched.stations_on(4)), FALLBACK_STATIONS_BY_WEEKDAY[4])
        self.assertEqual(sched.weekdays_for("HCMC"), (0, 5))

    def test_rare_off_day_is_anomaly_not_listed(self):
        # 100 thứ 4 + 3 thứ 6 → chỉ thứ 4
        pairs = [("2024-01-03", "ST")] * 100  # Wed 2024-01-03
        # 2024-01-05 is Friday
        pairs += [("2024-01-05", "ST")] * 3
        sched = schedule_from_pairs(pairs)
        self.assertEqual(sched.weekdays_for("ST"), (2,))
        self.assertNotIn("ST", sched.stations_on(4))
        self.assertTrue(any(st == "ST" and wd == 4 and n == 3 for st, wd, n in sched.anomalies))
        self.assertGreaterEqual(MIN_DRAWS, 1)
        self.assertGreater(SHARE, 0)
        self.assertLess(SHARE, 0.5)

    def test_hcmc_keeps_monday_and_saturday(self):
        pairs = [("2024-01-01", "HCMC")] * 50  # Monday
        pairs += [("2024-01-06", "HCMC")] * 50  # Saturday
        sched = schedule_from_pairs(pairs)
        self.assertEqual(sched.weekdays_for("HCMC"), (0, 5))
        self.assertIn("HCMC", sched.stations_on(0))
        self.assertIn("HCMC", sched.stations_on(5))
        self.assertNotIn("HCMC", sched.stations_on(4))


class MegaWeekdayTests(unittest.TestCase):
    def test_only_wed_fri_sun_and_empty_fallback(self):
        self.assertEqual(MEGA_WEEKDAYS, (2, 4, 6))
        self.assertEqual(mega_weekdays_from_dates([]), MEGA_WEEKDAYS)
        # một ngày thứ 3 lẫn vào cũng bị loại
        dates = ["2024-01-03", "2024-01-05", "2024-01-07", "2024-01-02"]
        # Wed, Fri, Sun, Tue
        self.assertEqual(mega_weekdays_from_dates(dates), (2, 4, 6))
        # chỉ có Friday trong dữ liệu
        self.assertEqual(mega_weekdays_from_dates(["2024-01-05"]), (4,))


class SeedDatabaseTests(unittest.TestCase):
    def test_seed_schedule_matches_official_and_notes_anomalies(self):
        path = ROOT / "data" / "xsxs-seed.db"
        if not path.is_file():
            self.skipTest("không có data/xsxs-seed.db")
        conn = sqlite3.connect(path)
        try:
            sched = load_schedule(conn)
        finally:
            conn.close()
        self.assertEqual(sched.source, "db")
        self.assertGreater(sched.n_draws, 10000)
        for w, expect in EXPECTED.items():
            got = set(sched.stations_on(w))
            self.assertEqual(got, expect, msg=f"{w}: {got} vs {expect}")
        self.assertEqual(sched.weekdays_for("HCMC"), (0, 5))
        self.assertEqual(sched.weekdays_for("BD"), (4,))
        self.assertEqual(sched.weekdays_for("ST"), (2,))
        # lệch đã biết trong seed
        anom = {(st, wd): n for st, wd, n in sched.anomalies}
        self.assertEqual(anom.get(("ST", 4)), 4)
        self.assertEqual(anom.get(("ST", 5)), 1)
        self.assertEqual(anom.get(("DT", 2)), 1)

    def test_friday_pool_excludes_soc_trang_anomalies(self):
        path = ROOT / "data" / "xsxs-seed.db"
        if not path.is_file():
            self.skipTest("không có data/xsxs-seed.db")
        from xsxs.db import connect
        conn = connect(path)
        try:
            sched = load_schedule(conn)
            src = load_predict_source(conn, "mn", gdb_only=True)
        finally:
            conn.close()
        allowed = sched.stations_on(4)
        self.assertEqual(set(allowed), {"BD", "VL", "TV"})
        ev, dates, stations = filter_source_rows(
            src, weekday=4, station=None, allowed_stations=allowed
        )
        self.assertTrue(stations)
        self.assertNotIn("ST", set(stations))
        self.assertEqual(set(stations), {"BD", "VL", "TV"})
        # không lọc allowed thì 4 lượt ST thứ 6 vẫn còn — đúng là ta phải lọc
        ev_all, _, st_all = filter_source_rows(src, weekday=4, station=None, allowed_stations=None)
        self.assertIn("ST", set(st_all))
        self.assertEqual(len(ev_all) - len(ev), 4)


if __name__ == "__main__":
    unittest.main()
