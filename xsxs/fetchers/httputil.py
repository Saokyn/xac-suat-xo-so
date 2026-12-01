"""HTTP tối giản (stdlib) — timeout, User-Agent, bắt lỗi mạng."""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request

UA = "XSXS/0.1 (ung dung thong ke ca nhan; +offline-first)"
TIMEOUT = 20


class FetchError(Exception):
    def __init__(self, message: str, status: int | None = None, body: bytes = b""):
        super().__init__(message)
        self.status = status
        self.body = body or b""


def http_get(url: str, timeout: int = TIMEOUT, headers: dict | None = None) -> tuple[int, bytes, str]:
    hdrs = {"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            final = resp.geturl()
            return resp.status, data, final
    except urllib.error.HTTPError as e:
        body = e.read() if hasattr(e, "read") else b""
        raise FetchError(f"HTTP {e.code} khi lấy {url}", status=e.code, body=body) from e
    except Exception as e:  # mạng, timeout, DNS...
        raise FetchError(f"Không kết nối được {url}: {e}") from e


def http_post_form(url: str, data: dict, timeout: int = TIMEOUT) -> tuple[int, bytes]:
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "User-Agent": UA,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/html,*/*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        raw = e.read() if hasattr(e, "read") else b""
        raise FetchError(f"HTTP {e.code} khi POST {url}", status=e.code, body=raw) from e
    except Exception as e:
        raise FetchError(f"Không kết nối được {url}: {e}") from e


def http_post_raw(
    url: str,
    data: bytes,
    headers: dict | None = None,
    timeout: int = TIMEOUT,
) -> tuple[int, bytes]:
    """POST bytes with caller-supplied headers (AjaxPro, JSON, …)."""
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, method="POST", headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        raw = e.read() if hasattr(e, "read") else b""
        raise FetchError(f"HTTP {e.code} khi POST {url}", status=e.code, body=raw) from e
    except Exception as e:
        raise FetchError(f"Không kết nối được {url}: {e}") from e


def http_get_range(url: str, start: int, end: int | None = None, timeout: int = 40) -> tuple[int, bytes, int | None]:
    """GET một đoạn byte. Trả về (status, dữ liệu, tổng kích thước nếu server báo).

    status 206 = đúng đoạn; 200 = server trả cả file (không hỗ trợ Range).
    """
    rng = f"bytes={start}-" if end is None else f"bytes={start}-{end}"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Range": rng})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            total = None
            cr = resp.headers.get("Content-Range") or ""
            if "/" in cr:
                tail = cr.rsplit("/", 1)[1].strip()
                if tail.isdigit():
                    total = int(tail)
            return resp.status, data, total
    except urllib.error.HTTPError as e:
        body = e.read() if hasattr(e, "read") else b""
        raise FetchError(f"HTTP {e.code} khi lấy {url}", status=e.code, body=body) from e
    except Exception as e:
        raise FetchError(f"Không kết nối được {url}: {e}") from e
