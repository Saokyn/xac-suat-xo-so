"""Khoảng ngày miền Nam không quay (đã đối chiếu nguồn), dùng khi phân loại no_draw."""
from __future__ import annotations

from datetime import date

# Tạm dừng COVID lần 1: chỉ thị từ 01/04/2020; mở lại 29/04/2020 (ST, CT, DN).
# Nguồn: xskt.com.vn 16/04/2020; Tuổi Trẻ 28/04/2020.
COVID_2020 = (date(2020, 4, 1), date(2020, 4, 28))

# Tạm dừng COVID lần 2: kỳ cuối 08/07/2021, mở lại 22/10/2021 (đã đối chiếu minhngoc và xskt).
COVID_2021 = (date(2021, 7, 9), date(2021, 10, 21))


def classify_no_draw(d: date) -> str:
    if COVID_2020[0] <= d <= COVID_2020[1]:
        return "covid_2020"
    if COVID_2021[0] <= d <= COVID_2021[1]:
        return "covid_2021"
    return "khong_co_ket_qua"
