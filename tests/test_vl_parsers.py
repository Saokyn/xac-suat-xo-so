"""Parser các trò Vietlott mới: JSONL mirror, ketquadientoan, AjaxPro, nhập tay, kiểm luật."""
from __future__ import annotations

import unittest
from pathlib import Path

from xsxs.fetchers import vl_sources as src
from xsxs.games import GAMES

FIX = Path(__file__).parent / "fixtures" / "vietlott"


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


class TestMirrorJsonl(unittest.TestCase):
    def test_power655(self):
        draws, bad = src.parse_jsonl_text(GAMES["power655"], _read("mirror_power655.jsonl"))
        self.assertEqual(bad, 0)
        last = [d for d in draws if d["draw_id"] == "01431"][0]
        self.assertEqual(last["draw_date"], "2026-12-01")
        self.assertEqual(last["nums"], [13, 16, 38, 40, 49, 52])
        self.assertEqual(last["bonus"], 30)
        # kỳ 944 trong mirror thiếu số Power: vẫn nhận, bonus = None
        d944 = [d for d in draws if d["draw_id"] == "00944"][0]
        self.assertIsNone(d944["bonus"])

    def test_lotto535(self):
        draws, bad = src.parse_jsonl_text(GAMES["lotto535"], _read("mirror_power535.jsonl"))
        self.assertEqual(bad, 0)
        self.assertEqual(draws[0]["draw_id"], "00001")
        self.assertEqual(draws[0]["nums"], [7, 9, 10, 16, 19])
        self.assertEqual(draws[0]["bonus"], 9)
        self.assertEqual(draws[-1]["nums"], [11, 13, 15, 18, 34])
        self.assertEqual(draws[-1]["bonus"], 6)

    def test_max3d_prize_groups(self):
        draws, bad = src.parse_jsonl_text(GAMES["max3d"], _read("mirror_3d.jsonl"))
        self.assertEqual(bad, 0)
        first = draws[0]
        self.assertEqual([len(g) for g in first["nums"]], [2, 4, 6, 8])
        self.assertEqual(first["nums"][0], [15, 517])

    def test_max3dpro(self):
        draws, bad = src.parse_jsonl_text(GAMES["max3dpro"], _read("mirror_3d_pro.jsonl"))
        self.assertEqual(bad, 0)
        self.assertEqual(draws[-1]["draw_id"], "00812")

    def test_keno_hash_id_and_since(self):
        text = _read("mirror_keno.jsonl")
        draws, bad = src.parse_jsonl_text(GAMES["keno"], text)
        self.assertEqual(bad, 0)
        self.assertEqual(draws[-1]["draw_id"], "0304942")
        self.assertEqual(len(draws[-1]["nums"]), 20)
        recent, _ = src.parse_jsonl_text(GAMES["keno"], text, since="2026-01-01")
        self.assertEqual(len(recent), 3)

    def test_bingo_with_replacement(self):
        draws, bad = src.parse_jsonl_text(GAMES["bingo18"], _read("mirror_bingo18.jsonl"))
        self.assertEqual(bad, 0)
        self.assertEqual(draws[-1]["nums"], [3, 5, 2])  # giữ thứ tự, không sắp xếp
        d = src.validate(GAMES["bingo18"], "1", "01/12/2026", [5, 5, 5])
        self.assertEqual(d["nums"], [5, 5, 5])

    def test_bad_line_counted(self):
        text = '{"date":"2026-12-01","id":"1","result":[1,2,3]}\nnot json\n{"date":"2026-12-01","id":"2","result":[1,1,2,3,4,5]}\n'
        draws, bad = src.parse_jsonl_text(GAMES["power655"], text)
        self.assertEqual(draws, [])
        self.assertEqual(bad, 2)


class TestKqd(unittest.TestCase):
    def test_655(self):
        rows = src.parse_kqd_html(GAMES["power655"], _read("kqd_655.html"))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["draw_date"], "2026-12-01")
        self.assertEqual(rows[0]["nums"], [13, 16, 38, 40, 49, 52])
        self.assertEqual(rows[0]["bonus"], 30)
        self.assertIsNone(rows[0]["draw_id"])

    def test_535_slots(self):
        rows = src.parse_kqd_html(GAMES["lotto535"], _read("kqd_535.html"))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["nums"], [4, 6, 26, 28, 32])
        self.assertEqual(rows[0]["bonus"], 9)
        self.assertEqual(rows[0]["slot"], 1)  # 21H
        self.assertEqual(rows[1]["slot"], 0)  # 13H cùng ngày
        self.assertEqual(rows[0]["draw_date"], rows[1]["draw_date"])

    def test_assign_ids_skips_known(self):
        rows = src.parse_kqd_html(GAMES["lotto535"], _read("kqd_535.html"))
        # giả sử kỳ cuối đã có là kỳ 13H ngày 30/11 với số 01039
        older = sorted((r["draw_date"], r["slot"]) for r in rows)[0]
        known = {older: "01039"}
        out = src.assign_ids(known, "01039", older, rows)
        self.assertEqual([r["draw_id"] for r in out], ["01040", "01041", "01042"][: len(out)])
        self.assertEqual(len(out), 3)
        self.assertEqual(src.assign_ids({}, None, None, rows), [])


class TestAjaxPro(unittest.TestCase):
    HTML = """<table><tbody>
    <tr><td>01/12/2026</td><td>01431</td><td><div><span>13</span><span>16</span><span>38</span>
    <span>40</span><span>49</span><span>52</span><span>|</span><span>30</span></div></td></tr>
    <tr><td>29/11/2026</td><td>01430</td><td><div><span>04</span><span>27</span><span>37</span>
    <span>39</span><span>42</span><span>49</span></div></td></tr>
    <tr><td>27/11/2026</td><td>01429</td><td><span>1</span><span>1</span><span>2</span><span>3</span><span>4</span><span>5</span></td></tr>
    </tbody></table>"""

    def test_rows(self):
        rows = src.parse_ajaxpro_rows(GAMES["power655"], self.HTML)
        self.assertEqual(len(rows), 2)  # dòng 3 trùng số → bị loại
        self.assertEqual(rows[0]["draw_id"], "01431")
        self.assertEqual(rows[0]["bonus"], 30)
        self.assertIsNone(rows[1]["bonus"])


class TestManualAndValidate(unittest.TestCase):
    def test_examples_parse(self):
        for key, ex in src.MANUAL_EXAMPLES.items():
            with self.subTest(game=key):
                rows = src.parse_manual(GAMES[key], ex)
                self.assertEqual(len(rows), 1)
                self.assertTrue(src.manual_hint(GAMES[key]))

    def test_jsonl_line_accepted(self):
        line = _read("mirror_power535.jsonl").splitlines()[0]
        rows = src.parse_manual(GAMES["lotto535"], "# chú thích\n" + line)
        self.assertEqual(rows[0]["bonus"], 9)

    def test_errors_have_line_number(self):
        with self.assertRaises(src.DrawError) as cm:
            src.parse_manual(GAMES["lotto535"], "01043, 02/12/2026, 03 08 15 22 31, 07\n01044, 02/12/2026, 03 08 15 22 31")
        self.assertIn("Dòng 2", str(cm.exception))
        with self.assertRaises(src.DrawError):
            src.parse_manual(GAMES["power655"], "01432, 03/12/2026, 05 12 19 33 41 56")
        with self.assertRaises(src.DrawError):
            src.parse_manual(GAMES["power655"], "01432 05 12 19 33 41 50")

    def test_validate_rules(self):
        V, G, E = src.validate, GAMES, src.DrawError
        with self.assertRaises(E):
            V(G["power655"], 1, "2026-12-01", [1, 2, 3, 4, 5, 6], 6)  # Power trùng số chính
        with self.assertRaises(E):
            V(G["lotto535"], 1, "2026-12-01", [1, 2, 3, 4, 5], 13)
        with self.assertRaises(E):
            V(G["keno"], 1, "2026-12-01", list(range(1, 20)))
        with self.assertRaises(E):
            V(G["bingo18"], 1, "2026-12-01", [0, 1, 2])
        with self.assertRaises(E):
            V(G["max3d"], 1, "2026-12-01", [1000] + [1] * 19)
        self.assertEqual(V(G["power655"], "1431", "1/12/2026", [52, 13, 16, 38, 40, 49], 30)["nums"],
                         [13, 16, 38, 40, 49, 52])


if __name__ == "__main__":
    unittest.main()
