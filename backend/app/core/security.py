"""JWT Authentication, PBKDF2 password hashing, default user seeding, and RBAC dependencies."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.db.models import User

PBKDF2_ITERATIONS = 260_000
VALID_ROLES = ("ADMIN", "PM", "LA")


def hash_password(plain: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(plain: str, stored: str) -> bool:
    try:
        algo, iter_str, salt, expected_hex = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except Exception:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), iterations)
    return hmac.compare_digest(dk.hex(), expected_hex)


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=int(settings.jwt_expire_minutes or 720))
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired. Please sign in again.")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid authentication token.")


def ensure_default_users(db: Session) -> int:
    """Seed default Admin, PM, and LA accounts if missing (idempotent)."""
    defaults = [
        (
            os.getenv("ADMIN_USERNAME", "Admin").strip(),
            os.getenv("ADMIN_PASSWORD", "CLaaS2SaaS"),
            "ADMIN",
            "System Administrator (Admin)",
        ),
        (
            os.getenv("PM_USERNAME", "Jey").strip(),
            os.getenv("PM_PASSWORD", "CLaaS2SaaS"),
            "PM",
            "Project Manager (PM)",
        ),
        (
            os.getenv("LA_USERNAME", "LA").strip(),
            os.getenv("LA_PASSWORD", "CLaaS2SaaS"),
            "LA",
            "Learning Associate (LA)",
        ),
    ]
    created = 0
    for username, password, role, display_name in defaults:
        if not username:
            continue
        existing = db.scalar(select(User).where(func.lower(User.username) == username.lower()))
        if not existing:
            db.add(
                User(
                    username=username,
                    display_name=display_name,
                    password_hash=hash_password(password),
                    role=role,
                    active=True,
                )
            )
            created += 1
    if created:
        db.commit()
    return created


def _extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok
    qtok = request.query_params.get("token", "").strip()
    if qtok:
        return qtok
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _extract_token(request)
    if not token:
        raise HTTPException(401, "Authentication required. Please sign in.")
    payload = decode_access_token(token)
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(401, "Invalid token payload.")
    try:
        uid = uuid.UUID(str(sub))
    except ValueError:
        raise HTTPException(401, "Invalid user identifier in token.")
    user = db.get(User, uid)
    if not user or not user.active:
        raise HTTPException(401, "User account not found or deactivated.")
    return user


def require_roles(*roles: str):
    allowed = {r.upper() for r in roles}

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role.upper() not in allowed:
            raise HTTPException(403, f"Access denied. Requires role: {', '.join(sorted(allowed))}.")
        return user

    return _checker


require_any = require_roles("ADMIN", "PM", "LA")
require_pm = require_roles("ADMIN", "PM")
require_admin = require_roles("ADMIN")
