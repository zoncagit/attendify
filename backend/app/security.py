"""Passwords, tokens and the current-user dependency."""
import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User

ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


# The lowest cost OWASP recommends. Higher ones take seconds on a small host.
BCRYPT_ROUNDS = 10


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(BCRYPT_ROUNDS)).decode()


def verify_password(password: str, hashed: str) -> bool:
    raw = password.encode()
    # bcrypt only accepts 72 bytes; signup enforces the same limit.
    return len(raw) <= 72 and bcrypt.checkpw(raw, hashed.encode())


def digest(value: str) -> str:
    """Keyed hash for storing one-time codes and tokens."""
    key = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def _encode(claims: dict, lifetime: timedelta) -> str:
    payload = {**claims, "exp": datetime.now(timezone.utc) + lifetime}
    return jwt.encode(payload, get_settings().secret_key.get_secret_value(), algorithm=ALGORITHM)


def _decode(token: str, kind: str) -> dict | None:
    try:
        payload = jwt.decode(token, get_settings().secret_key.get_secret_value(), algorithms=[ALGORITHM])
    except JWTError:
        return None
    return payload if payload.get("kind") == kind else None


def create_access_token(user: User) -> str:
    return _encode(
        {"kind": "access", "sub": str(user.user_id), "ver": user.token_version},
        timedelta(minutes=get_settings().access_token_minutes),
    )


def create_qr_token(session_id: int) -> str:
    return _encode({"kind": "qr", "sub": str(session_id)}, timedelta(seconds=get_settings().qr_token_seconds))


def read_qr_token(token: str) -> int | None:
    payload = _decode(token, "qr")
    return int(payload["sub"]) if payload else None


def user_from_token(db: Session, token: str) -> User | None:
    payload = _decode(token, "access")
    if not payload:
        return None
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active or user.token_version != payload.get("ver"):
        return None
    return user


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    user = user_from_token(db, token)
    if not user:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Your session has expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
