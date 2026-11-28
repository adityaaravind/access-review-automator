"""Local login. Stdlib password hashing (PBKDF2), signed session cookies.

No passwords are stored in plain text. Use tools/hash_password.py to
make an ADMIN_PASSWORD_HASH, and put it in .env.
"""
import hashlib
import hmac
import secrets
from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.orm import Session
from . import config
from .db import get_db
from .models import User

SESSIONS = {}  # token -> username, in memory only. Restart logs everyone out.


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000)
    return f"pbkdf2$sha256$200000${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, _, iterations, salt, digest = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(calc.hex(), digest)
    except Exception:
        return False


def create_session(username: str) -> str:
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = username
    return token


def get_current_user(ara_session: str | None = Cookie(default=None), db: Session = Depends(get_db)):
    if not ara_session or ara_session not in SESSIONS:
        raise HTTPException(status_code=401, detail="Login required")
    user = db.query(User).filter(User.username == SESSIONS[ara_session]).first()
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
    return user


def require_admin(user: User = Depends(get_current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    return user
