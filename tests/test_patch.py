# -*- coding: utf-8 -*-
"""Mô phỏng áp dụng gói vá trong thư mục giả (đổi file nguyên tử, hoàn tác khi lỗi)."""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class PatchApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xsxs-patch-"))
        self.root = self.tmp / "install"
        (self.root / "app").mkdir(parents=True)
        # "bản 1.0/1.1" giả: runtime + app zip cũ
        (self.root / "runtime_version.txt").write_text("1.1\n", encoding="utf-8")
        (self.root / "XSXS.exe").write_bytes(b"MZ-fake")
        old = self.tmp / "old.zip"
        with zipfile.ZipFile(old, "w") as z:
            z.writestr("xsxs/__init__.py", 'VERSION = "1.0"\n')
        import shutil
        shutil.copyfile(old, self.root / "app" / "xsxs.zip")
        self.old_sha = hashlib.sha256((self.root / "app" / "xsxs.zip").read_bytes()).hexdigest()

        new = self.tmp / "new_app.zip"
        with zipfile.ZipFile(new, "w") as z:
            z.writestr("xsxs/__init__.py", 'VERSION = "1.1"\n')
        self.new_app = new
        patch = self.tmp / "XacSuatXoSo-Patch-1.1.zip"
        with zipfile.ZipFile(patch, "w") as z:
            z.write(new, arcname="app/xsxs.zip")
        self.patch = patch
        self.patch_sha = hashlib.sha256(patch.read_bytes()).hexdigest()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_apply_swap_and_backup(self):
        from xsxs.app_updater import apply_patch, extract_app_zip
        extracted = extract_app_zip(str(self.patch), outdir=str(self.tmp / "wd"))
        dest = apply_patch(extracted, dest_root=str(self.root))
        self.assertTrue(Path(dest).is_file())
        bak = self.root / "app" / "xsxs.zip.bak"
        self.assertTrue(bak.is_file())
        self.assertEqual(hashlib.sha256(bak.read_bytes()).hexdigest(), self.old_sha)
        with zipfile.ZipFile(dest) as z:
            self.assertIn("VERSION = \"1.1\"", z.read("xsxs/__init__.py").decode())

    def test_rollback_on_failure(self):
        from xsxs.app_updater import apply_patch, rollback_patch
        apply_patch(str(self.new_app), dest_root=str(self.root))
        # hỏng dest rồi rollback
        (self.root / "app" / "xsxs.zip").write_bytes(b"corrupt")
        rollback_patch(dest_root=str(self.root))
        with zipfile.ZipFile(self.root / "app" / "xsxs.zip") as z:
            # bak là bản trước lần apply (1.0) — sau apply, bak=1.0, dest was 1.1
            # rollback restores bak (1.0)
            self.assertIn("VERSION = \"1.0\"", z.read("xsxs/__init__.py").decode())

    def test_choose_patch_when_runtime_matches(self):
        from xsxs.app_updater import can_use_patch, choose_update_plan, parse_version, is_newer
        m = {
            "version": "1.1",
            "url": "https://github.com/Saokyn/xac-suat-xo-so/releases/download/v1.1/XacSuatXoSo-Setup-1.1.exe",
            "sha256": "a" * 64,
            "notes": "x",
            "runtime_version": "1.1",
            "patch": {
                "url": "https://github.com/Saokyn/xac-suat-xo-so/releases/download/v1.1/XacSuatXoSo-Patch-1.1.zip",
                "sha256": "b" * 64,
                "min_runtime": "1.1",
                "size": 250000,
            },
        }
        self.assertTrue(can_use_patch(m, installed_runtime="1.1"))
        self.assertEqual(choose_update_plan(m, installed_runtime="1.1")["mode"], "patch")
        # runtime 1.0 (client 1.0 hoặc runtime cũ) → bộ cài đầy đủ
        self.assertFalse(can_use_patch(m, installed_runtime="1.0"))
        self.assertEqual(choose_update_plan(m, installed_runtime="1.0")["mode"], "installer")
        self.assertEqual(choose_update_plan(m, installed_runtime="1.0")["url"], m["url"])
        # logic client 1.0: chỉ nhìn version/url/sha256
        self.assertTrue(is_newer("1.1", "1.0"))
        self.assertEqual(parse_version("1.1"), (1, 1))

    def test_v10_client_ignores_patch_fields(self):
        """Mô phỏng validate_manifest 1.0: chỉ lấy version, url, sha256, notes."""
        d = {
            "version": "1.1",
            "url": "https://example.com/XacSuatXoSo-Setup-1.1.exe",
            "sha256": "ab" * 32,
            "notes": "hi",
            "runtime_version": "1.1",
            "patch": {"url": "https://example.com/patch.zip", "sha256": "cd" * 32, "min_runtime": "1.1"},
        }
        v10 = dict(version=str(d["version"]).strip(), url=d["url"], sha256=d["sha256"], notes=str(d["notes"]).strip())
        self.assertNotIn("patch", v10)
        self.assertTrue(v10["url"].endswith("Setup-1.1.exe"))
        self.assertNotIn("patch", v10["url"])


if __name__ == "__main__":
    unittest.main()
