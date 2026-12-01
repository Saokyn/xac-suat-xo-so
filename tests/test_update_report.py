"""Tóm tắt cập nhật ngắn, không chấm kép, soft-skip vietlott khi nguồn khác ổn."""
from __future__ import annotations

import unittest

from xsxs.updater import (
    _end_punct,
    _source_line,
    format_update_details,
    format_update_short,
    update_all_failed,
)


def _r(**kw):
    base = {"ok": True, "soft": False, "error": None, "note": None, "inserted": 0}
    base.update(kw)
    return base


class TestFormatReport(unittest.TestCase):
    def test_no_double_period(self):
        self.assertEqual(_end_punct("Không trích được kỳ nào từ HTML vietlott.vn."), 
                         "Không trích được kỳ nào từ HTML vietlott.vn.")
        self.assertEqual(_end_punct("lỗi parser"), "lỗi parser.")
        line = _source_line(_r(
            ok=False,
            source="vietlott.vn",
            error="Không trích được kỳ nào từ HTML vietlott.vn.",
        ))
        self.assertNotIn("..", line)
        self.assertTrue(line.endswith("."))
        # «vietlott.vn» chứa một dấu chấm; chỉ cần không bị «..»

    def test_soft_is_not_error_word_in_details_ok(self):
        line = _source_line(_r(
            ok=False,
            soft=True,
            source="vietlott.vn",
            error="Không lấy được kỳ từ trang chính thức.",
        ))
        self.assertIn("không lấy được", line)
        self.assertNotIn("lỗi —", line)

    def test_short_no_new_draws(self):
        reports = [
            _r(ok=False, soft=True, source="vietlott.vn", error="Không lấy được kỳ từ trang chính thức."),
            _r(ok=True, source="github:vietvudanh/vietlott-data", inserted=0),
            _r(ok=True, source="ketquadientoan.com", inserted=0),
        ]
        short = format_update_short(reports, 0)
        self.assertEqual(short, "Không có kỳ mới · đã kiểm tra 3 nguồn")
        self.assertNotIn("vietlott.vn: lỗi", short)
        self.assertNotIn("HTML", short)
        details = format_update_details(reports, 0)
        self.assertIn("vietlott.vn: không lấy được", details)
        self.assertIn("github:vietvudanh/vietlott-data: thành công, thêm 0.", details)
        self.assertIn("ketquadientoan.com: thành công, thêm 0.", details)
        self.assertNotIn("..", details)
        self.assertFalse(update_all_failed(reports, 0, 0))

    def test_short_added_mega(self):
        reports = [
            _r(ok=True, source="vietlott.vn", inserted=2),
            _r(ok=True, source="github:vietvudanh/vietlott-data", inserted=0),
        ]
        self.assertEqual(format_update_short(reports, 2), "Thêm 2 kỳ Mega")
        self.assertEqual(
            format_update_short(reports, 2, mn_inserted=1),
            "Thêm 2 kỳ Mega · thêm 1 ngày miền Nam",
        )

    def test_all_failed_only_when_every_mega_source_fails(self):
        failed = [
            _r(ok=False, soft=True, source="vietlott.vn", error="x."),
            _r(ok=False, source="github:vietvudanh/vietlott-data", error="y."),
            _r(ok=False, source="ketquadientoan.com", error="z."),
        ]
        self.assertTrue(update_all_failed(failed, 0, 0))
        self.assertFalse(update_all_failed(failed, 0, mn_inserted=2))


if __name__ == "__main__":
    unittest.main()
