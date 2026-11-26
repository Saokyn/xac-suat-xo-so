# -*- coding: utf-8 -*-
"""Kiểm tra dữ liệu Kinh Dịch / Tarot: đủ số, tên và số không trùng, vạch khớp quẻ đơn."""
from __future__ import annotations

from xsxs.oracle.hexagrams import HEXAGRAMS, lines_from_trigrams
from xsxs.oracle.tarot import CARDS, MAJORS, MINORS
from xsxs.oracle.trigrams import TRIGRAMS, hau_thien_map, tien_thien_map


def verify_oracle() -> list[str]:
    """Trả về danh sách lỗi (rỗng = đạt)."""
    err: list[str] = []
    if len(TRIGRAMS) != 8:
        err.append("Không đủ 8 quẻ đơn, được %d" % len(TRIGRAMS))
    tt = tien_thien_map()
    if sorted(tt.values()) != list(range(1, 9)):
        err.append("Tiên Thiên phải là 1–8 mỗi số một lần: %s" % tt)
    ht = hau_thien_map()
    if sorted(ht.values()) != [1, 2, 3, 4, 6, 7, 8, 9]:
        err.append("Hậu Thiên phải là 1–4 và 6–9 (không có 5): %s" % ht)
    expected_tt = {"qian": 1, "dui": 2, "li": 3, "zhen": 4, "xun": 5, "kan": 6, "gen": 7, "kun": 8}
    expected_ht = {"kan": 1, "kun": 2, "zhen": 3, "xun": 4, "qian": 6, "dui": 7, "gen": 8, "li": 9}
    if tt != expected_tt:
        err.append("Tiên Thiên không khớp bảng truyền thống.")
    if ht != expected_ht:
        err.append("Hậu Thiên không khớp Lạc Thư.")

    if len(HEXAGRAMS) != 64:
        err.append("Không đủ 64 quẻ, được %d" % len(HEXAGRAMS))
    nums = [h["number"] for h in HEXAGRAMS]
    if nums != list(range(1, 65)):
        err.append("Số Văn Vương phải là 1–64 liên tục.")
    if len({h["hv"] for h in HEXAGRAMS}) != 64:
        err.append("Tên Hán Việt bị trùng.")
    if len({h["han"] for h in HEXAGRAMS}) != 64:
        err.append("Chữ Hán bị trùng.")
    if len({h["lines"] for h in HEXAGRAMS}) != 64:
        err.append("Hình 6 vạch bị trùng.")
    for h in HEXAGRAMS:
        built = lines_from_trigrams(h["upper"], h["lower"])
        if h["lines"] != built:
            err.append("Quẻ %d (%s): vạch %s ≠ nội+ngoại %s" % (h["number"], h["hv"], h["lines"], built))
        if h["glyph"] != chr(0x4DC0 + h["number"] - 1):
            err.append("Quẻ %d: glyph Unicode không khớp U+4DC0+n-1." % h["number"])
        if not (h["judgment_zh"] and h["judgment_vi"]):
            err.append("Quẻ %d thiếu lời quái." % h["number"])

    # đối chiếu một mẫu với bảng King Wen đã kiểm (Wikipedia / TOEA)
    samples = {
        1: ("qian", "qian", "111111"),
        2: ("kun", "kun", "000000"),
        3: ("kan", "zhen", "100010"),
        11: ("kun", "qian", "111000"),
        63: ("kan", "li", "101010"),
        64: ("li", "kan", "010101"),
    }
    for n, (up, lo, s) in samples.items():
        h = HEXAGRAMS[n - 1]
        if h["upper"] != up or h["lower"] != lo or h["line_str"] != s:
            err.append("Mẫu đối chiếu quẻ %d lệch: %s/%s %s" % (n, h["upper"], h["lower"], h["line_str"]))

    if len(CARDS) != 78:
        err.append("Không đủ 78 lá, được %d" % len(CARDS))
    if len(MAJORS) != 22 or len(MINORS) != 56:
        err.append("Ẩn chính/phụ: %d/%d" % (len(MAJORS), len(MINORS)))
    if len({c["id"] for c in CARDS}) != 78:
        err.append("id lá bị trùng")
    if [c["number"] for c in MAJORS] != list(range(22)):
        err.append("Ẩn chính phải đánh số 0–21.")
    if MAJORS[8]["en"] != "Strength" or MAJORS[11]["en"] != "Justice":
        err.append("RWS: Strength phải là 8, Justice phải là 11 (không theo Marseille).")
    if MAJORS[0]["en"] != "The Fool":
        err.append("Lá 0 phải là The Fool.")
    suits = {c["suit"] for c in MINORS}
    if suits != {"wands", "cups", "swords", "pentacles"}:
        err.append("Bốn chất không đủ: %s" % suits)
    for s in suits:
        ranks = [c["rank"] for c in MINORS if c["suit"] == s]
        if ranks != list(range(1, 15)):
            err.append("Chất %s thiếu hạng 1–14: %s" % (s, ranks))
    for c in CARDS:
        if not (c["upright"] and c["reversed"] and c["vi"] and c["en"]):
            err.append("Lá %s thiếu từ khóa hoặc tên." % c["id"])
    return err


def main() -> int:
    err = verify_oracle()
    if err:
        print("VERIFY_FAIL")
        for e in err:
            print(" -", e)
        return 1
    print("VERIFY_OK hexagrams=64 trigrams=8 tarot=78 RWS Strength=8 Justice=11")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
