# -*- coding: utf-8 -*-
"""Kiểm dự đoán giải Đặc biệt 6 chữ số: loại 5 chữ số, Bayes 10%, walk-forward."""
from __future__ import annotations

import sqlite3
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.predict_gdb6 import (
    FULL_RANDOM,
    MIN_HIST,
    POS_RANDOM,
    Gdb6Row,
    Gdb6Sample,
    digit_counts,
    digit_probs,
    excluded_5_note,
    load_gdb6_sample,
    make_view,
    parse_gdb_digits,
    predicted_digits,
    top_alternatives,
    walk_forward_gdb6,
)


def _row(day: str, station: str, digits: str) -> Gdb6Row:
    d = tuple(int(ch) for ch in digits)
    return Gdb6Row(day, station, date.fromisoformat(day).weekday(), d)


class ParseAndExcludeTests(unittest.TestCase):
    def test_six_digit_kept_including_leading_zero(self):
        self.assertEqual(parse_gdb_digits("058142"), (0, 5, 8, 1, 4, 2))
        self.assertEqual(parse_gdb_digits("000000"), (0, 0, 0, 0, 0, 0))

    def test_five_digit_excluded_not_padded(self):
        self.assertIsNone(parse_gdb_digits("02250"))
        self.assertIsNone(parse_gdb_digits("31246"))

    def test_invalid_rejected(self):
        self.assertIsNone(parse_gdb_digits("12"))
        self.assertIsNone(parse_gdb_digits("abcdef"))
        self.assertIsNone(parse_gdb_digits("1234567"))


class BayesAndPredictTests(unittest.TestCase):
    def test_empty_counts_are_uniform_10_percent(self):
        p = digit_probs(np.zeros((6, 10)))
        self.assertEqual(p.shape, (6, 10))
        for pos in range(6):
            self.assertAlmostEqual(float(p[pos].sum()), 1.0, places=9)
            for d in range(10):
                self.assertAlmostEqual(float(p[pos, d]), 0.1, places=9)

    def test_smoothing_toward_10_percent(self):
        counts = np.zeros((6, 10))
        counts[5, 7] = 1.0  # một lần đếm ở hàng đơn vị
        p = digit_probs(counts)
        self.assertAlmostEqual(float(p[5].sum()), 1.0, places=9)
        self.assertGreater(float(p[5, 7]), 0.1)
        self.assertLess(float(p[5, 7]), 0.25)
        self.assertLess(float(p[5, 0]), 0.1)
        # hàng khác chưa có dữ liệu vẫn 10%
        self.assertAlmostEqual(float(p[0, 3]), 0.1, places=9)

    def test_predicted_is_argmax_tie_breaks_low(self):
        probs = np.full((6, 10), 0.05)
        # hàng 0 hòa 0 và 1 — lexsort (-p, index) chọn 0
        probs[0, 0] = probs[0, 1] = 0.3
        probs[1, 9] = 0.9
        probs[2, 4] = 0.4
        probs[3, 4] = 0.4
        probs[4, 2] = 0.4
        probs[5, 8] = 0.4
        self.assertEqual(predicted_digits(probs), (0, 9, 4, 4, 2, 8))

    def test_top_alternatives_start_with_modal_number(self):
        counts = np.zeros((6, 10))
        for pos, d in enumerate((1, 2, 3, 4, 5, 6)):
            counts[pos, d] = 20
            counts[pos, (d + 1) % 10] = 8
        probs = digit_probs(counts)
        alts = top_alternatives(probs, k=5)
        self.assertEqual(len(alts), 5)
        self.assertEqual(alts[0][0], "123456")
        for i in range(1, 5):
            self.assertLess(alts[i][1], alts[0][1])
            self.assertEqual(len(alts[i][0]), 6)


class FilterAndWalkForwardTests(unittest.TestCase):
    def setUp(self):
        # Thứ 4 2020-01-01, Thứ 5 01-02; hai đài A/B
        rows = []
        d0 = date(2020, 1, 1)
        for i in range(180):
            day = (d0 + timedelta(days=i)).isoformat()
            # A: đơn vị luôn 3; B: đơn vị luôn 9; trăm nghìn xoay nhẹ
            rows.append(_row(day, "A", f"{i % 10}00003"))
            rows.append(_row(day, "B", f"{(i + 3) % 10}00009"))
        self.rows = tuple(rows)

    def test_filter_weekday_and_station_and_pool(self):
        wd0 = date(2020, 1, 1).weekday()  # Wednesday = 2
        c_all = digit_counts(self.rows)
        self.assertEqual(int(c_all[5].sum()), 360)
        c_pool = digit_counts(self.rows, weekday=wd0, station=None)
        # 180 ngày, mỗi 7 ngày một thứ 4, 2 đài → 2 * ceil
        n_wed = sum(1 for r in self.rows if r.weekday == wd0)
        self.assertEqual(int(c_pool[5].sum()), n_wed)
        c_a = digit_counts(self.rows, weekday=wd0, station="A")
        self.assertEqual(int(c_a[5, 3]), n_wed // 2)
        self.assertEqual(int(c_a[5, 9]), 0)

    def test_walk_forward_detects_constant_units(self):
        bt = walk_forward_gdb6(self.rows, weekday=None, station="A", min_hist=40)
        self.assertTrue(bt.enough)
        units = bt.positions[5]
        self.assertGreater(units.hit_rate, 0.8)
        self.assertLess(units.p_value, 1e-10)
        # hàng khác (trăm nghìn xoay 0-9) gần ngẫu nhiên hơn đơn vị
        self.assertLess(bt.positions[0].hit_rate, units.hit_rate)
        # cả 6 số hiếm
        self.assertLessEqual(bt.full_hits, bt.n_trials)
        self.assertEqual(bt.full_random, FULL_RANDOM)
        self.assertEqual(units.random_rate, POS_RANDOM)

    def test_make_view_pool_label_and_cache(self):
        sample = Gdb6Sample(
            rows=self.rows[:50],
            n_excluded_5=3,
            first_5="2008-01-01",
            last_5="2010-03-13",
            first_6="2008-01-26",
            last_6="2020-02-01",
        )
        wd = date(2020, 1, 1).weekday()
        view = make_view(sample, weekday=wd, station=None)
        self.assertIn("Tất cả đài ngày", view.filter_label)
        self.assertEqual(view.predicted, view.alternatives[0][0])
        note = excluded_5_note(sample)
        self.assertIn("không đệm", note)
        self.assertIn("5 chữ số", note)
        self.assertIn("01/01/2008", note)
        self.assertIn("13/03/2010", note)


class SeedDatabaseTests(unittest.TestCase):
    """Nếu có seed DB: đúng số GDB 5/6 chữ số đã quan sát."""

    def test_seed_excludes_five_digit_gdb(self):
        path = ROOT / "data" / "xsxs-seed.db"
        if not path.is_file():
            self.skipTest("không có data/xsxs-seed.db")
        conn = sqlite3.connect(path)
        try:
            sample = load_gdb6_sample(conn)
        finally:
            conn.close()
        self.assertEqual(sample.n_excluded_5, 1304)
        self.assertEqual(sample.n, 19980)
        self.assertEqual(sample.first_5, "2008-01-01")
        self.assertEqual(sample.last_5, "2010-03-13")
        self.assertGreaterEqual(sample.n, MIN_HIST)
        # không hàng nào còn 5 chữ số
        self.assertTrue(all(len(r.digits) == 6 for r in sample.rows))
        # HCMC có cả thứ 2 và thứ 7
        mon = date(2026, 11, 23).weekday()  # Monday
        sat = date(2026, 11, 21).weekday()
        self.assertIn("HCMC", sample.stations_on_weekday(mon))
        self.assertIn("HCMC", sample.stations_on_weekday(sat))


if __name__ == "__main__":
    unittest.main()
