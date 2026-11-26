"""HTTP tối giản (stdlib) — timeout, User-Agent, bắt lỗi mạng."""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request

UA = "XSXS/0.1 (ung dung thong ke ca nhan; +offline-first)"
TIMEOUT = 20


class FetchError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def http_get(url: str, timeout: int = TIMEOUT) -> tuple[int, bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            final = resp.geturl()
            return resp.status, data, final
    except urllib.error.HTTPError as e:
        body = e.read() if hasattr(e, "read") else b""
        raise FetchError(f"HTTP {e.code} khi lấy {url}", status=e.code) from e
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
        raise FetchError(f"HTTP {e.code} khi POST {url}", status=e.code) from e
    except Exception as e:
        raise FetchError(f"Không kết nối được {url}: {e}") from e
