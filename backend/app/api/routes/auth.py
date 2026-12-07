"""Authentication routes. Refresh token in HttpOnly cookie; access token
in response body (frontend keeps it in memory only). CSRF double-submit
protects cookie-authenticated refresh/logout."""
import os
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.config import cookie_samesite, cookie_secure, refresh_token_days
from ...database.connection import get_db
from ...models import RefreshSession, User
from ...services import audit_service, auth_service
from ...services.authorization import correlation_id, get_current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])
REFRESH_COOKIE = "codelab_refresh"
CSRF_COOKIE = "codelab_csrf"


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenRequest(BaseModel):
    token: str


class ForgotRequest(BaseModel):
    email: str


class ResetRequest(BaseModel):
    token: str
    new_password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


def _set_auth_cookies(response: Response, raw_refresh: str,
                      csrf_token: str = "") -> None:
    response.set_cookie(
        REFRESH_COOKIE, raw_refresh, httponly=True, secure=cookie_secure(),
        samesite=cookie_samesite(), path="/api/auth",
        max_age=refresh_token_days() * 24 * 3600)
    response.set_cookie(
        CSRF_COOKIE, csrf_token or secrets.token_urlsafe(32), httponly=False,
        secure=cookie_secure(), samesite=cookie_samesite(), path="/",
        max_age=refresh_token_days() * 24 * 3600)


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _require_csrf(request: Request, db: Session) -> None:
    auth_service.validate_csrf(
        db, request.cookies.get(REFRESH_COOKIE, ""),
        request.headers.get("x-csrf-token", ""))


@router.post("/register", status_code=201)
def register(body: RegisterRequest, request: Request,
             db: Session = Depends(get_db)):
    return auth_service.register(db, body.name, body.email, body.password,
                                 correlation_id(request))


@router.post("/verify-email")
def verify_email(body: TokenRequest, request: Request,
                 db: Session = Depends(get_db)):
    return auth_service.verify_email(db, body.token, correlation_id(request))


@router.post("/resend-verification")
def resend_verification(body: ForgotRequest, request: Request,
                        db: Session = Depends(get_db)):
    return auth_service.resend_verification(
        db, body.email, correlation_id(request))


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response,
          db: Session = Depends(get_db)):
    result, raw_refresh = auth_service.login(
        db, body.email, body.password,
        user_agent=request.headers.get("user-agent", ""),
        ip=request.client.host if request.client else "",
        correlation_id=correlation_id(request))
    _set_auth_cookies(response, raw_refresh, result.get('csrf_token',''))
    return result


@router.post("/refresh")
def refresh(request: Request, response: Response,
            db: Session = Depends(get_db)):
    _require_csrf(request, db)
    result, raw_refresh = auth_service.refresh(
        db, request.cookies.get(REFRESH_COOKIE, ""),
        user_agent=request.headers.get("user-agent", ""),
        ip=request.client.host if request.client else "",
        correlation_id=correlation_id(request))
    _set_auth_cookies(response, raw_refresh, result.get('csrf_token',''))
    return result


@router.post("/logout")
def logout(request: Request, response: Response,
           db: Session = Depends(get_db)):
    _require_csrf(request, db)
    auth_service.logout(db, request.cookies.get(REFRESH_COOKIE, ""), None,
                        correlation_id(request))
    _clear_auth_cookies(response)
    return {"detail": "Logged out"}


@router.post("/logout-all")
def logout_all(request: Request, response: Response,
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    auth_service.revoke_all_sessions(db, user, correlation_id(request))
    _clear_auth_cookies(response)
    return {"detail": "All sessions revoked"}


@router.get("/me")
def me(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"user": auth_service.user_obj(user),
            "memberships": auth_service.memberships(db, user.id)}


@router.get("/sessions")
def sessions(db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    rows = db.scalars(select(RefreshSession).where(
        RefreshSession.user_id == user.id)
        .order_by(RefreshSession.created_at.desc()))
    return {"sessions": [
        {"id": s.id, "user_agent": s.user_agent, "ip_address": s.ip_address,
         "created_at": s.created_at.isoformat() if s.created_at else None,
         "last_used_at": s.last_used_at.isoformat() if s.last_used_at else None,
         "expires_at": s.expires_at.isoformat() if s.expires_at else None,
         "revoked": s.revoked_at is not None} for s in rows]}


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, request: Request,
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    session = db.scalar(select(RefreshSession).where(
        RefreshSession.id == session_id, RefreshSession.user_id == user.id))
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    from ...services.auth_service import utcnow
    session.revoked_at = utcnow()
    audit_service.record(db, "auth.session_revoked", actor_user_id=user.id,
                         resource_type="session", resource_id=session.id,
                         correlation_id=correlation_id(request))
    db.commit()
    return {"detail": "Session revoked"}


@router.post("/forgot-password")
def forgot_password(body: ForgotRequest, request: Request,
                    db: Session = Depends(get_db)):
    return auth_service.forgot_password(db, body.email, correlation_id(request))


@router.post("/reset-password")
def reset_password(body: ResetRequest, request: Request,
                   db: Session = Depends(get_db)):
    return auth_service.reset_password(db, body.token, body.new_password,
                                       correlation_id(request))


@router.post("/change-password")
def change_password(body: ChangePasswordRequest, request: Request,
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    return auth_service.change_password(
        db, user, body.current_password, body.new_password,
        correlation_id(request))


@router.post("/deactivate")
def deactivate(request: Request, response: Response,
               db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    user.status = "deactivated"
    auth_service.revoke_all_sessions(db, user, correlation_id(request))
    audit_service.record(db, "auth.account_deactivated", actor_user_id=user.id,
                         resource_type="user", resource_id=user.id,
                         correlation_id=correlation_id(request))
    db.commit()
    _clear_auth_cookies(response)
    return {"detail": "Account deactivated"}


# --- Google OAuth (optional; enabled only when configured) -----------------
@router.get("/google/login")
def google_login(response: Response):
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "")
    if not client_id:
        raise HTTPException(status_code=501,
                            detail="Google OAuth is not configured")
    state = secrets.token_urlsafe(32)
    params = urlencode({
        "client_id": client_id,
        "redirect_uri": os.environ.get("GOOGLE_REDIRECT_URI", ""),
        "response_type": "code", "scope": "openid email profile",
        "state": state})
    response.set_cookie("codelab_oauth_state", state, httponly=True,
                        secure=cookie_secure(), samesite="lax", max_age=600)
    response.status_code = 307
    response.headers["location"] = \
        f"https://accounts.google.com/o/oauth2/v2/auth?{params}"
    return response


@router.get("/google/callback")
def google_callback(code: str, state: str, request: Request,
                    response: Response, db: Session = Depends(get_db)):
    if not os.environ.get("GOOGLE_CLIENT_ID"):
        raise HTTPException(status_code=501,
                            detail="Google OAuth is not configured")
    if not secrets.compare_digest(
            state, request.cookies.get("codelab_oauth_state", "")):
        raise HTTPException(status_code=403, detail="OAuth state mismatch")
    import jwt as pyjwt
    token_resp = httpx.post("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        "redirect_uri": os.environ.get("GOOGLE_REDIRECT_URI", ""),
        "grant_type": "authorization_code"}, timeout=10)
    if token_resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Google token exchange failed")
    id_token = token_resp.json().get("id_token", "")
    jwks = pyjwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs")
    claims = pyjwt.decode(
        id_token, jwks.get_signing_key_from_jwt(id_token).key,
        algorithms=["RS256"], audience=os.environ["GOOGLE_CLIENT_ID"])
    email = claims["email"].lower()
    user = auth_service.find_user_by_email(db, email)
    if user is None:
        user = User(name=claims.get("name", email), email=email,
                    password_hash=None, email_verified=True)
        db.add(user)
        db.flush()
    if user.status != "active":
        raise HTTPException(status_code=403, detail="Account is deactivated")
    session, raw_refresh, csrf_raw = auth_service._new_session(
        db, user, None, request.headers.get("user-agent", ""),
        request.client.host if request.client else "")
    audit_service.record(db, "auth.login_google", actor_user_id=user.id,
                         correlation_id=correlation_id(request))
    db.commit()
    _set_auth_cookies(response, raw_refresh, csrf_raw)
    from ...core.security import create_access_token
    return {"access_token": create_access_token(user.id, session.id),
            "token_type": "bearer", "csrf_token": csrf_raw,
            "user": auth_service.user_obj(user),
            "memberships": auth_service.memberships(db, user.id)}
