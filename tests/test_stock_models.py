"""Mô hình «chứng khoán»: không nhìn trước, kiểm định hiệu chỉnh đúng, Holm, chọn mô hình lồng, lưu giữ bản đầu."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from xsxs import db
from xsxs import stock_models as sm


def _random_problem(seed: int, T: int = 160, N: int = 20, k_draw: int = 4, k: int = 3) -> sm.Problem:
    rng = np.random.default_rng(seed)
    C = np.zeros((T, N))
    for t in range(T):
        C[t, rng.choice(N, k_draw, replace=False)] = 1
    ids = [f"{i:05d}" for i in range(1, T + 1)]
    return sm.Problem("mega", "test", [C], [k], [""], ids, ids, min_hist=60)


class TestNoLookahead(unittest.TestCase):
    def test_scores_use_only_past_rows(self):
        rng = np.random.default_rng(1)
        T, N, cut = 220, 15, 150
        C = (rng.random((T, N)) < 0.3).astype(float)
        C2 = C.copy()
        C2[cut:] = (rng.random((T - cut, N)) < 0.7).astype(float)  # tương lai khác hẳn
        a = sm.model_scores(C, 60)
        b = sm.model_scores(C2, 60)
        for m in sm.BASE_MODELS + ("ensemble",):
            np.testing.assert_allclose(a[m][: cut + 1], b[m][: cut + 1], err_msg=m, atol=1e-9)
            self.assertFalse(np.allclose(a[m][cut + 5:], b[m][cut + 5:]), m)

    def test_nested_best_is_past_only(self):
        p1 = _random_problem(3, T=200)
        p2 = _random_problem(3, T=200)
        cut = 150
        rng = np.random.default_rng(9)
        p2.subs[0][cut:] = 0
        for t in range(cut, 200):
            p2.subs[0][t, rng.choice(20, 4, replace=False)] = 1
        r1, r2 = sm.evaluate(p1), sm.evaluate(p2)
        start = 200 - r1.n_trials
        upto = cut - start + 1  # các lượt thử tới kỳ cut (chọn ở kỳ cut chỉ dùng kỳ < cut)
        self.assertEqual(r1.extra["choice"][:upto], r2.extra["choice"][:upto])
        # chọn ở mỗi kỳ đúng là mô hình có tổng trúng cao nhất trên các kỳ trước
        th = r1.extra["trial_hits"]
        cand = sm.BASE_MODELS + ("ensemble",)
        cum = {m: 0.0 for m in cand}
        for i, ch in enumerate(r1.extra["choice"]):
            best = max(cum.values())
            leaders = [m for m in cand if cum[m] == best]
            self.assertIn(ch, leaders)
            self.assertEqual(th["best_past"][i], th[ch][i])
            for m in cand:
                cum[m] += th[m][i]


class TestCalibration(unittest.TestCase):
    def test_false_positive_rate_near_alpha(self):
        """Dữ liệu ngẫu nhiên thuần: p < 0,05 chỉ khoảng 5% số lần, Holm thì gần như không bao giờ."""
        n, raw_fp, holm_fp = 120, 0, 0
        for s in range(n):
            r = sm.evaluate(_random_problem(1000 + s))
            e = r.row("ensemble")
            raw_fp += e.p < 0.05
            holm_fp += any(x.verdict == sm.VERDICT_REAL for x in r.rows if x.key in sm.TESTED)
        self.assertLess(raw_fp / n, 0.13)
        self.assertGreater(raw_fp / n, 0.0)
        self.assertLessEqual(holm_fp / n, 0.10)

    def test_z_variance_exact_for_random_picks(self):
        r = sm.evaluate(_random_problem(77, T=400))
        rnd = r.row("random")
        self.assertAlmostEqual(rnd.chance, 3 * 4 / 20, places=9)
        self.assertLess(abs(rnd.z), 4)

    def test_signal_is_detected(self):
        """Nếu thật sự có số «nóng» bền vững, mô hình phải phát hiện và Holm vẫn đạt."""
        rng = np.random.default_rng(5)
        T, N = 400, 20
        p = np.full(N, 0.15)
        p[:3] = 0.6
        C = (rng.random((T, N)) < p).astype(float)
        ids = [str(i) for i in range(T)]
        r = sm.evaluate(sm.Problem("mega", "sig", [C], [3], [""], ids, ids, min_hist=60))
        self.assertEqual(r.row("ewma").verdict, sm.VERDICT_REAL)
        self.assertEqual(r.row("ensemble").verdict, sm.VERDICT_REAL)


class TestHolm(unittest.TestCase):
    def test_known_values(self):
        adj = sm.holm([0.01, 0.04, 0.03, 0.005])
        np.testing.assert_allclose(adj, [0.03, 0.06, 0.06, 0.02])

    def test_monotone_and_capped(self):
        adj = sm.holm([0.5, 0.9, 0.2])
        self.assertTrue(all(a <= 1.0 for a in adj))
        np.testing.assert_allclose(adj, [1.0, 1.0, 0.6])


class TestSaveKeepFirst(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = db.connect(Path(self.tmp.name) / "t.db")
        rng = np.random.default_rng(2)
        d = date(2020, 1, 1)
        for i in range(1, 181):
            nums = sorted(int(x) for x in rng.choice(45, 6, replace=False) + 1)
            self.c.execute("INSERT INTO mega645(draw_id, draw_date, n1,n2,n3,n4,n5,n6, source, fetched_at) "
                           "VALUES (?,?,?,?,?,?,?,?,?,?)", [f"{i:05d}", d.isoformat()] + nums + ["t", "t"])
            d += timedelta(days=2)
        self.c.commit()
        sm.clear_cache()

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_keep_first(self):
        res = sm.compute(self.c, "mega")
        self.assertEqual(len(res.rows), len(sm.ALL_ROWS))
        info, ok = sm.save_ensemble(self.c, res)
        self.assertTrue(ok)
        self.assertEqual(info.target_draw, "00181")
        self.assertEqual(len(info.predicted), 6)
        # lần tính sau (dù bộ số khác) không ghi đè
        res.rows[[r.key for r in res.rows].index("ensemble")].picks = [["01", "02", "03", "04", "05", "06"]]
        _, ok2 = sm.save_ensemble(self.c, res)
        self.assertFalse(ok2)
        row = self.c.execute("SELECT predicted, model FROM prediction_log WHERE game='mega'").fetchall()
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]["model"], sm.ENS_MODEL)
        self.assertEqual(json.loads(row[0]["predicted"]), info.predicted)

    def test_cache_hit(self):
        a = sm.compute(self.c, "mega")
        b = sm.compute(self.c, "mega")
        self.assertIs(a, b)


class TestShapes(unittest.TestCase):
    def test_3d_and_gdb6_chance(self):
        p = sm.Problem("max3d", "3d", [np.full((150, 10), 2.0)] * 3, [1, 1, 1], ["a", "b", "c"],
                       [str(i) for i in range(150)], [str(i) for i in range(150)], offset=0, width=1)
        r = sm.evaluate(p)
        self.assertAlmostEqual(r.row("ensemble").chance, 6.0)
        self.assertEqual(len(r.row("ensemble").picks), 3)


@unittest.skipUnless(os.environ.get("QT_QPA_PLATFORM") == "offscreen", "cần Qt offscreen")
class TestStockPage(unittest.TestCase):
    def test_page_renders(self):
        from PySide6.QtWidgets import QApplication

        from xsxs.ui.stock_page import StockModelPage

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.db"
            c = db.connect(path)
            rng = np.random.default_rng(4)
            d = date(2020, 1, 1)
            for i in range(1, 161):
                nums = sorted(int(x) for x in rng.choice(45, 6, replace=False) + 1)
                c.execute("INSERT INTO mega645(draw_id, draw_date, n1,n2,n3,n4,n5,n6, source, fetched_at) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?)", [f"{i:05d}", d.isoformat()] + nums + ["t", "t"])
                d += timedelta(days=2)
            c.commit()
            c.close()
            sm.clear_cache()
            page = StockModelPage(str(path), "mega")
            page.ensure_computed()
            page.wait_all()
            app.processEvents()
            self.assertEqual(page.table.rowCount(), len(sm.ALL_ROWS))
            self.assertIn("Kết luận nhanh", page.banner.text())
            page.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
