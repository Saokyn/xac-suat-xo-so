# Xác Suất Xổ Số

Ứng dụng Windows 11 (cũng chạy được từ mã nguồn trên Linux) để thống kê và kiểm chứng xác suất xổ số, dùng cá nhân, offline.

Phạm vi hiện tại: **Vietlott Mega 6/45**, **Xổ số miền Nam** và (từ 1.6) **Power 6/55, Lotto 5/35, Max 3D / 3D+, Max 3D Pro**.

### Trò Vietlott mới (1.6)

- Nguồn: vietlott.vn (AjaxPro, thử trước — thường bị chặn ngoài VN) → bản sao GitHub `vietvudanh/vietlott-data` → ketquadientoan.com (6/55, 5/35). Mỗi trò có **nhập tay** (tab Dữ liệu).
- 6/55, 5/35, Max 3D, 3D Pro có lịch sử gói kèm ứng dụng (chạy offline). Max 3D+ dùng chung kết quả Max 3D.
- Mỗi trò: kiểm định ngẫu nhiên, thống kê mẫu hình, mô hình dự đoán, backtest walk-forward so với chọn ngẫu nhiên (p một phía). Kết quả backtest đến nay: **không mô hình nào tốt hơn ngẫu nhiên một cách đáng tin**.
- **Mô hình chứng khoán** (tab mới mỗi trò, kể cả Mega và miền Nam): 6 mô hình kiểu phân tích kỹ thuật (MA, đà tăng, EWMA, hồi quy về trung bình, logistic, ridge — chỉ numpy) + đồng thuận chạy song song + «chọn mô hình tốt nhất» theo lồng walk-forward. Bảng điểm so với bốc ngẫu nhiên, p đã hiệu chỉnh Holm, kết luận bằng lời. Kết quả: **không mô hình nào tốt hơn ngẫu nhiên sau hiệu chỉnh**.
- **Lịch sử dự đoán**: mỗi (trò, kỳ, mô hình) chỉ lưu bản đầu tiên; sau khi cập nhật, app điền kết quả thực tế và số trùng, và tóm tắt trung bình trùng so với ngẫu nhiên.

Xuất bản: **Amli Kasa**. Không liên kết với Vietlott hay công ty xổ số nào. Xổ số được thiết kế ngẫu nhiên; thống kê chỉ mô tả các kỳ đã quay.

## Cài đặt trên Windows

1. Tải bộ cài mới nhất (`XacSuatXoSo-Setup-1.7.exe`) từ mục Releases của kho `Saokyn/xac-suat-xo-so`.
2. Chạy bộ cài (không cần quyền Administrator). Cài vào `%LOCALAPPDATA%\Programs\XSXS`, tạo lối tắt Start Menu và tùy chọn trên Desktop.
3. Bộ cài chưa ký số nên Windows SmartScreen có thể cảnh báo → **Thông tin thêm → Vẫn chạy**.

Sau khi cài, **không cần** Python hay `chay.bat`. Nhắp đúp lối tắt là mở.

Dữ liệu lịch sử (cơ sở dữ liệu) lưu riêng tại `%LOCALAPPDATA%\XSXS\xsxs.db`. Cập nhật phần mềm hoặc cài đè bản mới **không xoá** dữ liệu này.

## Cập nhật phần mềm

Giống Chuyển Ebook / Nâng Ảnh HD:

- Tự kiểm tra khi mở app (tối đa 1 lần/ngày, tắt được trong **Ứng dụng → Cài đặt cập nhật…**).
- **Ứng dụng → Kiểm tra cập nhật**, hoặc **Cập nhật từ file…** nếu bạn đã tải bộ cài thủ công.
- Hộp thoại hiện phiên bản mới, nhật ký thay đổi, SHA-256; **Tải và cài đặt** hoặc **Để sau**.
- App tải bộ cài, kiểm SHA-256, đóng, chạy bộ cài im lặng, rồi tự mở lại.
- Từ bản 1.1 trở lên, nếu runtime (Python/Qt/numpy) đã khớp `min_runtime`, app ưu tiên gói vá nhỏ (`XacSuatXoSo-Patch-*.zip`) — chỉ thay `app/xsxs.zip`, không tải lại bộ cài đầy đủ. Bản 1.0 vẫn nhận bộ cài đầy đủ.

Nguồn cập nhật: file `latest.json` trên Google Drive (cùng ID, ghi đè mỗi lần phát hành) và bản sao trên GitHub Releases (xem `release/PHAT-HANH.txt`).

## Chạy từ mã nguồn

Cần Python 3.12+.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python xsxs.py
```

Trên Windows có thể dùng `chay.bat` (chỉ khi dev — bản phát hành dùng file `.exe`).

```
python xsxs.py --selftest          # mở DB, in SELFTEST_OK, thoát 0
python xsxs.py --khong-cap-nhat    # không tự tải kỳ xổ số mới
```

## Đóng gói

GitHub Actions (`windows-latest`) chạy PyInstaller (onedir) + Inno Setup. Artifact: `XacSuatXoSo-Setup-<ver>.exe`. Chi tiết phát hành: `release/PHAT-HANH.txt`.
