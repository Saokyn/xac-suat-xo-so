# -*- coding: utf-8 -*-
"""Kiểm dữ liệu Kinh Dịch / Tarot và quy tắc gieo, rút, đổi số."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from xsxs.oracle.verify import verify_oracle
from xsxs.oracle.hexagrams import BY_NUMBER, HEXAGRAMS
from xsxs.oracle.trigrams import TRIGRAMS, tien_thien_map, hau_thien_map
from xsxs.oracle.tarot import CARDS, MAJORS, BY_ID
from xsxs.oracle.cast import (
    perform_cast,
    perform_tarot,
    unique_picks,
    make_rng,
    value_to_yang,
    SEED_PREFIX,
)


class OracleDataTests(unittest.TestCase):
    def test_verify_ok(self):
        self.assertEqual(verify_oracle(), [])

    def test_counts_and_unique(self):
        self.assertEqual(len(TRIGRAMS), 8)
        self.assertEqual(len(HEXAGRAMS), 64)
        self.assertEqual(len(CARDS), 78)
        self.assertEqual(len(MAJORS), 22)
        nums = [h["number"] for h in HEXAGRAMS]
        self.assertEqual(sorted(nums), list(range(1, 65)))
        self.assertEqual(len({h["hv"] for h in HEXAGRAMS}), 64)
        self.assertEqual(len({c["id"] for c in CARDS}), 78)

    def test_lines_match_trigrams(self):
        for h in HEXAGRAMS:
            lo = TRIGRAMS[h["lower"]]["lines"]
            up = TRIGRAMS[h["upper"]]["lines"]
            self.assertEqual(h["lines"], lo + up, msg=h["hv"])

    def test_king_wen_samples(self):
        # Wikipedia / TOEA: #1 Càn/Càn 111111; #2 Khôn/Khôn 000000;
        # #3 Khảm trên, Chấn dưới = 100010 (dưới→trên); #63 Khảm/Ly 101010; #64 Ly/Khảm 010101
        self.assertEqual(BY_NUMBER[1]["line_str"], "111111")
        self.assertEqual(BY_NUMBER[2]["line_str"], "000000")
        self.assertEqual(BY_NUMBER[3]["upper"], "kan")
        self.assertEqual(BY_NUMBER[3]["lower"], "zhen")
        self.assertEqual(BY_NUMBER[3]["line_str"], "100010")
        self.assertEqual(BY_NUMBER[63]["line_str"], "101010")
        self.assertEqual(BY_NUMBER[64]["line_str"], "010101")
        self.assertEqual(BY_NUMBER[1]["hv"], "Thuần Càn")
        self.assertEqual(BY_NUMBER[2]["hv"], "Thuần Khôn")

    def test_tien_hau_thien(self):
        expect_tt = {"qian": 1, "dui": 2, "li": 3, "zhen": 4, "xun": 5, "kan": 6, "gen": 7, "kun": 8}
        expect_ht = {"kan": 1, "kun": 2, "zhen": 3, "xun": 4, "qian": 6, "dui": 7, "gen": 8, "li": 9}
        tt = tien_thien_map()
        ht = hau_thien_map()
        self.assertEqual(tt, expect_tt)
        self.assertEqual(ht, expect_ht)
        inv_ht = {n: k for k, n in ht.items()}
        self.assertNotIn(5, inv_ht)
        for k, n in expect_tt.items():
            self.assertEqual(TRIGRAMS[k]["tien_thien"], n)
        for k, n in expect_ht.items():
            self.assertEqual(TRIGRAMS[k]["hau_thien"], n)

    def test_rws_numbering(self):
        by_n = {c["number"]: c for c in MAJORS}
        self.assertEqual(by_n[0]["en"], "The Fool")
        self.assertEqual(by_n[8]["en"], "Strength")
        self.assertEqual(by_n[11]["en"], "Justice")
        self.assertEqual(sorted(by_n), list(range(22)))
        suits = {c["suit"] for c in CARDS if c["arcana"] == "minor"}
        self.assertEqual(suits, {"wands", "cups", "swords", "pentacles"})
        ranks = {c["rank"] for c in CARDS if c["arcana"] == "minor"}
        self.assertEqual(ranks, set(range(1, 15)))


class OracleCastTests(unittest.TestCase):
    def test_daily_deterministic(self):
        a = perform_cast("daily", "mega", "2026-11-25", "HCMC")
        b = perform_cast("daily", "mega", "2026-11-25", "HCMC")
        self.assertEqual(a.values, b.values)
        self.assertEqual(a.primary["number"], b.primary["number"])
        c = perform_cast("daily", "mega", "2026-11-26", "HCMC")
        d = perform_cast("daily", "mega", "2026-11-25", "DT")
        self.assertTrue(a.values != c.values or a.values != d.values)

    def test_tarot_daily_deterministic(self):
        a = perform_tarot("daily", "mega", "2026-11-25", "HCMC")
        b = perform_tarot("daily", "mega", "2026-11-25", "HCMC")
        ids_a = [(dc.card["id"], dc.reversed) for dc in a.cards]
        ids_b = [(dc.card["id"], dc.reversed) for dc in b.cards]
        self.assertEqual(ids_a, ids_b)
        self.assertEqual(len(a.cards), 3)

    def test_coin_values_and_moving(self):
        import random
        cast = perform_cast("random", "mega", rng=random.Random(2))
        self.assertTrue(all(v in (6, 7, 8, 9) for v in cast.values))
        self.assertEqual(cast.moving, [1, 5])
        self.assertIsNotNone(cast.changed)
        self.assertNotEqual(cast.primary["number"], cast.changed["number"])
        # lật hào 1 và 5
        lines = tuple(value_to_yang(v) for v in cast.values)
        self.assertEqual(len(lines), 6)

    def test_derived_in_range_and_formulas(self):
        import random
        for game, lo, hi, k in (("mega", 1, 45, 6), ("mn", 0, 99, 10)):
            cast = perform_cast("random", game, rng=random.Random(2))
            for d in cast.derived:
                self.assertTrue(lo <= d.value <= hi, msg=f"{game} {d}")
                self.assertTrue(d.formula)
            picks = unique_picks(cast.derived, k)
            self.assertEqual(len(picks), k)
            self.assertEqual(len(set(picks)), k)
            draw = perform_tarot("random", game, rng=random.Random(7))
            for dc in draw.cards:
                for d in dc.derived:
                    self.assertTrue(lo <= d.value <= hi)
                    self.assertTrue(d.formula)

    def test_seed_prefix_documented(self):
        self.assertEqual(SEED_PREFIX, "xsxs-oracle-v1")
        r1 = make_rng("daily", "2020-01-01", "")
        r2 = make_rng("daily", "2020-01-01", "")
        self.assertEqual([r1.random() for _ in range(8)], [r2.random() for _ in range(8)])


class OracleUiSpellingTests(unittest.TestCase):
    def test_keyword_label_uses_la_bai_not_la_verb(self):
        src = (ROOT / "xsxs" / "ui" / "oracle_widgets.py").read_text(encoding="utf-8")
        self.assertIn("Từ khóa (lá xuôi)", src)
        self.assertIn("Từ khóa (lá ngược)", src)
        self.assertNotIn("Từ khóa (là xuôi)", src)
        self.assertNotIn("Từ khóa (là ngược)", src)


if __name__ == "__main__":
    unittest.main()
