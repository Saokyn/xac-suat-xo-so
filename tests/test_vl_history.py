"""Kho kỳ Vietlott mới, giới hạn Keno/Bingo, lịch sử dự đoán (giữ bản đầu, đối chiếu, tóm tắt)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from xsxs import db
from xsxs import vl_store as vs
from xsxs.games import GAMES


def _conn(tmp):
    return db.connect(Path(tmp) / "t.db")


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = _conn(self.tmp.name)

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def test_insert_no_overwrite(self):
        d = {"draw_id": "01431", "draw_date": "2026-12-01", "nums": [13, 16, 38, 40, 49, 52], "bonus": 30}
        self.assertEqual(vs.insert_vl_draw(self.c, "power655", d, "a"), "inserted")
        d2 = dict(d, nums=[1, 2, 3, 4, 5, 6])
        self.assertEqual(vs.insert_vl_draw(self.c, "power655", d2, "b"), "exists")
        got = vs.get_draw(self.c, "power655", "01431")
        self.assertEqual(got["nums"], [13, 16, 38, 40, 49, 52])
        self.assertEqual(got["bonus"], 30)

    def test_prune_relative_to_latest_data(self):
        draws = [{"draw_id": str(1000 + i), "draw_date": f"2026-11-{i:02d}", "nums": [1, 2, 3]} for i in range(1, 31)]
        vs.insert_many(self.c, "bingo18", draws, "t")
        removed = vs.prune_fast(self.c, "bingo18", 14)
        self.assertEqual(removed, 16)  # giữ 17/11 → 30/11 (14 ngày)
        self.assertEqual(vs.draw_summary(self.c, "bingo18")["n"], 14)
        self.assertEqual(vs.fast_cutoff("2026-11-30", 14), "2026-11-17")

    def test_cap_setting(self):
        self.assertEqual(vs.get_fast_cap_days(self.c), 60)
        vs.set_fast_cap_days(self.c, 90)
        self.assertEqual(vs.get_fast_cap_days(self.c), 90)
        with self.assertRaises(ValueError):
            vs.set_fast_cap_days(self.c, 7)


class TestPredictionHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.c = _conn(self.tmp.name)

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def _save(self, **kw):
        base = dict(game="power655", target_draw="01432", target_date="2026-12-03", target_time="18:00",
                    model="bayes", model_label="Tần suất (Bayes)", predicted=["13", "16", "20", "21", "22", "23"],
                    k=6, chance=6 * 6 / 55)
        base.update(kw)
        return vs.save_prediction(self.c, **base)

    def test_keep_first(self):
        self.assertTrue(self._save())
        self.assertFalse(self._save(predicted=["01", "02", "03", "04", "05", "06"]))
        self.assertTrue(self._save(model="gap", model_label="Chu kỳ"))
        rows = vs.list_predictions(self.c, game="power655", model="bayes")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["predicted"][0], "13")

    def test_reconcile_vietlott(self):
        self._save(pred_bonus=None)
        self.assertEqual(vs.reconcile_predictions(self.c), 0)  # chưa có kết quả
        vs.insert_vl_draw(self.c, "power655", {"draw_id": "01432", "draw_date": "2026-12-03",
                                               "nums": [13, 16, 38, 40, 49, 52], "bonus": 30}, "t")
        self.assertEqual(vs.reconcile_predictions(self.c), 1)
        r = vs.list_predictions(self.c, status="done")[0]
        self.assertEqual(r["matches"], 2)
        self.assertEqual(r["matched"], ["13", "16"])
        self.assertEqual(vs.pending_count(self.c), 0)
        self.assertEqual(vs.reconcile_predictions(self.c), 0)  # không làm lại

    def test_reconcile_lotto535_bonus(self):
        self._save(game="lotto535", target_draw="01042", predicted=["04", "06", "07", "08", "09"], k=5,
                   chance=5 * 5 / 35, pred_bonus="09")
        vs.insert_vl_draw(self.c, "lotto535", {"draw_id": "01042", "draw_date": "2026-12-02",
                                               "nums": [4, 6, 26, 28, 32], "bonus": 9}, "t")
        vs.reconcile_predictions(self.c)
        r = vs.list_predictions(self.c, game="lotto535")[0]
        self.assertEqual(r["matches"], 2)
        self.assertEqual(r["bonus_hit"], 1)
        self.assertEqual(r["actual_bonus"], "09")

    def test_reconcile_max3d_flat(self):
        groups = [[15, 517], [334, 279, 576, 60], [43, 900, 132, 916, 370, 766],
                  [634, 573, 539, 48, 967, 262, 523, 185]]
        self._save(game="max3d", target_draw="00001", predicted=["015", "060", "999"], k=3, chance=0.06)
        vs.insert_vl_draw(self.c, "max3d", {"draw_id": "00001", "draw_date": "2019-04-22", "nums": groups}, "t")
        vs.reconcile_predictions(self.c)
        r = vs.list_predictions(self.c, game="max3d")[0]
        self.assertEqual(r["matched"], ["015", "060"])
        self.assertEqual(len(r["actual"]), 20)

    def test_reconcile_mega_and_mn(self):
        db.insert_draw(self.c, draw_id="01594", draw_date="2026-11-27", numbers=[1, 11, 19, 22, 30, 41], source="t")
        self._save(game="mega", target_draw="01594", target_date="2026-11-27",
                   predicted=["01", "02", "03", "11", "12", "13"], k=6, chance=36 / 45)
        db.upsert_xsmn_day(self.c, "2026-11-27", "ok")
        db.replace_xsmn_draw(self.c, "2026-11-27", "BD", "Bình Dương", {"GDB": ["123456"]}, "t")
        db.replace_xsmn_draw(self.c, "2026-11-27", "TV", "Trà Vinh", {"GDB": ["987650"]}, "t")
        self._save(game="mn_lo2", target_draw="2026-11-27", target_date="2026-11-27", model="bayes",
                   predicted=["56", "10"], k=2, chance=0.2)
        self._save(game="mn_gdb6", target_draw="2026-11-27", target_date="2026-11-27", model="digit_mode",
                   predicted=["123000"], k=6, chance=1.0)
        self.assertEqual(vs.reconcile_predictions(self.c), 3)
        by = {r["game"]: r for r in vs.list_predictions(self.c)}
        self.assertEqual(by["mega"]["matches"], 2)
        self.assertEqual(by["mn_lo2"]["matches"], 1)       # BD lô 56 trúng, TV lô 50 không
        self.assertEqual(by["mn_gdb6"]["matches"], 3)      # 123 đúng hàng ở BD
        self.assertEqual(by["mn_gdb6"]["matched"], ["123456"])

    def test_mn_no_draw_day(self):
        db.upsert_xsmn_day(self.c, "2026-01-29", "tet", reason="Tết")
        self._save(game="mn_lo2", target_draw="2026-01-29", target_date="2026-01-29", predicted=["01"], k=1, chance=0.1)
        vs.reconcile_predictions(self.c)
        r = vs.list_predictions(self.c, game="mn_lo2")[0]
        self.assertEqual(r["matches"], 0)
        self.assertIn("Không quay", r["note"])

    def test_summary_vs_chance(self):
        for i in range(40):
            did = f"{2000 + i:05d}"
            self._save(game="bingo18", target_draw=did, predicted=["2"], k=1, chance=91 / 216, model="bayes")
            vs.insert_vl_draw(self.c, "bingo18", {"draw_id": did, "draw_date": "2026-12-01",
                                                  "nums": [2, 3, 4] if i < 30 else [1, 3, 4]}, "t")
        vs.reconcile_predictions(self.c)
        s = vs.history_summary(self.c, game="bingo18")[0]
        self.assertEqual(s["n"], 40)
        self.assertAlmostEqual(s["avg_m"], 0.75)
        self.assertAlmostEqual(s["avg_c"], 91 / 216)
        self.assertLess(s["p_value"], 0.001)

    def test_list_order_and_status(self):
        self._save(target_draw="01432", target_date="2026-12-03")
        self._save(target_draw="01431", target_date="2026-12-01")
        rows = vs.list_predictions(self.c)
        self.assertEqual([r["target_draw"] for r in rows], ["01432", "01431"])
        self.assertEqual(len(vs.list_predictions(self.c, status="pending")), 2)
        self.assertEqual(vs.list_predictions(self.c, status="done"), [])


class TestBundledSeed(unittest.TestCase):
    def test_seed_loads(self):
        from xsxs.vl_update import import_bundled_seed
        with tempfile.TemporaryDirectory() as tmp:
            c = _conn(tmp)
            added = import_bundled_seed(c)
            self.assertGreater(added, 3000)
            for g in ("power655", "lotto535", "max3d", "max3dpro"):
                self.assertGreater(vs.draw_summary(c, g)["n"], 500, g)
            self.assertEqual(import_bundled_seed(c), 0)  # lần hai không thêm
            # Lotto 5/35: hai kỳ cùng ngày có slot 0 và 1
            rows = c.execute("SELECT draw_date, GROUP_CONCAT(slot) AS s FROM vl_draw WHERE game='lotto535' "
                             "GROUP BY draw_date HAVING COUNT(*)=2 LIMIT 1").fetchone()
            self.assertEqual(sorted(rows["s"].split(",")), ["0", "1"])
            c.close()


if __name__ == "__main__":
    unittest.main()
