"""FastAPI application entrypoint for Scheduler Agentic AI."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.routes import router
from app.core.config import settings
from app.core.security import ensure_default_users
from app.db.database import Base, SessionLocal, engine

logger = logging.getLogger(__name__)

# Ensure tables exist (safe no-op if schema.sql already created them) and seed default accounts.
# Wrapped in try/except so serverless cold starts don't crash on import with FUNCTION_INVOCATION_FAILED.
try:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as _db:
        ensure_default_users(_db)
except Exception as exc:
    logger.warning("Startup DB initialization/seeding skipped: %s", exc)

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Multi-agent course and module scheduling API backed by PostgreSQL",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[x.strip().rstrip("/") for x in settings.cors_origins.split(",") if x.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/")
def root():
    """Basic service metadata and links to docs/health."""
    return {"application": settings.app_name, "docs": "/docs", "health": "/health"}


@app.get("/health")
def health():
    """Verify API and PostgreSQL connectivity."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception as exc:
        logger.error("Health check DB failure: %s", exc)
        return {"status": "unhealthy", "database": "error", "detail": str(exc)[:300]}
