# -*- coding: utf-8 -*-
"""Gói vá XacSuatXoSo-Patch-<ver>.zip chứa app/xsxs.zip (không runtime, không ảnh)."""
from __future__ import annotations

import argparse
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# không đóng gói
FORBIDDEN = ("screenshot", "research", "mockups", "__pycache__", ".pyc")


def main(argv=None) -> int:
    import importlib.util
    import sys
    sys.path.insert(0, str(ROOT))
    from xsxs import VERSION
    _spec = importlib.util.spec_from_file_location(
        "make_app_zip", Path(__file__).resolve().parent / "make_app_zip.py"
    )
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    build_zip = _mod.build_zip

    ap = argparse.ArgumentParser()
    ap.add_argument("--app-zip", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    out = Path(args.out) if args.out else ROOT / "installer_out" / f"XacSuatXoSo-Patch-{VERSION}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.app_zip:
        app_zip = Path(args.app_zip)
    else:
        app_zip = ROOT / "dist" / "XSXS" / "app" / "xsxs.zip"
        if not app_zip.exists():
            build_zip(app_zip)
    if not app_zip.is_file():
        raise SystemExit(f"Thiếu {app_zip}")
    tmp = out.with_suffix(out.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(app_zip, arcname="app/xsxs.zip")
        # siêu nhỏ: ghi version để đối chiếu
        z.writestr("app/VERSION.txt", VERSION + "\n")
    # kiểm không lẫn tệp cấm
    with zipfile.ZipFile(tmp) as z:
        for n in z.namelist():
            low = n.lower()
            if any(s in low for s in FORBIDDEN):
                os.remove(tmp)
                raise SystemExit(f"Patch chứa tệp không hợp lệ: {n}")
    os.replace(tmp, out)
    print(f"wrote {out} {out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
