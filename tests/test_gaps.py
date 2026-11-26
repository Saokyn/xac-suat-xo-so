# -*- coding: utf-8 -*-
"""Kiểm tra phát hiện lỗ dữ liệu trên bản sao CSDL (xoá vài dòng)."""
from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "xsxs-seed.db"


class GapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="xsxs-gap-"))
        cls.db = cls.tmp / "copy.db"
        shutil.copy2(SEED, cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _conn(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from xsxs.db import connect
        return connect(self.db)

    def test_seed_complete_as_of_last_known(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from xsxs.gaps import mega_gaps, xsmn_gaps
        # Chốt đến ngày cuối trong seed, không phụ thuộc "hôm nay"
        conn = self._conn()
        try:
            last_m = date.fromisoformat(
                conn.execute("SELECT MAX(draw_date) FROM mega645").fetchone()[0]
            )
            last_n = date.fromisoformat(
                conn.execute("SELECT MAX(draw_date) FROM xsmn_day").fetchone()[0]
            )
            mg = mega_gaps(conn, until=last_m)
            mn = xsmn_gaps(conn, until=last_n)
            self.assertEqual(mg, [], f"seed Mega thiếu: {mg[:10]}")
            self.assertEqual(mn, [], f"seed MN thiếu: {mn[:5]}")
        finally:
            conn.close()

    def test_deleted_mega_and_mn_rows_are_detected(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from xsxs.gaps import mega_gaps, xsmn_gaps

        work = self.tmp / "holes.db"
        shutil.copy2(self.db, work)
        conn = sqlite3.connect(str(work))
        conn.row_factory = sqlite3.Row
        try:
            # Xoá một kỳ Mega có thật (không phải ngày nghỉ)
            conn.execute("DELETE FROM mega645 WHERE draw_date='2026-11-20'")  # Friday
            # Xoá một đài miền Nam một ngày thường (Thứ 5 26/11/2026: AG, BTH, TN)
            conn.execute("DELETE FROM xsmn_prize WHERE draw_date='2026-11-26' AND station_code='AG'")
            conn.execute("DELETE FROM xsmn_draw WHERE draw_date='2026-11-26' AND station_code='AG'")
            conn.commit()
            # dùng xsxs.db.connect? schema already there; wrap via connect
        finally:
            conn.close()

        from xsxs.db import connect
        conn = connect(work)
        try:
            last_m = date(2026, 11, 25)
            last_n = date(2026, 11, 26)
            mg = mega_gaps(conn, until=last_m)
            mn = xsmn_gaps(conn, until=last_n)
            self.assertIn(date(2026, 11, 20), mg)
            days = {d: st for d, st in mn}
            self.assertIn(date(2026, 11, 26), days)
            self.assertIn("AG", days[date(2026, 11, 26)])
        finally:
            conn.close()

    def test_covid_and_tet_not_missing(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from xsxs.gaps import mega_gaps, xsmn_gaps
        from xsxs.calendar_mega import is_mega_no_draw
        from xsxs.xsmn_calendar import is_xsmn_no_draw

        self.assertTrue(is_mega_no_draw(date(2020, 4, 8)))
        self.assertTrue(is_mega_no_draw(date(2025, 1, 29)))  # Tết
        self.assertTrue(is_xsmn_no_draw(date(2020, 4, 15)))
        self.assertTrue(is_xsmn_no_draw(date(2021, 8, 1)))
        # Mega không quay Thứ Ba / Năm
        from xsxs.calendar_mega import is_scheduled_mega_weekday
        self.assertFalse(is_scheduled_mega_weekday(date(2026, 11, 24)))  # Tue
        self.assertFalse(is_scheduled_mega_weekday(date(2026, 11, 26)))  # Thu
        self.assertTrue(is_scheduled_mega_weekday(date(2026, 11, 25)))  # Wed

        conn = self._conn()
        try:
            mg = mega_gaps(conn, until=date(2026, 11, 25))
            mn = xsmn_gaps(conn, until=date(2026, 11, 26))
            no_draw_mega = {date(2020, 4, 8), date(2021, 8, 1), date(2025, 1, 29)}
            self.assertTrue(no_draw_mega.isdisjoint(set(mg)))
            mn_days = {d for d, _ in mn}
            self.assertNotIn(date(2020, 4, 15), mn_days)
            self.assertNotIn(date(2021, 8, 1), mn_days)
        finally:
            conn.close()

    def test_cutoff_mega_before_1830_excludes_today(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from xsxs.vn_time import VN_TZ, last_complete_mega_date, last_complete_xsmn_date
        wed = datetime(2026, 11, 25, 18, 0, tzinfo=VN_TZ)
        self.assertEqual(last_complete_mega_date(wed), date(2026, 11, 24))
        after = datetime(2026, 11, 25, 18, 30, tzinfo=VN_TZ)
        self.assertEqual(last_complete_mega_date(after), date(2026, 11, 25))
        noon = datetime(2026, 11, 26, 16, 0, tzinfo=VN_TZ)
        self.assertEqual(last_complete_xsmn_date(noon), date(2026, 11, 25))
        eve = datetime(2026, 11, 26, 16, 30, tzinfo=VN_TZ)
        self.assertEqual(last_complete_xsmn_date(eve), date(2026, 11, 26))


if __name__ == "__main__":
    unittest.main()
