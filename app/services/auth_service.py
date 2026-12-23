import base64
import binascii
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AccountSession, UserAccount


SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_LENGTH = 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_LENGTH,
        maxmem=64 * 1024 * 1024,
    )
    salt_text = base64.urlsafe_b64encode(salt).decode("ascii")
    digest_text = base64.urlsafe_b64encode(digest).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_text}${digest_text}"


DUMMY_PASSWORD_HASH = hash_password("not-a-real-account-password")


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_text, r_text, p_text, salt_text, digest_text = stored_hash.split("$")
        if (scheme, n_text, r_text, p_text) != (
            "scrypt",
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
        ):
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        if len(salt) != 16 or len(expected) != SCRYPT_LENGTH:
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=SCRYPT_LENGTH,
            maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeError, binascii.Error):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_account_session(db: Session, account: UserAccount) -> tuple[str, int]:
    lifetime_seconds = get_settings().AUTH_SESSION_DAYS * 24 * 60 * 60
    token = secrets.token_urlsafe(32)
    auth_session = AccountSession(
        user_id=account.id,
        token_hash=token_hash(token),
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=lifetime_seconds),
    )
    db.add(auth_session)
    db.commit()
    return token, lifetime_seconds


def get_authenticated_account(db: Session, token: str | None) -> UserAccount | None:
    if not token:
        return None
    auth_session = db.query(AccountSession).filter_by(token_hash=token_hash(token)).one_or_none()
    if not auth_session:
        return None
    expires_at = auth_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        db.delete(auth_session)
        db.commit()
        return None
    return db.get(UserAccount, auth_session.user_id)


def revoke_account_session(db: Session, token: str | None) -> None:
    if not token:
        return
    auth_session = db.query(AccountSession).filter_by(token_hash=token_hash(token)).one_or_none()
    if auth_session:
        db.delete(auth_session)
        db.commit()
