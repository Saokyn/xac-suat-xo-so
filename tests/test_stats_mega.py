"""Chi-bình phương, gap, cặp/bộ ba — tính từ dữ liệu, không bịa số."""
from __future__ import annotations

import sqlite3
import unittest

from xsxs.stats_mega import (
    build_mega_stats,
    chi2_sf,
    chi_square_uniform,
    number_gaps,
    top_combos,
)


class TestChi2(unittest.TestCase):
    def test_known_quantiles(self):
        # P(χ²_1 ≥ 3.841) ≈ 0.05
        self.assertAlmostEqual(chi2_sf(3.841458820694124, 1), 0.05, places=3)
        # P(χ²_44 ≥ 60.481) ≈ 0.05 (quantile 0.95, df=44)
        self.assertAlmostEqual(chi2_sf(60.48088658233644, 44), 0.05, places=3)
        self.assertAlmostEqual(chi2_sf(0, 44), 1.0)
        # kỳ vọng đúng đều → χ²=0, p=1
        r = chi_square_uniform([6] * 45, n_draws=45)  # expected = 45*6/45 = 6
        self.assertAlmostEqual(r["chi2"], 0.0, places=9)
        self.assertGreater(r["p_value"], 0.999)
        self.assertIn("biến thiên ngẫu nhiên thông thường", r["sentence"])


class TestCombosAndGaps(unittest.TestCase):
    def _rows(self):
        # 3 kỳ giả: số 1 xuất hiện cả 3, số 45 chỉ kỳ đầu (cũ nhất)
        rows = [
            {"draw_id": "00003", "draw_date": "2026-01-08", "n1": 1, "n2": 2, "n3": 3, "n4": 4, "n5": 5, "n6": 6},
            {"draw_id": "00002", "draw_date": "2026-01-06", "n1": 1, "n2": 7, "n3": 8, "n4": 9, "n5": 10, "n6": 11},
            {"draw_id": "00001", "draw_date": "2026-01-04", "n1": 1, "n2": 12, "n3": 13, "n4": 14, "n5": 15, "n6": 45},
        ]
        return rows  # newest first

    def test_gaps(self):
        g = {r["number"]: r for r in number_gaps(self._rows())}
        self.assertEqual(g[1]["gap"], 0)
        self.assertEqual(g[6]["gap"], 0)
        self.assertEqual(g[11]["gap"], 1)
        self.assertEqual(g[45]["gap"], 2)
        self.assertEqual(g[44]["gap"], 3)  # chưa từng về
        self.assertEqual(g[45]["last_date"], "2026-01-04")

    def test_pairs(self):
        # cặp 1-2 chỉ ở kỳ mới nhất
        pairs = dict(top_combos(self._rows(), 2, 20))
        self.assertEqual(pairs[(1, 2)], 1)
        # 1 xuất hiện 3 kỳ nhưng ghép với số khác nhau


class TestBuildFromDb(unittest.TestCase):
    def test_build(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE mega645 (
              draw_id TEXT PRIMARY KEY,
              draw_date TEXT,
              n1 INT, n2 INT, n3 INT, n4 INT, n5 INT, n6 INT,
              jackpot TEXT, source TEXT, fetched_at TEXT
            );
            """
        )
        # 2 kỳ
        conn.execute(
            "INSERT INTO mega645 VALUES ('00001','2016-07-20',1,2,3,4,5,6,NULL,'t',NULL)"
        )
        conn.execute(
            "INSERT INTO mega645 VALUES ('00002','2016-07-22',1,7,8,9,10,11,NULL,'t',NULL)"
        )
        st = build_mega_stats(conn)
        self.assertEqual(st["n"], 2)
        self.assertEqual(st["latest_numbers"], [1, 7, 8, 9, 10, 11])
        self.assertEqual(st["most"]["number"], 1)
        self.assertEqual(st["most"]["count"], 2)
        self.assertAlmostEqual(st["expected"], 2 * 6 / 45.0)
        self.assertTrue(st["pairs"])
        self.assertEqual(st["gaps"][0]["number"], 12)  # first missing, gap=2, sorted by gap then number
        self.assertIn("chi-bình phương", st["chi"]["sentence"])
        conn.close()


if __name__ == "__main__":
    unittest.main()
