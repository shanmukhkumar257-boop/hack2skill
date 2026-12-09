from __future__ import annotations

import logging
import os
import re
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from pymongo.database import Database

from .database import get_db
from .models import StudentProfile, user_doc_to_profile

_BACKEND_ENV = Path(__file__).resolve().parent / ".env"
_ROOT_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_BACKEND_ENV)
load_dotenv(_ROOT_ENV, override=False)

logger = logging.getLogger("findback.auth")

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24
RESET_CODE_TTL_MINUTES = 15
MAX_RESET_ATTEMPTS = 3
_FALLBACK_DEV_SECRET = "findback-local-dev-jwt-secret-change-in-prod"
_EMAIL_VALID_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)


def _get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip()
    if not secret or secret == "change_this_to_a_long_random_secret_string":
        return _FALLBACK_DEV_SECRET
    return secret


def is_valid_email(email: str) -> bool:
    return bool(_EMAIL_VALID_RE.match(email.strip()))


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return pwd_context.verify(plain_password, password_hash)


def mask_email(email: str) -> str:
    """Partially mask an email address (e.g., sh******@college.edu) for privacy."""
    cleaned = email.strip().lower()
    if "@" not in cleaned:
        return "***"
    local, domain = cleaned.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    elif len(local) == 2:
        masked_local = f"{local[0]}*"
    else:
        masked_local = f"{local[:2]}{'*' * max(4, len(local) - 2)}"
    return f"{masked_local}@{domain}"


def generate_reset_code() -> str:
    """Generate a cryptographically secure 6-digit OTP reset code."""
    return f"{secrets.randbelow(900000) + 100000:06d}"


def send_reset_email(to_email: str, full_name: str, reset_code: str) -> bool:
    """Send password reset OTP via SMTP if configured; returns True if sent via SMTP."""
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    if not (smtp_host and smtp_user and smtp_pass):
        logger.info(
            "Password reset code generated for %s (%s): %s (valid for %d minutes)",
            to_email,
            full_name,
            reset_code,
            RESET_CODE_TTL_MINUTES,
        )
        return False

    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip() or smtp_user

    msg = EmailMessage()
    msg["Subject"] = "FindBack Student Portal — Password Reset Code"
    msg["From"] = smtp_from
    msg["To"] = to_email
    msg.set_content(
        f"Hello {full_name},\n\n"
        f"Your 6-digit password reset code is: {reset_code}\n"
        f"This code expires in {RESET_CODE_TTL_MINUTES} minutes.\n\n"
        "If you did not request a password reset, you can safely ignore this email."
    )

    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
    return True


def create_access_token(student: StudentProfile) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": student.roll_number,
        "email": student.email,
        "roll_number": student.roll_number,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        decoded = jwt.decode(token, _get_jwt_secret(), algorithms=[JWT_ALGORITHM])
        return dict(decoded)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_student(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Database[Any] = Depends(get_db),
) -> StudentProfile:
    """FastAPI dependency enforcing authenticated student JWT on protected endpoints."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Student sign-in required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    roll_number = str(payload.get("roll_number") or payload.get("sub") or "").strip().upper()
    if not roll_number:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token payload.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_doc = db.users.find_one({"roll_number": roll_number})
    if not user_doc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Student account no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user_doc_to_profile(user_doc)
