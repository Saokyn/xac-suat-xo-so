"""Phân tích các trò mới: chi-bình phương hiệu chỉnh, walk-forward, lịch quay, xác suất."""
from __future__ import annotations

import math
import unittest

import numpy as np

from xsxs import vl_analysis as va
from xsxs.games import GAMES, next_draw_id, next_scheduled


def _random_series(game: str, n: int, seed: int = 1):
    spec = GAMES[game]
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        if spec.with_replacement:
            nums = [int(x) for x in rng.integers(spec.offset, spec.offset + spec.n_symbols, spec.k_draw)]
        else:
            nums = sorted(int(x) + spec.offset for x in rng.choice(spec.n_symbols, spec.k_draw, replace=False))
        d = {"draw_id": f"{i + 1:05d}", "draw_date": f"2026-{1 + i // 400 % 12:02d}-{1 + i % 28:02d}",
             "slot": None, "nums": nums, "bonus": int(rng.integers(1, 13)) if spec.key == "lotto535" else None}
        rows.append(d)
    return va.series_from_draws(spec, rows)


class TestOdds(unittest.TestCase):
    def test_true_odds(self):
        self.assertEqual(math.comb(55, 6), 28_989_675)
        self.assertEqual(math.comb(35, 5) * 12, 3_895_584)
        self.assertAlmostEqual(GAMES["power655"].chance_matches, 6 * 6 / 55)
        self.assertAlmostEqual(GAMES["lotto535"].chance_matches, 5 * 5 / 35)
        # Max 3D: P(một bộ ba cố định có mặt trong 20 số) = 1 - 0.999^20
        self.assertAlmostEqual(GAMES["max3d"].p_present, 1 - 0.999 ** 20)
        self.assertAlmostEqual(GAMES["max3d"].chance_matches, 10 * (1 - 0.999 ** 20))


class TestSchedule(unittest.TestCase):
    def test_655_next_after_tuesday(self):
        self.assertEqual(next_scheduled(GAMES["power655"], "2026-12-01")[0], "2026-12-03")  # T3 → T5

    def test_535_two_slots(self):
        s = GAMES["lotto535"]
        self.assertEqual(next_scheduled(s, "2026-12-01", 0), ("2026-12-01", "21:00"))
        self.assertEqual(next_scheduled(s, "2026-12-01", 1), ("2026-12-02", "13:00"))

    def test_next_id(self):
        self.assertEqual(next_draw_id("01431"), "01432")
        self.assertEqual(next_draw_id("0304996"), "0304997")


class TestChiSquare(unittest.TestCase):
    def test_without_replacement_correction(self):
        s = _random_series("power655", 2000, seed=7)
        r = va.chi_square_counts(s)
        # dữ liệu đều thật: χ² hiệu chỉnh (N−1)/(N−k) ≈ df
        self.assertLess(abs(r["chi2"] - r["df"]) / r["df"], 0.35)
        self.assertGreater(r["p"], 0.001)

    def test_biased_detected(self):
        s = _random_series("lotto535", 800, seed=3)
        biased = [list(v) for v in s.values]
        for v in biased[:400]:
            v[0] = 1
        rows = [{"draw_id": s.ids[i], "draw_date": s.dates[i], "slot": None, "nums": biased[i], "bonus": 1}
                for i in range(s.n)]
        r = va.chi_square_counts(va.series_from_draws(GAMES["lotto535"], rows))
        self.assertLess(r["p"], 1e-6)


class TestWalkForward(unittest.TestCase):
    def test_random_data_matches_chance(self):
        s = _random_series("power655", 600, seed=11)
        rows = va.walk_forward(s)
        keys = {r.key for r in rows}
        self.assertIn("random", keys)
        for r in rows:
            self.assertEqual(r.n_trials, 600 - min(GAMES["power655"].min_hist, 200))
            self.assertAlmostEqual(r.chance_mean, 6 * 6 / 55)
            self.assertLess(abs(r.mean_hits - r.chance_mean), 0.15)

    def test_no_lookahead(self):
        # chuỗi lặp lại đúng kỳ trước: markov/recency phải bắt được → p rất nhỏ (chứng tỏ có dùng quá khứ),
        # còn random thì không
        spec = GAMES["lotto535"]
        rows = [{"draw_id": f"{i + 1:05d}", "draw_date": "2026-01-01", "slot": None,
                 "nums": [1, 2, 3, 4, 5], "bonus": 1} for i in range(300)]
        bt = {r.key: r for r in va.walk_forward(va.series_from_draws(spec, rows))}
        self.assertAlmostEqual(bt["bayes"].mean_hits, 5.0)
        self.assertLess(bt["random"].mean_hits, 1.5)

    def test_honest_line_and_p_label(self):
        self.assertEqual(va.p_label(0.047), "p = 0,047")
        s = _random_series("power655", 400, seed=5)
        a = va.analyze_series(s)
        line = va.honest_line(va.bt_row(a, "bayes"), 6)
        self.assertIn("trung bình trùng", line)
        self.assertIn("0,65", line)

    def test_next_target(self):
        s = _random_series("power655", 50)
        # _random_series dates are synthetic; just check id + 1
        t = va.next_target(s)
        self.assertEqual(t.draw_id, "00051")
        self.assertTrue(t.date)
        self.assertEqual(t.time, "18:00")


if __name__ == "__main__":
    unittest.main()
