"""Chuẩn hóa tên đài miền Nam (đổi tên / cách viết qua các năm)."""
from __future__ import annotations

import re
import unicodedata

# (tên hiển thị, mã chính)
CANON = {
    "tp.hcm": ("TP.HCM", "HCMC"),
    "tp hcm": ("TP.HCM", "HCMC"),
    "tphcm": ("TP.HCM", "HCMC"),
    "tp. hcm": ("TP.HCM", "HCMC"),
    "tp hồ chí minh": ("TP.HCM", "HCMC"),
    "tp. hồ chí minh": ("TP.HCM", "HCMC"),
    "thành phố hồ chí minh": ("TP.HCM", "HCMC"),
    "ho chi minh": ("TP.HCM", "HCMC"),
    "hcmc": ("TP.HCM", "HCMC"),
    "hồ chí minh": ("TP.HCM", "HCMC"),
    "hochiminh": ("TP.HCM", "HCMC"),
    "hochim": ("TP.HCM", "HCMC"),
    "hcm": ("TP.HCM", "HCMC"),
    "xshcm": ("TP.HCM", "HCMC"),
    "xstp": ("TP.HCM", "HCMC"),
    "đồng tháp": ("Đồng Tháp", "DT"),
    "dong thap": ("Đồng Tháp", "DT"),
    "xsdt": ("Đồng Tháp", "DT"),
    "cà mau": ("Cà Mau", "CM"),
    "ca mau": ("Cà Mau", "CM"),
    "xscm": ("Cà Mau", "CM"),
    "bến tre": ("Bến Tre", "BTR"),
    "ben tre": ("Bến Tre", "BTR"),
    "xsbtr": ("Bến Tre", "BTR"),
    "xsbt": ("Bến Tre", "BTR"),
    "vũng tàu": ("Vũng Tàu", "VT"),
    "vung tau": ("Vũng Tàu", "VT"),
    "bà rịa-vũng tàu": ("Vũng Tàu", "VT"),
    "bà rịa vũng tàu": ("Vũng Tàu", "VT"),
    "ba ria vung tau": ("Vũng Tàu", "VT"),
    "br-vt": ("Vũng Tàu", "VT"),
    "brvt": ("Vũng Tàu", "VT"),
    "xsvt": ("Vũng Tàu", "VT"),
    "bạc liêu": ("Bạc Liêu", "BL"),
    "bac lieu": ("Bạc Liêu", "BL"),
    "xsbl": ("Bạc Liêu", "BL"),
    "đồng nai": ("Đồng Nai", "DN"),
    "dong nai": ("Đồng Nai", "DN"),
    "xsdn": ("Đồng Nai", "DN"),
    "cần thơ": ("Cần Thơ", "CT"),
    "can tho": ("Cần Thơ", "CT"),
    "xsct": ("Cần Thơ", "CT"),
    "sóc trăng": ("Sóc Trăng", "ST"),
    "soc trang": ("Sóc Trăng", "ST"),
    "xsst": ("Sóc Trăng", "ST"),
    "tây ninh": ("Tây Ninh", "TN"),
    "tay ninh": ("Tây Ninh", "TN"),
    "xstn": ("Tây Ninh", "TN"),
    "an giang": ("An Giang", "AG"),
    "xsag": ("An Giang", "AG"),
    "bình thuận": ("Bình Thuận", "BTH"),
    "binh thuan": ("Bình Thuận", "BTH"),
    "xsbth": ("Bình Thuận", "BTH"),
    "xsbtth": ("Bình Thuận", "BTH"),
    "vĩnh long": ("Vĩnh Long", "VL"),
    "vinh long": ("Vĩnh Long", "VL"),
    "xsvl": ("Vĩnh Long", "VL"),
    "bình dương": ("Bình Dương", "BD"),
    "binh duong": ("Bình Dương", "BD"),
    "xsbd": ("Bình Dương", "BD"),
    "trà vinh": ("Trà Vinh", "TV"),
    "tra vinh": ("Trà Vinh", "TV"),
    "xstv": ("Trà Vinh", "TV"),
    "long an": ("Long An", "LA"),
    "xsla": ("Long An", "LA"),
    "bình phước": ("Bình Phước", "BP"),
    "binh phuoc": ("Bình Phước", "BP"),
    "xsbp": ("Bình Phước", "BP"),
    "hậu giang": ("Hậu Giang", "HG"),
    "hau giang": ("Hậu Giang", "HG"),
    "xshg": ("Hậu Giang", "HG"),
    "tiền giang": ("Tiền Giang", "TG"),
    "tien giang": ("Tiền Giang", "TG"),
    "xstg": ("Tiền Giang", "TG"),
    "kiên giang": ("Kiên Giang", "KG"),
    "kien giang": ("Kiên Giang", "KG"),
    "xskg": ("Kiên Giang", "KG"),
    "đà lạt": ("Đà Lạt", "DL"),
    "da lat": ("Đà Lạt", "DL"),
    "lâm đồng": ("Đà Lạt", "DL"),
    "lam dong": ("Đà Lạt", "DL"),
    "xsdl": ("Đà Lạt", "DL"),
    "xsld": ("Đà Lạt", "DL"),
}

# href path trên xskt / minhngoc → mã
HREF_CODE = {
    "tp-hcm": "HCMC", "hcm": "HCMC", "xo-so-tp-hcm": "HCMC",
    "dong-thap": "DT", "ca-mau": "CM", "ben-tre": "BTR",
    "vung-tau": "VT", "ba-ria-vung-tau": "VT",
    "bac-lieu": "BL", "dong-nai": "DN", "can-tho": "CT",
    "soc-trang": "ST", "tay-ninh": "TN", "an-giang": "AG",
    "binh-thuan": "BTH", "vinh-long": "VL", "binh-duong": "BD",
    "tra-vinh": "TV", "long-an": "LA", "binh-phuoc": "BP",
    "hau-giang": "HG", "tien-giang": "TG", "kien-giang": "KG",
    "da-lat": "DL", "lam-dong": "DL",
}

CODE_TO_NAME = {code: name for name, code in (v for v in CANON.values())}

# mã minhngoc "XSDN" → mã ngắn
MN_PREFIX = {
    "XSHCM": "HCMC", "XSTP": "HCMC", "TP": "HCMC", "HCMC": "HCMC", "HOCHIM": "HCMC", "HOCHIMINH": "HCMC",
    "XSDT": "DT", "XSCM": "CM", "XSBTR": "BTR", "XSBT": "BTR",
    "XSVT": "VT", "XSBL": "BL", "XSDN": "DN", "XSCT": "CT", "XSST": "ST",
    "XSTN": "TN", "XSAG": "AG", "XSBTH": "BTH", "XSVL": "VL", "XSBD": "BD",
    "XSTV": "TV", "XSLA": "LA", "XSBP": "BP", "XSHG": "HG", "XSTG": "TG",
    "XSKG": "KG", "XSDL": "DL", "XSLD": "DL",
}


def _fold(s: str) -> str:
    s = (s or "").strip().lower().replace("đ", "đ")
    s = re.sub(r"\s+", " ", s)
    return s


def canon_station(name: str | None, code_hint: str | None = None) -> tuple[str, str]:
    """Trả về (tên hiển thị, mã). Nếu chưa biết, giữ nguyên tên và tạo mã tạm."""
    if code_hint:
        raw = re.sub(r"[^A-Za-z]", "", code_hint).upper()
        if raw in MN_PREFIX:
            code = MN_PREFIX[raw]
            return CODE_TO_NAME.get(code, name or code), code
        if raw in CODE_TO_NAME:
            return CODE_TO_NAME[raw], raw
    key = _fold(name or "")
    if key in CANON:
        return CANON[key]
    # thử bỏ dấu chấm
    key2 = key.replace(".", "").strip()
    if key2 in CANON:
        return CANON[key2]
    # mã tạm từ tên
    tmp = re.sub(r"[^A-Za-z0-9]", "", unicodedata.normalize("NFKD", name or "") .encode("ascii", "ignore").decode())[:6].upper() or "UNK"
    return (name or tmp).strip(), tmp
