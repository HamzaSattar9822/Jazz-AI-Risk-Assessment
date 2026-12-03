import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings

ALGORITHM = "HS256"
_ITERATIONS = 120_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _ITERATIONS).hex()
    return f"pbkdf2_sha256${_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    if not stored or stored.startswith("oidc$"):
        return False
    try:
        scheme, iterations, salt, digest = stored.split("$", 3)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
    return hmac.compare_digest(check, digest)


def create_token(user_id: int, minutes: int | None = None) -> str:
    settings = get_settings()
    lifetime = minutes if minutes is not None else settings.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "jti": secrets.token_urlsafe(24),
        "iat": now,
        "exp": now + timedelta(minutes=lifetime),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def _token_fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def decode_token_claims(token: str, *, verify_exp: bool = True) -> dict | None:
    settings = get_settings()
    options = {"verify_exp": verify_exp}
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options=options,
        )
    except jwt.PyJWTError:
        return None


def read_token(token: str) -> int | None:
    payload = decode_token_claims(token, verify_exp=True)
    if not payload:
        return None
    subject = payload.get("sub")
    if subject is None:
        return None
    try:
        return int(subject)
    except (TypeError, ValueError):
        return None


def token_revocation_id(token: str) -> str | None:
    """Stable id used in the revoke table (prefer jti, else token hash)."""
    payload = decode_token_claims(token, verify_exp=False)
    if not payload:
        return None
    jti = payload.get("jti")
    if isinstance(jti, str) and jti.strip():
        return jti.strip()
    return _token_fingerprint(token)


def token_expiry_utc(token: str) -> datetime | None:
    payload = decode_token_claims(token, verify_exp=False)
    if not payload:
        return None
    exp = payload.get("exp")
    if exp is None:
        return None
    try:
        return datetime.fromtimestamp(int(exp), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def revoke_token(db: Session, token: str) -> bool:
    """Mark a session token unusable until its natural expiry."""
    from app.models import RevokedToken

    jti = token_revocation_id(token)
    if not jti:
        return False
    expires_at = token_expiry_utc(token) or (
        datetime.now(timezone.utc) + timedelta(minutes=get_settings().jwt_expire_minutes)
    )
    existing = db.get(RevokedToken, jti)
    if existing is None:
        db.add(RevokedToken(jti=jti, expires_at=expires_at))
    else:
        existing.expires_at = max(existing.expires_at, expires_at)
    # Opportunistic cleanup of expired revoke rows.
    db.execute(
        delete(RevokedToken).where(RevokedToken.expires_at < datetime.now(timezone.utc))
    )
    db.commit()
    return True


def is_token_revoked(db: Session, token: str) -> bool:
    from app.models import RevokedToken

    jti = token_revocation_id(token)
    if not jti:
        return False
    row = db.get(RevokedToken, jti)
    if row is None:
        return False
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        db.delete(row)
        db.commit()
        return False
    return True
