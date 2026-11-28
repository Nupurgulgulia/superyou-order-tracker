"""Vercel serverless entry point for the tracker API.

Serves the prebuilt SYNTHETIC demo database (deploy/synthetic_demo.db). The
function filesystem is read-only, so the database is copied to /tmp on cold
start. The deployment never holds real SuperYou data.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

_src = ROOT / "deploy" / "synthetic_demo.db"
_dst = Path(tempfile.gettempdir()) / "synthetic_demo.db"  # /tmp on Vercel
# Copy when missing or stale (a leftover copy from an older build must never be served).
if not _dst.exists() or _dst.stat().st_size != _src.stat().st_size or _dst.stat().st_mtime < _src.stat().st_mtime:
    shutil.copyfile(_src, _dst)
os.environ["SUPERYOU_DB"] = str(_dst)
# The hosted demo is read-only: review (POST) routes are disabled.
os.environ.setdefault("SUPERYOU_READ_ONLY_DEMO", "1")

from app.api import app  # noqa: E402,F401
