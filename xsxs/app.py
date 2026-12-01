"""Điểm vào ứng dụng Xác Suất Xổ Số."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from xsxs import APPNAME, PUBLISHER, VERSION
from xsxs.db import connect, ensure_user_db
from xsxs.paths import runtime_db_path


def _selftest(db_path: Path) -> int:
    conn = connect(db_path)
    try:
        mega = conn.execute("SELECT COUNT(*) AS n FROM mega645").fetchone()["n"]
        days = conn.execute("SELECT COUNT(*) AS n FROM xsmn_day").fetchone()["n"]
        vl = {r["game"]: r["n"] for r in conn.execute("SELECT game, COUNT(*) AS n FROM vl_draw GROUP BY game")}
        preds = conn.execute("SELECT COUNT(*) AS n FROM prediction_log").fetchone()["n"]
        vl_txt = ",".join(f"{k}:{v}" for k, v in sorted(vl.items())) or "none"
        print(f"SELFTEST_OK version={VERSION} db={db_path} mega={mega} xsmn_days={days} vietlott={vl_txt} predictions={preds}")
        return 0
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APPNAME} — thống kê xổ số (cá nhân, offline)")
    parser.add_argument("--db", help="Đường dẫn file SQLite (mặc định: thư mục dữ liệu người dùng)")
    parser.add_argument("--chup", metavar="THU_MUC", help="Chụp ảnh màn hình offscreen rồi thoát")
    parser.add_argument("--khong-cap-nhat", action="store_true", help="Không tự cập nhật dữ liệu xổ số khi mở")
    parser.add_argument("--offscreen", action="store_true", help="Ép QT_QPA_PLATFORM=offscreen")
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Mở cơ sở dữ liệu, in SELFTEST_OK rồi thoát (mã 0) — dùng khi đóng gói/CI",
    )
    args = parser.parse_args(argv)

    if args.offscreen or args.chup:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    if args.db:
        os.environ["XSXS_DB"] = args.db

    db_path = ensure_user_db() if not args.db else Path(args.db)
    conn = connect(db_path)
    try:
        from xsxs.vl_update import import_bundled_seed

        import_bundled_seed(conn)  # lần đầu: lịch sử 6/55, 5/35, Max 3D, 3D Pro gói kèm
    except Exception as e:  # không chặn mở app
        print(f"Không nạp được dữ liệu Vietlott gói kèm: {e}", file=sys.stderr)
    conn.close()

    if args.selftest:
        return _selftest(db_path)

    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer

    from xsxs.app_updater import hold_mutex, is_frozen
    from xsxs.ui.main_window import MainWindow
    from xsxs.ui.software_update import AboutDialog, UpdateDialog

    app = QApplication(sys.argv)
    app.setApplicationName(APPNAME)
    app.setApplicationDisplayName(f"{APPNAME} {VERSION}")
    app.setApplicationVersion(VERSION)
    app.setOrganizationName(PUBLISHER)
    if is_frozen():
        hold_mutex()

    win = MainWindow(db_path=db_path)
    win.show()
    win.sw_upd.report_previous_result()

    if not args.khong_cap_nhat and not args.chup:
        win.start_update(silent=True)

    if not args.chup:
        QTimer.singleShot(800, win.sw_upd.maybe_auto_check)

    if args.chup:
        out = Path(args.chup)
        out.mkdir(parents=True, exist_ok=True)

        def grab(name: str, widget=None):
            app.processEvents()
            target = widget or win
            pix = target.grab()
            dest = out / name
            pix.save(str(dest), "PNG")
            print(f"wrote {dest} {pix.width()}x{pix.height()}")

        def sequence_mau():
            """Ảnh mẫu giao diện v1.3 — 1366×768, không phát hành."""
            win.resize(1366, 768)
            win.game.setCurrentIndex(0)
            win.tabs.setCurrentIndex(5)
            app.processEvents()
            page = win.oracle_page
            page.anim_box.setChecked(False)
            page.show_demo_iching()
            app.processEvents()
            grab("01-gieo-que-bien.png")
            page.show_demo_iching_static()
            app.processEvents()
            grab("02-gieo-que-khong-hao-dong.png")
            page.show_demo_tarot()
            app.processEvents()
            grab("03-rut-bai-nguoc.png")
            page.set_mapping_expanded(False)
            app.processEvents()
            page.scroll_to_mapping(top_margin=150)
            app.processEvents()
            grab("04-doi-so-thu-gon.png")
            page.set_mapping_expanded(True)
            app.processEvents()
            page.scroll_to_mapping(top_margin=8)
            app.processEvents()
            grab("05-doi-so-mo-rong.png")
            if page._bt_worker is not None and page._bt_worker.isRunning():
                page._bt_worker.wait(4000)
            app.quit()

        def sequence():
            win.resize(1280, 900)
            win.game.setCurrentIndex(0)
            win.tabs.setCurrentIndex(1)
            app.processEvents()
            grab("01-thong-ke.png")
            win.tabs.setCurrentIndex(4)
            app.processEvents()
            grab("02-du-lieu.png")
            win.tabs.setCurrentIndex(0)
            app.processEvents()
            grab("03-kiem-dinh-khung.png")
            win.game.setCurrentIndex(1)
            win.mn_page.setCurrentIndex(1)
            app.processEvents()
            grab("04-mn-thong-ke.png")
            win.mn_page.setCurrentIndex(4)
            app.processEvents()
            grab("05-mn-du-lieu.png")
            from PySide6.QtCore import QDate
            win.mn_page.date_edit.setDate(QDate(2021, 8, 1))
            app.processEvents()
            grab("06-mn-ngay-covid.png")

            # Giao diện cập nhật phần mềm / giới thiệu (show, không exec — tránh treo offscreen)
            about = AboutDialog(win)
            about.show()
            app.processEvents()
            grab("07-gioi-thieu.png", about)
            about.close()
            app.processEvents()

            dummy = {
                "version": "1.1",
                "url": "https://example.invalid/XacSuatXoSo-Setup-1.1.exe",
                "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                "notes": (
                    "Phiên bản 1.1 (ảnh minh hoạ để chụp giao diện)\n"
                    "• Cập nhật phần mềm qua Google Drive, kiểm SHA-256.\n"
                    "• Dữ liệu tại %LOCALAPPDATA%\\XSXS được giữ nguyên khi cài bản mới."
                ),
            }
            dlg = UpdateDialog(win, dummy)
            dlg.show()
            app.processEvents()
            grab("08-cap-nhat-phan-mem.png", dlg)
            dlg.close()
            app.processEvents()
            bar = win.menuBar()
            menu = bar.actions()[0].menu()
            pt = bar.mapToGlobal(bar.rect().bottomLeft())
            menu.popup(pt)
            app.processEvents()
            grab("09-cua-so-voi-menu.png")
            menu.close()
            app.processEvents()

            # --- ảnh v1.1: nút cập nhật đến hôm nay, dự đoán, cập nhật nhỏ ---
            from PySide6.QtWidgets import QMessageBox
            import time as _time

            win.game.setCurrentIndex(0)
            win.tabs.setCurrentIndex(1)
            app.processEvents()
            grab("10-nut-cap-nhat-den-hom-nay.png")

            box = QMessageBox(win)
            box.setWindowTitle("Cập nhật dữ liệu đến hôm nay")
            box.setText("Đã đủ dữ liệu")
            box.setIcon(QMessageBox.Information)
            box.setStandardButtons(QMessageBox.Ok)
            box.show()
            app.processEvents()
            grab("11-ket-qua-du-du-lieu.png", box)
            box.close()
            app.processEvents()

            win.game.setCurrentIndex(0)
            win.tabs.setCurrentIndex(2)
            app.processEvents()
            win.predict_page.ensure_computed()
            t0 = _time.time()
            while win.predict_page._bundle is None and (_time.time() - t0) < 90:
                app.processEvents()
                _time.sleep(0.05)
            app.processEvents()
            grab("12-du-doan-mega.png")

            win.game.setCurrentIndex(1)
            win.mn_page.setCurrentIndex(2)
            app.processEvents()
            win.mn_page.predict_page.ensure_computed()
            t0 = _time.time()
            while win.mn_page.predict_page._bundle is None and (_time.time() - t0) < 90:
                app.processEvents()
                _time.sleep(0.05)
            app.processEvents()
            grab("13-du-doan-mien-nam.png")

            dummy_patch = {
                "version": "1.2",
                "url": "https://github.com/Saokyn/xac-suat-xo-so/releases/download/v1.2/XacSuatXoSo-Setup-1.2.exe",
                "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                "runtime_version": "1.1",
                "notes": (
                    "Phiên bản minh hoạ cập nhật nhỏ\n"
                    "• Chỉ thay mã ứng dụng (app/xsxs.zip).\n"
                    "• Runtime (Python, Qt, numpy) giữ nguyên vì đã khớp min_runtime 1.1."
                ),
                "patch": {
                    "url": "https://github.com/Saokyn/xac-suat-xo-so/releases/download/v1.2/XacSuatXoSo-Patch-1.2.zip",
                    "sha256": "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210",
                    "min_runtime": "1.1",
                    "size": 280000,
                },
            }
            dlg2 = UpdateDialog(win, dummy_patch)
            dlg2.show()
            app.processEvents()
            grab("14-cap-nhat-nho.png", dlg2)
            dlg2.close()
            app.processEvents()

            # --- ảnh v1.2: ba mô hình mới, gieo quẻ, tarot, quy tắc đổi số ---
            win.resize(1280, 900)
            win.game.setCurrentIndex(0)
            win.tabs.setCurrentIndex(2)
            app.processEvents()
            win.predict_page.ensure_computed()
            t0 = _time.time()
            while win.predict_page._bundle is None and (_time.time() - t0) < 90:
                app.processEvents()
                _time.sleep(0.05)
            # chọn biểu đồ chu kỳ để thấy mô hình mới
            box = win.predict_page.model_box
            for i in range(box.count()):
                if box.itemData(i) == "gap":
                    box.setCurrentIndex(i)
                    break
            app.processEvents()
            grab("15-mo-hinh-moi-mega.png")

            win.game.setCurrentIndex(1)
            win.mn_page.setCurrentIndex(2)
            app.processEvents()
            win.mn_page.predict_page.ensure_computed()
            t0 = _time.time()
            while win.mn_page.predict_page._bundle is None and (_time.time() - t0) < 90:
                app.processEvents()
                _time.sleep(0.05)
            box = win.mn_page.predict_page.model_box
            for i in range(box.count()):
                if box.itemData(i) == "station":
                    box.setCurrentIndex(i)
                    break
            app.processEvents()
            grab("16-mo-hinh-moi-mn.png")

            win.game.setCurrentIndex(0)
            win.tabs.setCurrentIndex(5)
            app.processEvents()
            win.oracle_page.ensure_backtest()
            win.oracle_page.show_demo_iching()
            app.processEvents()
            grab("17-gieo-que-bien.png")

            win.oracle_page.show_demo_tarot()
            app.processEvents()
            grab("18-rut-bai-tarot.png")

            win.oracle_page.scroll_to_mapping()
            app.processEvents()
            # đợi backtest hiện số, nhưng không quá lâu
            t0 = _time.time()
            while (not win.oracle_page._bt_done) and (_time.time() - t0) < 30:
                app.processEvents()
                _time.sleep(0.05)
            win.oracle_page.scroll_to_mapping()
            app.processEvents()
            grab("19-cach-doi-ra-so.png")

            app.quit()

        if "v1.3-mau" in out.name or "v1.3-mau" in str(out):
            QTimer.singleShot(400, sequence_mau)
        else:
            QTimer.singleShot(400, sequence)
        return app.exec()

    return app.exec()
