"""Passwords and login tokens. We store only hashes, never the real values."""
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from sqlalchemy.orm import Session

from .config import TOKEN_TTL_DAYS
from .errors import RuleError
from .models import Token, User, now


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


_DUMMY_HASH = hash_password(secrets.token_hex(8))


def password_ok(password: str, stored: str | None) -> bool:
    """Always does the slow work, so timing does not reveal which emails exist."""
    salt, digest = (stored or _DUMMY_HASH).split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual.hex(), digest) and stored is not None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(s: Session, user: User) -> str:
    token = "twg_" + secrets.token_urlsafe(32)
    s.add(Token(token_hash=_hash_token(token), user_id=user.id,
                expires_at=now() + timedelta(days=TOKEN_TTL_DAYS)))
    return token


def user_id_for_token(s: Session, token: str) -> int | None:
    row = s.get(Token, _hash_token(token))
    return row.user_id if row and row.expires_at > now() else None


def revoke_token(s: Session, token: str) -> None:
    row = s.get(Token, _hash_token(token))
    if row:
        s.delete(row)


_failures: dict[str, deque] = defaultdict(deque)


def check_login_attempts(email: str) -> None:
    """At most 8 wrong passwords per email in 10 minutes."""
    recent = _failures[email]
    while recent and recent[0] < time.monotonic() - 600:
        recent.popleft()
    if len(recent) >= 8:
        raise RuleError("TOO_MANY_ATTEMPTS", "Too many attempts. Try again in 10 minutes.", 429)


def record_login_failure(email: str) -> None:
    _failures[email].append(time.monotonic())
