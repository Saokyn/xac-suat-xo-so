# -*- coding: utf-8 -*-
"""Tạo app/xsxs.zip — chỉ mã nguồn ứng dụng, không ảnh chụp / nghiên cứu / cache."""
from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIR_NAMES = {
    "__pycache__",
    ".git",
    ".venv",
    "dist",
    "build",
    "installer_out",
    "screenshots-buoc1",
    "screenshots-capnhat",
    "screenshots-v1.1",
    "screenshots-v1.2",
    "research",
    "mockups",
    ".pytest_cache",
}
SKIP_PREFIXES = ("screenshots", "research", "mockups")


def should_skip(path: Path, root: Path) -> bool:
    rel = path.relative_to(root).as_posix().lower()
    parts = path.relative_to(root).parts
    if any(p in SKIP_DIR_NAMES or p.startswith("screenshots") for p in parts):
        return True
    if any(rel.startswith(s) for s in SKIP_PREFIXES):
        return True
    name = path.name.lower()
    if name.endswith((".pyc", ".pyo", ".png", ".jpg", ".jpeg", ".webp", ".md.bak")):
        return True
    if "screenshot" in name:
        return True
    return False


def collect_xsxs_files(root: Path) -> list[Path]:
    src = root / "xsxs"
    files = []
    for p in src.rglob("*"):
        if not p.is_file():
            continue
        if should_skip(p, root):
            continue
        if p.suffix == ".gz" and p.parent.name == "seed_extra":
            files.append(p)  # lịch sử gói kèm các trò Vietlott khác
            continue
        if p.suffix not in (".py", ".txt"):
            # mã nguồn app + ghi chú nguồn (oracle/NGUON.txt)
            continue
        files.append(p)
    return sorted(files)


def build_zip(out: Path, root: Path = ROOT) -> Path:
    files = collect_xsxs_files(root)
    if not files:
        raise SystemExit("Không tìm thấy file Python trong xsxs/")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            arc = p.relative_to(root).as_posix()
            z.write(p, arcname=arc)
    os.replace(tmp, out)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "XSXS" / "app" / "xsxs.zip"))
    args = ap.parse_args(argv)
    out = Path(args.out)
    build_zip(out)
    size = out.stat().st_size
    print(f"wrote {out} {size} bytes ({len(collect_xsxs_files(ROOT))} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
