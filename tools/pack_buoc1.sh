#!/bin/bash
# Đóng gói mã nguồn + seed DB (không gồm cache HTML/JSON tải về, không gồm .venv)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTDIR="/workspace/xsxs-deliver"
ZIP="$OUTDIR/XSXS-buoc1.zip"
STAGE="$OUTDIR/stage-xsxs"
rm -rf "$STAGE"
mkdir -p "$STAGE/XSXS" "$OUTDIR"
# copy selected files
cp -a "$ROOT/xsxs" "$STAGE/XSXS/xsxs"
# drop pyc
find "$STAGE/XSXS" -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
cp -a "$ROOT/xsxs.py" "$ROOT/requirements.txt" "$ROOT/chay.bat" "$ROOT/HUONG-DAN.txt" "$STAGE/XSXS/"
mkdir -p "$STAGE/XSXS/data" "$STAGE/XSXS/tools" "$STAGE/XSXS/screenshots-buoc1"
cp -a "$ROOT/data/xsxs-seed.db" "$STAGE/XSXS/data/"
cp -a "$ROOT/data/NGUON.txt" "$STAGE/XSXS/data/" 2>/dev/null || true
cp -a "$ROOT/data/xsmn-import-report.txt" "$STAGE/XSXS/data/" 2>/dev/null || true
# tools useful to rebuild, not the raw 6000-day cache
cp -a "$ROOT/tools/"*.py "$STAGE/XSXS/tools/" 2>/dev/null || true
cp -a "$ROOT/screenshots-buoc1/"*.png "$STAGE/XSXS/screenshots-buoc1/" 2>/dev/null || true
# zip
rm -f "$ZIP"
(cd "$STAGE" && python3 -c "
import zipfile, os
from pathlib import Path
root=Path('XSXS')
out=Path('$ZIP')
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for p in root.rglob('*'):
        if p.is_file():
            z.write(p, p.as_posix())
print('wrote', out, 'bytes', out.stat().st_size)
")
ls -lh "$ZIP"
