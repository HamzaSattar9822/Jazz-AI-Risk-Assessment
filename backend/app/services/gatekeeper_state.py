"""Independent signed validation state for AIMS."""

import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings


PURPOSE = "aims-gatekeeper-state"
VERSION = 1
TTL_MINUTES = 30


def _signing_key():
    secret = (
        os.environ.get("AIMS_GATEKEEPER_STATE_SECRET")
        or get_settings().jwt_secret
    )

    if (
        not isinstance(secret, str)
        or len(secret.encode("utf-8")) < 32
        or secret == "dev-only-change-me"
    ):
        raise ValueError("Secure signing key unavailable")

    return hmac.new(
        secret.encode("utf-8"),
        b"aims:gatekeeper:validation-state:v1",
        hashlib.sha256,
    ).digest()


def signing_available():
    try:
        _signing_key()
        return True
    except ValueError:
        return False


def _fingerprint(value):
    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    return hmac.new(
        _signing_key(),
        b"fingerprint:" + canonical,
        hashlib.sha256,
    ).hexdigest()


def issue_state(user_id, description, answers, fields):
    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "aud": PURPOSE,
        "iss": PURPOSE,
        "version": VERSION,
        "iat": now,
        "exp": now + timedelta(minutes=TTL_MINUTES),
        "description_hash": _fingerprint(description.strip()),
        "history_hash": _fingerprint(answers),
        "fields_hash": _fingerprint(fields),
        "answer_count": len(answers),
    }

    return jwt.encode(
        payload,
        _signing_key(),
        algorithm="HS256",
    )


def verify_state(token, user_id, description, answers, fields):
    if (
        not isinstance(token, str)
        or not token
        or len(token) > 4096
    ):
        return None

    try:
        claims = jwt.decode(
            token,
            _signing_key(),
            algorithms=["HS256"],
            audience=PURPOSE,
            issuer=PURPOSE,
            options={
                "require": [
                    "sub", "aud", "iss", "iat", "exp",
                    "version", "description_hash",
                    "history_hash", "fields_hash",
                    "answer_count",
                ]
            },
        )

        if claims["sub"] != str(user_id):
            return None

        if claims["version"] != VERSION:
            return None

        count = claims["answer_count"]

        if type(count) is not int:
            return None

        if count < 0 or count > len(answers):
            return None

        expected = {
            "description_hash":
                _fingerprint(description.strip()),
            "history_hash":
                _fingerprint(answers[:count]),
            "fields_hash":
                _fingerprint(fields),
        }

        for name, value in expected.items():
            claim = claims.get(name)

            if not isinstance(claim, str):
                return None

            if not hmac.compare_digest(claim, value):
                return None

        return count

    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        return None
