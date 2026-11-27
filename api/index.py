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
if not _dst.exists():
    shutil.copyfile(_src, _dst)
os.environ["SUPERYOU_DB"] = str(_dst)

from app.api import app  # noqa: E402,F401
