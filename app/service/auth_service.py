import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone
import bcrypt
import jwt
from app.repository import user_repo
from app.service.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    ValidationError,
)

JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "variantscope-dev-secret-key-change-in-prod-2026")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(user_id: int, username: str, role: str, session_id: str) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=JWT_EXPIRE_HOURS)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "sid": session_id,
        "iat": now,
        "exp": expires,
    }
    token = jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return token, expires.isoformat()


def decode_jwt_payload(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Session expired. Please sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid authentication token.") from exc


def register_user(full_name: str, email: str, password: str, role: str = "analyst") -> dict:
    clean_email = email.strip().lower()
    clean_name = full_name.strip()

    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValidationError("Please enter a valid email address.")
    if len(clean_name) < 2:
        raise ValidationError("Full name must be at least 2 characters.")
    if len(password) < 6:
        raise ValidationError("Password must be at least 6 characters.")

    pw_hash = hash_password(password)
    now = datetime.now(timezone.utc).isoformat()

    try:
        user = user_repo.create_user(
            username=clean_email,
            full_name=clean_name,
            password_hash=pw_hash,
            role=role,
            created_at=now,
        )
    except user_repo.DuplicateUserError as exc:
        raise ConflictError("An account with this email already exists. Please sign in instead.") from exc

    session_id = str(uuid.uuid4())
    token, expires_at = create_access_token(user["user_id"], user["username"], user["role"], session_id)
    user_repo.create_session(
        session_id=session_id,
        user_id=user["user_id"],
        token_hash=hash_token(token),
        expires_at=expires_at,
        created_at=now,
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _format_public_user(user),
    }


def login_user(email: str, password: str) -> dict:
    clean_email = email.strip().lower()
    user = user_repo.get_user_by_username(clean_email)

    if not user or not verify_password(password, user["password_hash"]):
        raise AuthenticationError("Invalid email or password.")
    if not user.get("is_active", 1):
        raise AuthorizationError("This user account has been deactivated.")

    now = datetime.now(timezone.utc).isoformat()
    session_id = str(uuid.uuid4())
    token, expires_at = create_access_token(user["user_id"], user["username"], user["role"], session_id)
    user_repo.create_session(
        session_id=session_id,
        user_id=user["user_id"],
        token_hash=hash_token(token),
        expires_at=expires_at,
        created_at=now,
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _format_public_user(user),
    }


def verify_active_authenticated_user(token: str) -> dict:
    """
    Full 3-stage verification:
      1. Verifies JWT signature & expiry.
      2. Verifies the session exists and has not been revoked (revoked == 0).
      3. Verifies the user record exists and is active (is_active == 1).
    """
    payload = decode_jwt_payload(token)
    try:
        user_id = int(payload["sub"])
        session_id = str(payload["sid"])
    except (KeyError, ValueError, TypeError) as exc:
        raise AuthenticationError("Malformed authentication token claims.") from exc

    session = user_repo.get_session_by_id(session_id)
    if not session or session["revoked"] == 1 or session["user_id"] != user_id:
        raise AuthenticationError("Session has been revoked or is no longer valid.")

    user = user_repo.get_user_by_id(user_id)
    if not user:
        raise AuthenticationError("User account no longer exists.")
    if not user.get("is_active", 1):
        raise AuthorizationError("User account is inactive.")

    formatted = _format_public_user(user)
    formatted["session_id"] = session_id
    return formatted


def logout_session(session_id: str) -> bool:
    return user_repo.revoke_session(session_id)


def _format_public_user(user: dict) -> dict:
    return {
        "id": user["user_id"],
        "user_id": user["user_id"],
        "full_name": user.get("full_name") or user["username"],
        "email": user["username"],
        "role": user.get("role", "analyst"),
        "is_active": bool(user.get("is_active", 1)),
        "created_at": user["created_at"],
    }