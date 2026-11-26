#!/usr/bin/env python3
"""Chạy XSXS: python xsxs.py  (hoặc python -m xsxs)."""
import sys
from pathlib import Path

# Cho phép chạy file này khi đang đứng trong thư mục dự án, chưa cài package.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from xsxs.app import main

if __name__ == "__main__":
    raise SystemExit(main())
