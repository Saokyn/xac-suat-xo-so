"""Hộp thoại cập nhật phần mềm và Giới thiệu — nền sáng, tiếng Việt."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from xsxs import APPNAME, COPYRIGHT, PUBLISHER, VERSION
from xsxs import app_updater as upd
from xsxs import pref
from xsxs.paths import runtime_db_path, user_data_dir


def manifest_url() -> str:
    c = pref.load()
    if c.get("manifest_url_set"):
        return (c.get("manifest_url") or "").strip()
    return upd.DEFAULT_MANIFEST_URL


def auto_check_enabled() -> bool:
    return bool(pref.load().get("auto_check", True))


def set_pref(**kwargs) -> None:
    c = pref.load()
    c.update(kwargs)
    pref.save(c)


class FetchWorker(QThread):
    ok = Signal(dict)
    fail = Signal(str)

    def __init__(self, url: str):
        super().__init__()
        self.url = url

    def run(self):
        try:
            fallback = upd.FALLBACK_MANIFEST_URL if self.url == upd.DEFAULT_MANIFEST_URL else None
            m = upd.fetch_manifest(self.url, fallback=fallback)
            self.ok.emit(m)
        except Exception as e:
            self.fail.emit(str(e))


class DownloadWorker(QThread):
    ok = Signal(str)
    fail = Signal(str)
    progress = Signal(int, int)

    def __init__(self, manifest: dict, cancel: threading.Event):
        super().__init__()
        self.manifest = manifest
        self.cancel = cancel

    def run(self):
        try:
            def prog(done, total):
                self.progress.emit(done, total)

            exe = upd.download_update(self.manifest, prog, self.cancel)
            self.ok.emit(exe)
        except upd.Cancelled:
            pass
        except Exception as e:
            self.fail.emit(str(e))


class AboutDialog(QDialog):
    check_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Giới thiệu")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        title = QLabel(f"{APPNAME}")
        title.setObjectName("title")
        lay.addWidget(title)
        lay.addWidget(QLabel(f"Phiên bản {VERSION}  ·  {COPYRIGHT}"))
        inst = upd.install_info()
        if inst:
            mode = f"Bản cài đặt: {inst['location']}"
        elif upd.is_frozen():
            mode = f"Bản đóng gói: {os.path.dirname(upd.current_exe())}"
        else:
            mode = "Đang chạy từ mã nguồn (chưa phải bản cài .exe)."
        loc = QLabel(mode + f"\nDữ liệu: {user_data_dir()}  (xsxs.db)")
        loc.setWordWrap(True)
        loc.setObjectName("subtitle")
        lay.addWidget(loc)
        note = QLabel(
            "Tác giả dùng cho mình, không liên kết với Vietlott hay công ty xổ số nào.\n"
            "Cập nhật phần mềm không đụng tới dữ liệu đã lưu."
        )
        note.setWordWrap(True)
        lay.addWidget(note)
        btns = QHBoxLayout()
        btns.addStretch(1)
        chk = QPushButton("Kiểm tra cập nhật")
        chk.setObjectName("update")
        chk.clicked.connect(lambda: (self.check_requested.emit(), self.accept()))
        close = QPushButton("Đóng")
        close.clicked.connect(self.accept)
        btns.addWidget(chk)
        btns.addWidget(close)
        lay.addLayout(btns)


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cài đặt cập nhật phần mềm")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Địa chỉ manifest cập nhật (link Google Drive, gdrive:ID hoặc http(s)://…/latest.json):"))
        self.url = QLineEdit(manifest_url())
        lay.addWidget(self.url)
        self.auto = QCheckBox("Tự kiểm tra cập nhật phần mềm khi khởi động (tối đa 1 lần/ngày, chạy nền)")
        self.auto.setChecked(auto_check_enabled())
        lay.addWidget(self.auto)
        hint = QLabel("Để trống = tắt kiểm tra qua mạng. “Cập nhật từ file…” vẫn dùng được.")
        hint.setObjectName("subtitle")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        btns = QHBoxLayout()
        def_btn = QPushButton("Dùng địa chỉ mặc định")
        def_btn.clicked.connect(lambda: self.url.setText(upd.DEFAULT_MANIFEST_URL))
        btns.addWidget(def_btn)
        btns.addStretch(1)
        ok = QPushButton("Lưu")
        ok.setObjectName("update")
        ok.clicked.connect(self._save)
        cancel = QPushButton("Huỷ")
        cancel.clicked.connect(self.reject)
        btns.addWidget(ok)
        btns.addWidget(cancel)
        lay.addLayout(btns)

    def _save(self):
        u = self.url.text().strip()
        set_pref(
            manifest_url=u,
            manifest_url_set=u != upd.DEFAULT_MANIFEST_URL,
            auto_check=self.auto.isChecked(),
        )
        self.accept()


class UpdateDialog(QDialog):
    """Hộp thoại: phiên bản, changelog, SHA-256, Tải và cài đặt / Để sau."""

    def __init__(self, parent, manifest: dict, local_path: str | None = None):
        super().__init__(parent)
        self.manifest = manifest
        self.local_path = local_path
        self._cancel = threading.Event()
        self._worker = None
        self.setWindowTitle(f"Cập nhật {APPNAME}")
        self.resize(600, 440)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        self.plan = None if local_path else upd.choose_update_plan(manifest)
        self._apply_mode = "installer"
        if local_path and upd.is_patch_package(local_path):
            self._apply_mode = "patch"
        elif self.plan:
            self._apply_mode = self.plan["mode"]

        if local_path:
            head = QLabel("Cập nhật từ tệp" + (" (gói vá nhỏ)" if self._apply_mode == "patch" else " (bộ cài)"))
        else:
            head = QLabel(f"Có phiên bản mới: {manifest['version']}  (đang dùng {VERSION})")
        head.setObjectName("title")
        head.setWordWrap(True)
        lay.addWidget(head)

        sha_val = manifest.get("sha256", "")
        size_line = ""
        if self.plan and self.plan["mode"] == "patch":
            sha_val = self.plan["sha256"]
            psz = self.plan.get("size")
            size_txt = upd.format_bytes(psz) if psz else "vài trăm KB"
            size_line = (
                f"Cập nhật nhỏ (chỉ mã ứng dụng): {size_txt} — "
                "không cần tải lại bộ cài / runtime (Python, Qt, numpy).\n"
            )
        elif self.plan:
            size_line = "Cập nhật bằng bộ cài đầy đủ (runtime không khớp hoặc không có gói vá).\n"

        sha = QLabel(size_line + "SHA-256: " + sha_val)
        sha.setObjectName("subtitle")
        sha.setWordWrap(True)
        sha.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.size_label = sha
        lay.addWidget(sha)

        lay.addWidget(QLabel("Những thay đổi" if not local_path else "Lưu ý"))
        notes = QTextEdit()
        notes.setReadOnly(True)
        notes.setPlainText(manifest.get("notes") or "(Không có ghi chú thay đổi.)")
        lay.addWidget(notes, 1)

        self.bar = QProgressBar()
        self.bar.setValue(0)
        lay.addWidget(self.bar)
        if self._apply_mode == "patch":
            frozen_msg = (
                "Ứng dụng sẽ tự đóng, thay gói mã nguồn (app/xsxs.zip, giữ bản sao để hoàn tác nếu lỗi), "
                "rồi mở lại. Dữ liệu trong thư mục người dùng được giữ nguyên."
            )
        else:
            frozen_msg = "Ứng dụng sẽ tự đóng, cài bản mới (giữ dữ liệu trong thư mục người dùng) rồi mở lại."
        self.status = QLabel(
            frozen_msg
            if upd.is_frozen()
            else "Đang chạy từ mã nguồn: có thể tải và kiểm tra tệp, nhưng không cài đè được. Hãy dùng bản đã cài."
        )
        self.status.setObjectName("subtitle")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.later = QPushButton("Để sau")
        self.later.clicked.connect(self._later)
        self.go = QPushButton("Tải và cài đặt" if not local_path else "Cài đặt ngay")
        self.go.setObjectName("update")
        self.go.clicked.connect(self._start)
        btns.addWidget(self.later)
        btns.addWidget(self.go)
        lay.addLayout(btns)

    def _later(self):
        self._cancel.set()
        self.reject()

    def closeEvent(self, ev):
        self._cancel.set()
        super().closeEvent(ev)

    def _start(self):
        self.go.setEnabled(False)
        if self.local_path:
            self._apply(self.local_path)
            return
        self.status.setText("Đang tải…")
        self._worker = DownloadWorker(self.manifest, self._cancel)
        self._worker.progress.connect(self._on_prog)
        self._worker.ok.connect(self._apply)
        self._worker.fail.connect(self._on_fail)
        self._worker.start()

    def _on_prog(self, done, total):
        self.bar.setMaximum(max(total, 1))
        self.bar.setValue(done)
        if total and total < 2_000_000:
            self.status.setText(f"Đang tải cập nhật nhỏ… {done/1024:.0f}/{total/1024:.0f} KB")
        else:
            tot = f"{total / 1e6:.1f}" if total else "?"
            self.status.setText(f"Đang tải… {done / 1e6:.1f}/{tot} MB")

    def _on_fail(self, err: str):
        self.go.setEnabled(True)
        self.status.setText("✘ " + err.split("\n")[0])
        QMessageBox.warning(self, APPNAME, f"Cập nhật thất bại:\n{err}")

    def _apply(self, exe: str):
        self.bar.setValue(self.bar.maximum() or 1)
        if not upd.is_frozen():
            self.status.setText(
                f"Đã tải và kiểm tra xong: {exe}\n"
                "Đang chạy từ mã nguồn, không phải XSXS.exe — không cài đè được. "
                "Hãy chạy bộ cài trên Windows, hoặc dùng “Cập nhật từ file…” trong bản đã cài."
            )
            self.go.setEnabled(False)
            return
        if QMessageBox.question(
            self,
            APPNAME,
            "Đã sẵn sàng cài đặt. Ứng dụng sẽ đóng rồi tự mở lại.\nTiếp tục?",
        ) != QMessageBox.Yes:
            self.go.setEnabled(True)
            return
        try:
            ver = self.manifest.get("version") or ""
            mode = self._apply_mode
            if mode == "patch" or (exe and upd.is_patch_package(exe)):
                upd.launch_patch(exe, expect_version=ver)
                closing = "✔ Tệp hợp lệ (SHA-256 khớp). Đang đóng ứng dụng để áp dụng bản vá…"
            else:
                upd.launch_setup(exe, expect_version=ver)
                closing = "✔ Tệp hợp lệ (SHA-256 khớp). Đang đóng ứng dụng để cài đặt…"
        except Exception as e:
            self.go.setEnabled(True)
            QMessageBox.warning(self, APPNAME, f"Không cài được bản cập nhật:\n{e}")
            return
        self.status.setText(closing)
        self.accept()
        parent = self.parent()
        if parent is not None:
            parent.close()


class SoftwareUpdateController(QObject):
    """Gắn vào MainWindow: kiểm tra, hộp thoại, cập nhật từ file, tự kiểm tra."""

    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self._fetch = None
        self._silent = False

    def show_about(self):
        d = AboutDialog(self.win)
        d.check_requested.connect(lambda: self.check(silent=False))
        d.exec()

    def show_settings(self):
        SettingsDialog(self.win).exec()

    def check(self, silent: bool = False):
        url = manifest_url()
        if not url:
            if not silent:
                QMessageBox.information(
                    self.win,
                    APPNAME,
                    "Chưa cấu hình địa chỉ manifest cập nhật.\n\n"
                    "Bạn có thể dùng “Cập nhật từ file…” với tệp bộ cài (.exe/.zip) tải về thủ công, "
                    "hoặc mở Cài đặt cập nhật để điền địa chỉ.",
                )
            return
        self._silent = silent
        if not silent:
            self.win.set_software_status("Đang kiểm tra cập nhật phần mềm…")
        self._fetch = FetchWorker(url)
        self._fetch.ok.connect(self._on_manifest)
        self._fetch.fail.connect(self._on_fail)
        self._fetch.start()

    def _on_fail(self, err: str):
        upd.net.logger().error("Kiểm tra cập nhật phần mềm lỗi: %s", err)
        if self._silent:
            return
        self.win.set_software_status("Lỗi kiểm tra cập nhật phần mềm")
        QMessageBox.warning(self.win, APPNAME, f"Không kiểm tra được cập nhật:\n{err}")

    def _on_manifest(self, m: dict):
        if upd.is_newer(m["version"]):
            self.win.set_software_status(f"Có phiên bản mới {m['version']}")
            dlg = UpdateDialog(self.win, m)
            dlg.exec()
        else:
            self.win.set_software_status("Đang dùng bản phần mềm mới nhất")
            if not self._silent:
                QMessageBox.information(self.win, APPNAME, f"Bạn đang dùng phiên bản mới nhất ({VERSION}).")

    def update_from_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self.win,
            "Chọn tệp cập nhật",
            "",
            "Bản cập nhật (*.zip *.exe);;Tất cả (*)",
        )
        if not path:
            return
        try:
            if upd.is_patch_package(path):
                local = upd.extract_app_zip(path)
                sha = upd.sha256_file(path)
                notes = (
                    "Gói vá nhỏ (chỉ mã ứng dụng). Hãy chỉ dùng tệp từ nguồn bạn tin cậy. "
                    f"Bạn có thể so mã SHA-256 với mã do người phát hành cung cấp.\n\nTệp: {path}"
                )
            else:
                local = upd.extract_setup(path)
                sha = upd.sha256_file(local)
                notes = (
                    "Hãy chỉ dùng tệp tải từ nguồn bạn tin cậy. "
                    f"Bạn có thể so mã SHA-256 với mã do người phát hành cung cấp.\n\nTệp: {path}"
                )
            m = {"version": VERSION, "sha256": sha, "notes": notes, "url": Path(path).as_uri()}
            dlg = UpdateDialog(self.win, m, local_path=local)
            dlg.exec()
        except Exception as e:
            QMessageBox.warning(self.win, APPNAME, f"Không dùng được tệp này:\n{e}")

    def maybe_auto_check(self):
        import time

        if not auto_check_enabled():
            return
        if not manifest_url():
            return
        if os.environ.get("XSXS_NO_AUTOCHECK"):
            return
        c = pref.load()
        if time.time() - float(c.get("last_software_check") or 0) < 86400:
            return
        c["last_software_check"] = time.time()
        pref.save(c)
        upd.net.logger().info("Tự kiểm tra cập nhật phần mềm (%s)", manifest_url())
        self.check(silent=True)

    def report_previous_result(self):
        st, exp = upd.take_result()
        if st.startswith("OK") and (not exp or not upd.is_newer(exp)):
            self.win.set_software_status(f"✔ Đã cập nhật thành công – đang chạy phiên bản {VERSION}.")
        elif st or exp:
            self.win.set_software_status(
                f"✘ Lần cập nhật phần mềm trước chưa hoàn tất ({st or 'không rõ'}). "
                "Xem %TEMP%\\XSXS_update\\setup_log.txt"
            )
