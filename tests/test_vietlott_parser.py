"""Parser vietlott.vn trên HTML/JSON thật (AjaxPro) và trang liệt kê không có số."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from xsxs.fetchers import vietlott as vl
from xsxs.fetchers.httputil import FetchError

FIX = Path(__file__).parent / "fixtures" / "vietlott"


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


class TestAjaxProHtml(unittest.TestCase):
    def test_parse_ajaxpro_table(self):
        draws = vl.parse_results_html(_read("ajaxpro_html.html"))
        self.assertEqual(len(draws), 3)
        self.assertEqual(draws[0]["draw_id"], "01595")
        self.assertEqual(draws[0]["draw_date"], "2026-11-29")
        self.assertEqual(draws[0]["numbers"], [2, 15, 31, 36, 43, 44])
        self.assertEqual(draws[1]["draw_id"], "01594")
        self.assertEqual(draws[1]["numbers"], [1, 11, 19, 22, 30, 41])
        self.assertEqual(draws[2]["draw_id"], "01593")
        self.assertEqual(draws[2]["draw_date"], "2026-11-25")

    def test_extract_envelope_object(self):
        html = vl.extract_ajaxpro_html(_read("ajaxpro_page.json"))
        draws = vl.parse_results_html(html)
        self.assertEqual([d["draw_id"] for d in draws], ["01595", "01594", "01593"])

    def test_extract_envelope_nested_string(self):
        html = vl.extract_ajaxpro_html(_read("ajaxpro_page_nested.json"))
        draws = vl.parse_results_html(html)
        self.assertEqual(draws[0]["numbers"], [2, 15, 31, 36, 43, 44])

    def test_listing_page_has_no_balls(self):
        """Đúng HTML trang liệt kê mega-6-45: chỉ có kỳ/ngày, không có 6 số."""
        html = _read("listing_mega_6_45.html")
        draws = vl.parse_results_html(html)
        self.assertEqual(draws, [])
        # parser cũ raise; parser mới không raise
        self.assertIsInstance(draws, list)

    def test_legacy_result_number(self):
        draws = vl.parse_results_html(_read("result_number.html"))
        self.assertEqual(len(draws), 1)
        self.assertEqual(draws[0]["draw_id"], "01595")
        self.assertEqual(draws[0]["numbers"], [2, 15, 31, 36, 43, 44])


class TestFetchVietlott(unittest.TestCase):
    def test_ajaxpro_success(self):
        payload = _read("ajaxpro_page.json").encode()

        def fake_post(url, data, headers=None, timeout=20):
            self.assertIn("Game645CompareWebPart", url)
            self.assertEqual(headers["X-AjaxPro-Method"], "ServerSideDrawResult")
            body = json.loads(data.decode())
            self.assertEqual(body["Key"], "8290fce2")
            self.assertEqual(len(body["ArrayNumbers"]), 6)
            self.assertEqual(len(body["ArrayNumbers"][0]), 18)
            # chỉ trả dữ liệu trang 0
            if body["PageIndex"] == 0:
                return 200, payload
            empty = json.dumps({"value": {"HtmlContent": "<table><tr><th>x</th></tr></table>"}})
            return 200, empty.encode()

        with patch("xsxs.fetchers.vietlott.http_post_raw", side_effect=fake_post):
            result = vl.fetch_vietlott()
        self.assertTrue(result["ok"])
        self.assertFalse(result.get("soft"))
        self.assertEqual(len(result["draws"]), 3)
        self.assertIn("AjaxPro", result["note"])

    def test_falls_back_to_winning_page_html(self):
        def boom(*_a, **_k):
            raise FetchError("HTTP 403", status=403, body=_read("cloudflare_challenge.html").encode())

        def fake_get(url, timeout=20, headers=None):
            if "winning-number-645" in url:
                return 200, _read("ajaxpro_html.html").encode(), url
            return 200, _read("listing_mega_6_45.html").encode(), url

        with patch("xsxs.fetchers.vietlott.http_post_raw", side_effect=boom), patch(
            "xsxs.fetchers.vietlott.http_get", side_effect=fake_get
        ):
            result = vl.fetch_vietlott()
        self.assertTrue(result["ok"])
        self.assertEqual(result["draws"][0]["draw_id"], "01595")

    def test_listing_only_is_soft_skip(self):
        def boom(*_a, **_k):
            raise FetchError("HTTP 403", status=403, body=_read("cloudflare_challenge.html").encode())

        def fake_get(url, timeout=20, headers=None):
            return 200, _read("listing_mega_6_45.html").encode(), url

        with patch("xsxs.fetchers.vietlott.http_post_raw", side_effect=boom), patch(
            "xsxs.fetchers.vietlott.http_get", side_effect=fake_get
        ):
            result = vl.fetch_vietlott()
        self.assertFalse(result["ok"])
        self.assertTrue(result["soft"])
        self.assertEqual(result["draws"], [])
        self.assertNotIn("chưa kiểm chứng", result["error"] or "")
        self.assertNotIn("Không trích được kỳ nào từ HTML vietlott.vn.", result["error"] or "")

    def test_cloudflare_is_soft(self):
        body = _read("cloudflare_challenge.html").encode()

        def boom(*_a, **_k):
            raise FetchError("HTTP 403 khi POST", status=403, body=body)

        def get_boom(url, timeout=20, headers=None):
            raise FetchError("HTTP 403 khi lấy", status=403, body=body)

        with patch("xsxs.fetchers.vietlott.http_post_raw", side_effect=boom), patch(
            "xsxs.fetchers.vietlott.http_get", side_effect=get_boom
        ):
            result = vl.fetch_vietlott()
        self.assertFalse(result["ok"])
        self.assertTrue(result["soft"])
        self.assertEqual(result["source"], "vietlott.vn")


if __name__ == "__main__":
    unittest.main()
