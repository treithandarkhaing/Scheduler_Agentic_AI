"""Vercel Python Serverless entrypoint exposing the FastAPI app."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("OUTPUT_DIR", "/tmp/scheduler_output")

from app.main import app  # noqa: E402,F401
