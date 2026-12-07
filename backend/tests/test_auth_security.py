"""Authentication security tests."""
import os
import time

import jwt as pyjwt

from conftest import PASSWORD, auth_headers, register_and_login


def test_register_verify_login_flow(raw_client):
    c = raw_client
    r = c.post("/api/auth/register", json={
        "name": "A", "email": "a@x.local", "password": PASSWORD})
    assert r.status_code == 201
    assert r.json()["user"]["email_verified"] is False
    # Unverified cannot login
    assert c.post("/api/auth/login", json={
        "email": "a@x.local", "password": PASSWORD}).status_code == 403
    token = r.json()["verification_token"]
    assert c.post("/api/auth/verify-email",
                  json={"token": token}).status_code == 200
    # Token single-use
    assert c.post("/api/auth/verify-email",
                  json={"token": token}).status_code == 400
    r = c.post("/api/auth/login",
               json={"email": "a@x.local", "password": PASSWORD})
    assert r.status_code == 200
    assert r.cookies.get("codelab_refresh")
    assert "codelab_csrf" in c.cookies


def test_invalid_credentials_and_duplicate_email(raw_client):
    c = raw_client
    register_and_login(c, "A", "dup@x.local")
    assert c.post("/api/auth/register", json={
        "name": "B", "email": "DUP@x.local",
        "password": PASSWORD}).status_code == 409
    assert c.post("/api/auth/login", json={
        "email": "dup@x.local", "password": "WrongPassword123"}
    ).status_code == 401
    assert c.post("/api/auth/login", json={
        "email": "ghost@x.local", "password": PASSWORD}).status_code == 401


def test_weak_password_rejected(raw_client):
    assert raw_client.post("/api/auth/register", json={
        "name": "A", "email": "weak@x.local", "password": "short"}
    ).status_code == 422


def test_expired_and_tampered_access_token(raw_client):
    c = raw_client
    login = register_and_login(c, "A", "exp@x.local")
    expired = pyjwt.encode(
        {"sub": login["user"]["id"], "type": "access",
         "exp": int(time.time()) - 10},
        os.environ["JWT_SECRET"], algorithm="HS256")
    assert c.get("/api/auth/me", headers={
        "Authorization": f"Bearer {expired}"}).status_code == 401
    tampered = login["access_token"][:-3] + "abc"
    assert c.get("/api/auth/me", headers={
        "Authorization": f"Bearer {tampered}"}).status_code == 401
    assert c.get("/api/auth/me").status_code == 401


def test_refresh_rotation_and_reuse_detection(raw_client):
    c = raw_client
    register_and_login(c, "A", "rot@x.local")
    old_refresh = c.cookies.get("codelab_refresh")
    # CSRF required and bound to the refresh session
    assert c.post("/api/auth/refresh").status_code == 403
    assert c.post("/api/auth/refresh",
                  headers={"X-CSRF-Token": "wrong"}).status_code == 403
    login = c.post("/api/auth/login", json={
        "email": "rot@x.local", "password": PASSWORD}).json()
    csrf = login["csrf_token"]
    old_refresh = c.cookies.get("codelab_refresh")
    r = c.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text
    new_csrf = r.json()["csrf_token"]
    assert r.json()["access_token"]
    new_refresh = c.cookies.get("codelab_refresh")
    assert new_refresh != old_refresh
    # Cross-session CSRF: new token against old session is rejected
    c.cookies.set("codelab_refresh", old_refresh)
    assert c.post("/api/auth/refresh",
                  headers={"X-CSRF-Token": new_csrf}).status_code == 403
    # Reusing the rotated-out token revokes the family
    c.cookies.set("codelab_refresh", old_refresh)
    assert c.post("/api/auth/refresh",
                  headers={"X-CSRF-Token": csrf}).status_code == 401
    # Even the newest token is now revoked
    c.cookies.set("codelab_refresh", new_refresh)
    assert c.post("/api/auth/refresh",
                  headers={"X-CSRF-Token": new_csrf}).status_code == 401


def test_logout_and_session_revocation(raw_client):
    c = raw_client
    login = register_and_login(c, "A", "sess@x.local")
    headers = auth_headers(login)
    sessions = c.get("/api/auth/sessions", headers=headers).json()["sessions"]
    assert len(sessions) == 1 and sessions[0]["revoked"] is False
    assert c.delete(f"/api/auth/sessions/{sessions[0]['id']}",
                    headers=headers).status_code == 200
    assert c.post("/api/auth/refresh", headers={
        "X-CSRF-Token": login["csrf_token"]}).status_code == 401


def test_logout_all(raw_client):
    c = raw_client
    login = register_and_login(c, "A", "all@x.local")
    assert c.post("/api/auth/logout-all",
                  headers=auth_headers(login)).status_code == 200
    assert c.post("/api/auth/refresh", headers={
        "X-CSRF-Token": login["csrf_token"]}).status_code in (401, 403)


def test_account_lockout(raw_client, monkeypatch):
    monkeypatch.setenv("MAX_LOGIN_FAILURES", "3")
    c = raw_client
    register_and_login(c, "A", "lock@x.local")
    for _ in range(3):
        assert c.post("/api/auth/login", json={
            "email": "lock@x.local", "password": "WrongPassword123"}
        ).status_code == 401
    assert c.post("/api/auth/login", json={
        "email": "lock@x.local", "password": PASSWORD}).status_code == 423


def test_password_reset_single_use_and_revokes_sessions(raw_client):
    c = raw_client
    login = register_and_login(c, "A", "reset@x.local")
    r = c.post("/api/auth/forgot-password", json={"email": "reset@x.local"})
    token = r.json()["reset_token"]
    assert c.post("/api/auth/reset-password", json={
        "token": token, "new_password": "NewPassword456"}).status_code == 200
    # Reuse rejected
    assert c.post("/api/auth/reset-password", json={
        "token": token, "new_password": "OtherPassword789"}).status_code == 400
    # Old password dead, new works, old refresh revoked
    assert c.post("/api/auth/refresh", headers={
        "X-CSRF-Token": login["csrf_token"]}).status_code in (401, 403)
    assert c.post("/api/auth/login", json={
        "email": "reset@x.local", "password": PASSWORD}).status_code == 401
    assert c.post("/api/auth/login", json={
        "email": "reset@x.local", "password": "NewPassword456"}
    ).status_code == 200


def test_deactivated_account_cannot_login(raw_client):
    c = raw_client
    login = register_and_login(c, "A", "deact@x.local")
    assert c.post("/api/auth/deactivate",
                  headers=auth_headers(login)).status_code == 200
    assert c.post("/api/auth/login", json={
        "email": "deact@x.local", "password": PASSWORD}).status_code == 403
    assert c.get("/api/auth/me",
                 headers=auth_headers(login)).status_code == 401


def test_origin_allowlist_enforced(raw_client):
    r = raw_client.post("/api/auth/login", json={
        "email": "x@x.local", "password": PASSWORD},
        headers={"Origin": "https://evil.example.com"})
    assert r.status_code == 403
    r = raw_client.post("/api/auth/login", json={
        "email": "x@x.local", "password": PASSWORD},
        headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 401  # allowed origin, bad credentials


def test_resend_verification_generic(client):
    r = client.post("/api/auth/resend-verification",
                    json={"email": "nobody@example.com"})
    assert r.status_code == 200
    assert "verification" in r.json()["detail"]


def test_password_reset_email_link_expiry_and_no_prod_token_leak(raw_client, monkeypatch):
    from datetime import timedelta
    from urllib.parse import parse_qs, urlparse
    import re
    from app.database.connection import SessionLocal
    from app.models import AuthToken
    from app.services import auth_service, email_service

    c = raw_client
    login = register_and_login(c, "Reset User", "reset-link@x.local")

    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=10, **kwargs):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, **kwargs):
            pass

        def login(self, user, pw):
            pass

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setenv("EMAIL_MODE", "local")
    monkeypatch.setenv("FRONTEND_URL", "https://codelab.example.com/")
    monkeypatch.setenv("EXPOSE_DEV_TOKENS", "false")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_TLS", "false")
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)

    r = c.post("/api/auth/forgot-password", json={"email": "reset-link@x.local"})
    assert r.status_code == 200
    assert "reset_token" not in r.json()
    assert len(sent_messages) == 1

    msg = sent_messages[0]
    assert msg["To"] == "reset-link@x.local"
    assert msg["Subject"] == "Reset your iWilignite CodeLab password"
    text_part = msg.get_body(preferencelist=("plain",)).get_content()
    html_part = msg.get_body(preferencelist=("html",)).get_content()
    assert "2 hours" in text_part and "2 hours" in html_part
    assert "single-use" in text_part.lower()

    urls = re.findall(r"https://codelab\.example\.com/reset-password\?token=[^\s<\"]+", text_part)
    assert len(urls) == 1
    assert urls[0] in html_part
    token = parse_qs(urlparse(urls[0]).query)["token"][0]

    # Invalid token rejected
    bad = c.post("/api/auth/reset-password", json={
        "token": "not-a-valid-token", "new_password": "NewPassword456"})
    assert bad.status_code == 400
    assert "invalid" in bad.json()["detail"].lower()

    # Expired token rejected
    with SessionLocal() as db:
        row = db.query(AuthToken).filter(
            AuthToken.token_hash == auth_service.hash_token(token)).one()
        row.expires_at = auth_service.utcnow() - timedelta(minutes=5)
        db.commit()
    exp = c.post("/api/auth/reset-password", json={
        "token": token, "new_password": "NewPassword456"})
    assert exp.status_code == 400
    assert "expired" in exp.json()["detail"].lower()

    # Issue a fresh link and complete reset
    r2 = c.post("/api/auth/forgot-password", json={"email": "reset-link@x.local"})
    assert r2.status_code == 200
    assert "reset_token" not in r2.json()
    text_part2 = sent_messages[1].get_body(preferencelist=("plain",)).get_content()
    token2 = parse_qs(urlparse(re.findall(
        r"https://codelab\.example\.com/reset-password\?token=[^\s<\"]+",
        text_part2)[0]).query)["token"][0]

    ok = c.post("/api/auth/reset-password", json={
        "token": token2, "new_password": "NewPassword456"})
    assert ok.status_code == 200
    # Single-use reuse rejected
    reused = c.post("/api/auth/reset-password", json={
        "token": token2, "new_password": "AnotherPassword789"})
    assert reused.status_code == 400
    assert "already been used" in reused.json()["detail"].lower()
    # Prior refresh session revoked
    assert c.post("/api/auth/refresh", headers={
        "X-CSRF-Token": login["csrf_token"]}).status_code in (401, 403)
    # Login works with new password
    assert c.post("/api/auth/login", json={
        "email": "reset-link@x.local", "password": "NewPassword456"}).status_code == 200
