"""Khung lấy dữ liệu xổ số miền Nam — sẽ hoàn thiện ở bước sau."""


def fetch_xsmn(*_args, **_kwargs) -> dict:
    return {
        "ok": False,
        "source": "xsmn",
        "draws": [],
        "error": "Xổ số miền Nam sẽ có ở bước sau.",
        "note": None,
    }
