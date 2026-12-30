"""Vercel Python Serverless entrypoint exposing the FastAPI app."""
import os
import sys
import traceback
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("OUTPUT_DIR", "/tmp/scheduler_output")

# Top-level FastAPI assignment satisfies Vercel's static entrypoint check.
app = FastAPI(title="Scheduler Agentic AI")

try:
    from app.main import app as _backend_app  # noqa: E402

    app = _backend_app
except Exception as exc:  # pragma: no cover - diagnostic fallback for cold start errors
    _err_type = type(exc).__name__
    _err_msg = str(exc)[:500]
    _tb = traceback.format_exc()[-2000:]

    @app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
    def _startup_error(full_path: str):
        return JSONResponse(
            status_code=500,
            content={
                "error": "startup_import_failed",
                "type": _err_type,
                "message": _err_msg,
                "traceback": _tb,
            },
        )
