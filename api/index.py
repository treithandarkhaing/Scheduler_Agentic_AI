"""Vercel Python Serverless entrypoint exposing the FastAPI app."""
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("OUTPUT_DIR", "/tmp/scheduler_output")

try:
    from app.main import app  # noqa: E402,F401
except Exception as exc:  # pragma: no cover - diagnostic fallback for serverless cold start
    _err_type = type(exc).__name__
    _err_msg = str(exc)[:500]
    _tb = traceback.format_exc()[-2000:]

    async def app(scope, receive, send):  # type: ignore[misc]
        import json

        if scope["type"] != "http":
            return
        body = json.dumps({
            "error": "startup_import_failed",
            "type": _err_type,
            "message": _err_msg,
            "traceback": _tb,
        }).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 500,
            "headers": [(b"content-type", b"application/json")],
        })
        await send({"type": "http.response.body", "body": body})
