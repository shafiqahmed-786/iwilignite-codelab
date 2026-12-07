"""Authentication: registration, verification, login, rotating refresh
sessions with reuse detection, lockout, password reset, invitations."""
import json
import logging
import threading
import time
from collections import defaultdict
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..core.config import (expose_dev_tokens, lockout_minutes,
                           max_login_failures, refresh_token_days,
                           require_email_verification)
from ..core.security import (create_access_token, hash_password, hash_token,
                             new_opaque_token, normalize_email,
                             validate_password_strength, valid_email,
                             verify_password)
from ..database.context import is_postgres, set_context
from ..models import AuthToken, RefreshSession, Tenant, TenantMembership, User
from . import audit_service, email_service
from .email_service import (build_password_reset_email,
                            build_verification_email, frontend_base_url,
                            send_email)

logger = logging.getLogger(__name__)

_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_BUCKETS: dict[tuple[str, str], list[float]] = defaultdict(list)


def _enforce_email_rate_limit(purpose: str, normalized_email: str,
                              max_requests: int = 5,
                              window_seconds: int = 3600) -> None:
    """Uniform per-email rate limit so neither existing nor missing accounts leak."""
    now = time.monotonic()
    key = (purpose, hash_token(normalized_email))
    with _RATE_LIMIT_LOCK:
        hits = [t for t in _RATE_LIMIT_BUCKETS[key] if now - t < window_seconds]
        if len(hits) >= max_requests:
            _RATE_LIMIT_BUCKETS[key] = hits
            raise HTTPException(
                status_code=429,
                detail="Too many email requests; please try again later",
            )
        hits.append(now)
        _RATE_LIMIT_BUCKETS[key] = hits


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def find_user_by_email(db: Session, email: str) -> User | None:
    """Pre-auth lookup. On PostgreSQL this goes through a narrow
    SECURITY DEFINER function (users table is RLS-protected); the
    returned id establishes the user context for subsequent queries."""
    if is_postgres(db):
        uid = db.execute(text("SELECT app_find_user_by_email(:email)"),
                         {"email": email}).scalar()
        if not uid:
            return None
        set_context(db, user_id=str(uid))
        return db.get(User, str(uid))
    return db.scalar(select(User).where(User.email == email))


def user_obj(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email,
            "email_verified": bool(u.email_verified), "status": u.status,
            "is_super_admin": bool(u.is_super_admin),
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "created_at": u.created_at.isoformat() if u.created_at else None}


def memberships(db: Session, user_id: str) -> list[dict]:
    rows = db.execute(
        select(TenantMembership, Tenant)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .where(TenantMembership.user_id == user_id)
        .order_by(Tenant.name)).all()
    return [{"membership_id": m.id, "tenant_id": t.id, "tenant_name": t.name,
             "tenant_slug": t.slug, "tenant_status": t.status,
             "role": m.role, "status": m.status} for m, t in rows]


def issue_auth_token(db: Session, purpose: str, user_id: str | None,
                     hours: float, metadata: dict | None = None) -> str:
    raw = new_opaque_token()
    db.add(AuthToken(user_id=user_id, purpose=purpose,
                     token_hash=hash_token(raw),
                     metadata_json=json.dumps(metadata or {}),
                     expires_at=utcnow() + timedelta(hours=hours)))
    db.flush()
    return raw


def consume_auth_token(db: Session, purpose: str, raw: str) -> AuthToken:
    if is_postgres(db):
        result = db.execute(
            text("SELECT user_id, metadata_json FROM "
                 "app_consume_auth_token(:hash, :purpose)"),
            {"hash": hash_token(raw or ""), "purpose": purpose}).first()
        if result is None:
            raise HTTPException(status_code=400,
                                detail="Invalid or expired token")
        if result[0]:
            set_context(db, user_id=str(result[0]))
        return AuthToken(user_id=str(result[0]) if result[0] else None,
                         purpose=purpose, metadata_json=result[1] or "{}",
                         expires_at=utcnow())
    row = db.scalar(select(AuthToken).where(
        AuthToken.token_hash == hash_token(raw or ""),
        AuthToken.purpose == purpose))
    if row is None:
        raise HTTPException(status_code=400, detail="Invalid token")
    if row.used_at is not None:
        raise HTTPException(status_code=400, detail="Token has already been used")
    if _aware(row.expires_at) < utcnow():
        raise HTTPException(status_code=400, detail="Token has expired")
    row.used_at = utcnow()
    db.flush()
    return row


def register(db: Session, name: str, email: str, password: str,
             correlation_id="") -> dict:
    email = normalize_email(email)
    if not valid_email(email):
        raise HTTPException(status_code=422, detail="Invalid email address")
    if not (name or "").strip():
        raise HTTPException(status_code=422, detail="Name is required")
    validate_password_strength(password)
    if find_user_by_email(db, email) is not None:
        raise HTTPException(status_code=409,
                            detail="An account with this email already exists")
    user = User(name=name.strip(), email=email,
                password_hash=hash_password(password),
                email_verified=not require_email_verification())
    db.add(user)
    db.flush()
    set_context(db, user_id=user.id)
    result = {"user": user_obj(user)}
    if require_email_verification():
        token = issue_auth_token(db, "verify_email", user.id, hours=48)
        verify_url = f"{frontend_base_url()}/verify-email?{urlencode({'token': token})}"
        text_body, html_body = build_verification_email(verify_url, token, expiry_hours=48)
        send_email(email, "Verify your iWilignite CodeLab account",
                   text_body, html_body=html_body)
        if expose_dev_tokens():
            result["verification_token"] = token
    audit_service.record(db, "auth.register", actor_user_id=user.id,
                         resource_type="user", resource_id=user.id,
                         correlation_id=correlation_id)
    db.commit()
    return result


def verify_email(db: Session, token: str, correlation_id="") -> dict:
    row = consume_auth_token(db, "verify_email", token)
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid token")
    user.email_verified = True
    audit_service.record(db, "auth.email_verified", actor_user_id=user.id,
                         resource_type="user", resource_id=user.id,
                         correlation_id=correlation_id)
    db.commit()
    return {"user": user_obj(user)}


def _new_session(db: Session, user: User, family_id: str | None,
                 user_agent: str, ip: str) -> tuple[RefreshSession, str, str]:
    raw = new_opaque_token()
    csrf_raw = new_opaque_token()
    session = RefreshSession(
        user_id=user.id, family_id=family_id or str(uuid.uuid4()),
        token_hash=hash_token(raw), csrf_hash=hash_token(csrf_raw),
        user_agent=user_agent[:500], ip_address=ip[:100],
        expires_at=utcnow() + timedelta(days=refresh_token_days()))
    db.add(session)
    db.flush()
    return session, raw, csrf_raw


def find_refresh_session(db: Session, raw_token: str) -> RefreshSession | None:
    if not raw_token:
        return None
    if is_postgres(db):
        row = db.execute(
            text("SELECT id, user_id FROM app_find_refresh_session(:hash)"),
            {"hash": hash_token(raw_token)}).first()
        if row is None:
            return None
        set_context(db, user_id=str(row[1]))
        return db.get(RefreshSession, str(row[0]))
    return db.scalar(select(RefreshSession).where(
        RefreshSession.token_hash == hash_token(raw_token)))


def validate_csrf(db: Session, raw_refresh: str, csrf_header: str) -> None:
    """CSRF token is bound to the refresh session (hash stored on the
    session row); it is issued in the login/refresh response body and
    kept in frontend memory, so no JS-readable cookie is required."""
    import secrets as _secrets
    session = find_refresh_session(db, raw_refresh)
    if (session is None or not csrf_header or not session.csrf_hash
            or not _secrets.compare_digest(session.csrf_hash,
                                          hash_token(csrf_header))):
        raise HTTPException(status_code=403,
                            detail="CSRF token missing or invalid")


def login(db: Session, email: str, password: str, user_agent="",
          ip="", correlation_id="") -> tuple[dict, str]:
    email = normalize_email(email)
    user = find_user_by_email(db, email)
    now = utcnow()
    if user is not None and user.locked_until and _aware(user.locked_until) > now:
        audit_service.record(db, "auth.login_locked", actor_user_id=user.id,
                             result="denied", correlation_id=correlation_id,
                             commit=True)
        raise HTTPException(status_code=423,
                            detail="Account temporarily locked after failed logins")
    if user is None or not verify_password(password, user.password_hash):
        if user is not None:
            user.failed_login_count = (user.failed_login_count or 0) + 1
            if user.failed_login_count >= max_login_failures():
                user.locked_until = now + timedelta(minutes=lockout_minutes())
                user.failed_login_count = 0
            audit_service.record(db, "auth.login_failed",
                                 actor_user_id=user.id, result="denied",
                                 correlation_id=correlation_id)
            db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.status != "active":
        raise HTTPException(status_code=403, detail="Account is deactivated")
    if require_email_verification() and not user.email_verified:
        raise HTTPException(status_code=403,
                            detail="Email address is not verified")
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    session, raw_refresh, csrf_raw = _new_session(db, user, None, user_agent, ip)
    audit_service.record(db, "auth.login", actor_user_id=user.id,
                         resource_type="session", resource_id=session.id,
                         correlation_id=correlation_id)
    db.commit()
    return ({"access_token": create_access_token(user.id, session.id),
             "token_type": "bearer", "csrf_token": csrf_raw,
             "user": user_obj(user),
             "memberships": memberships(db, user.id)}, raw_refresh)


def refresh(db: Session, raw_token: str, user_agent="", ip="",
            correlation_id="") -> tuple[dict, str]:
    if not raw_token:
        raise HTTPException(status_code=401, detail="Missing refresh token")
    session = find_refresh_session(db, raw_token)
    if session is None:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    if session.revoked_at is not None:
        # Reuse of a rotated/revoked token: revoke the whole family.
        for s in db.scalars(select(RefreshSession).where(
                RefreshSession.family_id == session.family_id)):
            s.revoked_at = s.revoked_at or utcnow()
        audit_service.record(db, "auth.refresh_reuse_detected",
                             actor_user_id=session.user_id, result="denied",
                             resource_type="session", resource_id=session.id,
                             correlation_id=correlation_id)
        db.commit()
        raise HTTPException(status_code=401,
                            detail="Refresh token reuse detected; sessions revoked")
    if _aware(session.expires_at) < utcnow():
        raise HTTPException(status_code=401, detail="Refresh token expired")
    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=403, detail="Account is deactivated")
    new_session, raw_refresh, csrf_raw = _new_session(
        db, user, session.family_id, user_agent, ip)
    session.revoked_at = utcnow()
    session.replaced_by_id = new_session.id
    session.last_used_at = utcnow()
    audit_service.record(db, "auth.refresh", actor_user_id=user.id,
                         resource_type="session", resource_id=new_session.id,
                         correlation_id=correlation_id)
    db.commit()
    return ({"access_token": create_access_token(user.id, new_session.id),
             "token_type": "bearer", "csrf_token": csrf_raw,
             "user": user_obj(user),
             "memberships": memberships(db, user.id)}, raw_refresh)


def logout(db: Session, raw_token: str, user: User | None,
           correlation_id="") -> None:
    if raw_token:
        session = find_refresh_session(db, raw_token)
        if session is not None and session.revoked_at is None:
            session.revoked_at = utcnow()
    audit_service.record(db, "auth.logout",
                         actor_user_id=user.id if user else None,
                         correlation_id=correlation_id)
    db.commit()


def revoke_all_sessions(db: Session, user: User, correlation_id="") -> None:
    for s in db.scalars(select(RefreshSession).where(
            RefreshSession.user_id == user.id,
            RefreshSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    audit_service.record(db, "auth.logout_all", actor_user_id=user.id,
                         correlation_id=correlation_id)
    db.commit()


def forgot_password(db: Session, email: str, correlation_id="") -> dict:
    email = normalize_email(email)
    _enforce_email_rate_limit("password_reset", email, max_requests=5)
    user = find_user_by_email(db, email)
    result: dict = {"detail": "If the account exists, a reset token was issued"}
    if user is not None:
        token = issue_auth_token(db, "password_reset", user.id, hours=2)
        reset_url = f"{frontend_base_url()}/reset-password?{urlencode({'token': token})}"
        text_body, html_body = build_password_reset_email(reset_url, token, expiry_hours=2)
        send_email(email, "Reset your iWilignite CodeLab password",
                   text_body, html_body=html_body)
        if expose_dev_tokens():
            result["reset_token"] = token
        audit_service.record(db, "auth.password_reset_requested",
                             actor_user_id=user.id,
                             correlation_id=correlation_id)
        db.commit()
    return result


def reset_password(db: Session, token: str, new_password: str,
                   correlation_id="") -> dict:
    validate_password_strength(new_password)
    row = consume_auth_token(db, "password_reset", token)
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid token")
    user.password_hash = hash_password(new_password)
    user.failed_login_count = 0
    user.locked_until = None
    for s in db.scalars(select(RefreshSession).where(
            RefreshSession.user_id == user.id,
            RefreshSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    audit_service.record(db, "auth.password_reset", actor_user_id=user.id,
                         correlation_id=correlation_id)
    db.commit()
    return {"detail": "Password updated; all sessions revoked"}


def change_password(db: Session, user: User, current: str, new: str,
                    correlation_id="") -> dict:
    if not verify_password(current, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    validate_password_strength(new)
    user.password_hash = hash_password(new)
    audit_service.record(db, "auth.password_changed", actor_user_id=user.id,
                         correlation_id=correlation_id)
    db.commit()
    return {"detail": "Password changed"}


def resend_verification(db: Session, email: str, correlation_id="") -> dict:
    """Rate-limited resend; generic response (no account enumeration)."""
    email = normalize_email(email)
    _enforce_email_rate_limit("verify_email", email, max_requests=3)
    user = find_user_by_email(db, email)
    if user is not None and not user.email_verified:
        set_context(db, user_id=user.id)
        recent = db.scalar(select(func.count()).select_from(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == "verify_email",
            AuthToken.created_at > utcnow() - timedelta(hours=1))) or 0
        if recent >= 3:
            raise HTTPException(status_code=429,
                                detail="Too many verification emails; try later")
        token = issue_auth_token(db, "verify_email", user.id, hours=24)
        verify_url = f"{frontend_base_url()}/verify-email?{urlencode({'token': token})}"
        text_body, html_body = build_verification_email(verify_url, token, expiry_hours=24)
        send_email(email, "Verify your iWilignite CodeLab account",
                   text_body, html_body=html_body)
        db.commit()
    return {"detail": "If the account needs verification, an email was sent"}
