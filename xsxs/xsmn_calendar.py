"""Lịch quay miền Nam: ngày không quay (COVID) và lịch đài theo thứ trong tuần."""
from __future__ import annotations

from datetime import date

# Tạm dừng COVID lần 1: chỉ thị từ 01/04/2020; mở lại 29/04/2020 (ST, CT, DN).
# Nguồn: xskt.com.vn 16/04/2020; Tuổi Trẻ 28/04/2020.
COVID_2020 = (date(2020, 4, 1), date(2020, 4, 28))

# Tạm dừng COVID lần 2: kỳ cuối 08/07/2021, mở lại 22/10/2021 (đã đối chiếu minhngoc và xskt).
COVID_2021 = (date(2021, 7, 9), date(2021, 10, 21))

# Lịch đài hiện hành (và gần như ổn định từ 2008 trong CSDL seed):
# Thứ 2: HCMC, Đồng Tháp, Cà Mau
# Thứ 3: Bến Tre, Vũng Tàu, Bạc Liêu
# Thứ 4: Đồng Nai, Cần Thơ, Sóc Trăng
# Thứ 5: Tây Ninh, An Giang, Bình Thuận
# Thứ 6: Vĩnh Long, Bình Dương, Trà Vinh
# Thứ 7: HCMC, Long An, Bình Phước, Hậu Giang
# CN:    Tiền Giang, Kiên Giang, Đà Lạt
WEEKDAY_STATIONS: dict[int, tuple[str, ...]] = {
    0: ("HCMC", "DT", "CM"),
    1: ("BTR", "VT", "BL"),
    2: ("DN", "CT", "ST"),
    3: ("TN", "AG", "BTH"),
    4: ("VL", "BD", "TV"),
    5: ("HCMC", "LA", "BP", "HG"),
    6: ("TG", "KG", "DL"),
}

XSMN_START = date(2008, 1, 1)

# Một vài kỳ lịch sử (2008–2010) thiếu 1 đài so với lịch hiện hành — không coi là lỗ.
# Đối chiếu seed: TV thiếu 4 ngày, DN thiếu 1 ngày.
KNOWN_INCOMPLETE_STATIONS = frozenset(
    {
        ("2008-08-22", "TV"),
        ("2009-12-30", "DN"),
        ("2010-02-05", "TV"),
        ("2010-02-19", "TV"),
        ("2010-04-02", "TV"),
    }
)


def classify_no_draw(d: date) -> str:
    if COVID_2020[0] <= d <= COVID_2020[1]:
        return "covid_2020"
    if COVID_2021[0] <= d <= COVID_2021[1]:
        return "covid_2021"
    return "khong_co_ket_qua"


def is_xsmn_no_draw(d: date) -> bool:
    return bool(classify_no_draw(d) != "khong_co_ket_qua" and (
        COVID_2020[0] <= d <= COVID_2020[1] or COVID_2021[0] <= d <= COVID_2021[1]
    ))


def expected_stations(d: date) -> tuple[str, ...]:
    return WEEKDAY_STATIONS[d.weekday()]


def is_known_incomplete(draw_date: date | str, station_code: str) -> bool:
    iso = draw_date if isinstance(draw_date, str) else draw_date.isoformat()
    return (iso, station_code) in KNOWN_INCOMPLETE_STATIONS
