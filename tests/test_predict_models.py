# -*- coding: utf-8 -*-
"""Kiểm ba mô hình mới (chu kỳ, theo thứ, theo đài) cộng tổng xác suất = 1."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.predict import (
    MODEL_KEYS,
    MODEL_KEYS_MEGA,
    shrink_to_global,
    gap_probs_from_state,
    _models_for_events,
    _walk_forward,
    _hit_set,
)


class NewModelTests(unittest.TestCase):
    def test_shrink_does_not_blow_up(self):
        # một lần đếm 1 trên 45 số, co về đều: không thể gần 1.0
        counts = np.zeros(45)
        counts[0] = 1.0
        global_p = np.full(45, 1.0 / 45)
        p = shrink_to_global(counts, global_p, alpha=24.0)
        self.assertAlmostEqual(float(p.sum()), 1.0, places=9)
        self.assertLess(float(p[0]), 0.08)
        self.assertGreater(float(p[0]), float(global_p[0]))

    def test_gap_and_models_sum_to_one(self):
        # 30 kỳ giả Mega
        rng = np.random.default_rng(0)
        events = [sorted(rng.choice(np.arange(1, 46), size=6, replace=False).tolist()) for _ in range(40)]
        dates = ["2026-01-07", "2026-01-09", "2026-01-11"] * 14
        dates = dates[:40]
        models, wd, st = _models_for_events(events, 45, 1, 6, dates=dates, stations=None, keys=MODEL_KEYS_MEGA)
        for key, m in models.items():
            s = float(np.sum(m.probs))
            self.assertAlmostEqual(s, 1.0, places=8, msg=key)
            self.assertEqual(len(m.top), 6)
        self.assertIn("gap", models)
        self.assertIn("weekday", models)
        self.assertTrue(wd)

    def test_walk_forward_has_new_keys(self):
        rng = np.random.default_rng(1)
        events = [sorted(rng.choice(np.arange(1, 46), size=6, replace=False).tolist()) for _ in range(150)]
        dates = []
        # lặp Tư/Sáu/CN
        base = ["2020-01-01", "2020-01-03", "2020-01-05"]  # Wed Fri Sun
        from datetime import date, timedelta
        d0 = date(2020, 1, 1)
        # actually 2020-01-01 was Wednesday
        for i in range(150):
            dates.append((d0 + timedelta(days=i)).isoformat())
        rows = _walk_forward(
            events, 45, 1, 6, min_hist=30, hit_fn=_hit_set,
            dates=dates, stations=None, keys=MODEL_KEYS_MEGA,
        )
        keys = [r.key for r in rows]
        self.assertEqual(keys, list(MODEL_KEYS_MEGA))
        for r in rows:
            self.assertGreater(r.opportunities, 0)
            self.assertGreaterEqual(r.p_value, 0.0)
            self.assertLessEqual(r.p_value, 1.0)


if __name__ == "__main__":
    unittest.main()
