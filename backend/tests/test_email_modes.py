"""Tests for dual-mode email delivery (Mode 1: local Mailpit, Mode 2: real SMTP)."""
import logging
import re
import smtplib
from urllib.parse import parse_qs, urlparse

from app.services import email_service


class _RecordingSMTP:
    def __init__(self, records, *, fail_with=None):
        self.records = records
        self.fail_with = fail_with

    def __call__(self, host, port, timeout=15, **kwargs):
        records = self.records
        fail_with = self.fail_with

        class _Client:
            def __init__(self):
                self.entry = {
                    "host": host,
                    "port": port,
                    "tls": False,
                    "ssl": "context" in kwargs,
                    "login": None,
                    "msg": None,
                }

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def starttls(self, **tls_kwargs):
                self.entry["tls"] = True

            def login(self, user, password):
                self.entry["login"] = (user, password)

            def send_message(self, msg):
                if fail_with is not None:
                    raise fail_with
                self.entry["msg"] = msg
                records.append(self.entry)

        return _Client()


def test_mode1_local_mailpit_verify_and_reset(raw_client, monkeypatch):
    records = []
    monkeypatch.setenv("EMAIL_MODE", "local")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_TLS", "false")
    monkeypatch.setenv("SMTP_FROM", "no-reply@codelab.local")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:3000")
    monkeypatch.setenv("EXPOSE_DEV_TOKENS", "false")
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    monkeypatch.setattr(email_service.smtplib, "SMTP", _RecordingSMTP(records))

    reg = raw_client.post("/api/auth/register", json={
        "name": "Local Dev", "email": "localdev@example.com", "password": "LocalPassword123!"})
    assert reg.status_code == 201
    assert "verification_token" not in reg.json()
    assert len(records) == 1
    assert records[0]["host"] == "mailpit" and records[0]["port"] == 1025
    assert records[0]["tls"] is False and records[0]["login"] is None

    v_msg = records[0]["msg"]
    assert v_msg["To"] == "localdev@example.com"
    assert v_msg["X-CodeLab-Email-Mode"] == "local-mailpit"
    v_text = v_msg.get_body(preferencelist=("plain",)).get_content()
    v_html = v_msg.get_body(preferencelist=("html",)).get_content()
    assert "Mailpit" in v_text and "Mailpit" in v_html
    v_urls = re.findall(r"http://localhost:3000/verify-email\?token=[^\s<\"]+", v_text)
    assert len(v_urls) == 1 and v_urls[0] in v_html
    v_tok = parse_qs(urlparse(v_urls[0]).query)["token"][0]
    assert raw_client.post("/api/auth/verify-email", json={"token": v_tok}).status_code == 200

    fp = raw_client.post("/api/auth/forgot-password", json={"email": "localdev@example.com"})
    assert fp.status_code == 200
    assert "reset_token" not in fp.json()
    assert len(records) == 2
    r_msg = records[1]["msg"]
    assert r_msg["X-CodeLab-Email-Mode"] == "local-mailpit"
    r_text = r_msg.get_body(preferencelist=("plain",)).get_content()
    r_urls = re.findall(r"http://localhost:3000/reset-password\?token=[^\s<\"]+", r_text)
    assert len(r_urls) == 1
    r_tok = parse_qs(urlparse(r_urls[0]).query)["token"][0]
    assert raw_client.post("/api/auth/reset-password", json={
        "token": r_tok, "new_password": "LocalNewPassword456!"}).status_code == 200


def test_modes_are_mutually_exclusive(raw_client, monkeypatch):
    # local mode rejects external SMTP host
    monkeypatch.setenv("EMAIL_MODE", "local")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    r1 = raw_client.post("/api/auth/register", json={
        "name": "Bad1", "email": "bad1@example.com", "password": "BadPassword123!"})
    assert r1.status_code == 503

    # local mode rejects SMTP credentials
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_USER", "user@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    r2 = raw_client.post("/api/auth/register", json={
        "name": "Bad2", "email": "bad2@example.com", "password": "BadPassword123!"})
    assert r2.status_code == 503

    # smtp mode rejects mailpit host
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    r3 = raw_client.post("/api/auth/register", json={
        "name": "Bad3", "email": "bad3@example.com", "password": "BadPassword123!"})
    assert r3.status_code == 503


def test_mode2_real_smtp_gmail_starttls_and_ssl(raw_client, monkeypatch, caplog):
    records = []
    caplog.set_level(logging.INFO, logger="codelab.email")
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_TLS", "true")
    monkeypatch.setenv("SMTP_SSL", "false")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret-app-password")
    monkeypatch.setenv("SMTP_FROM", "CodeLab <sender@gmail.com>")
    monkeypatch.setenv("FRONTEND_URL", "https://codelab.prod.example.com")
    monkeypatch.setenv("EXPOSE_DEV_TOKENS", "false")
    monkeypatch.setattr(email_service.smtplib, "SMTP", _RecordingSMTP(records))

    reg = raw_client.post("/api/auth/register", json={
        "name": "Real User", "email": "real.user@gmail.com", "password": "RealPassword123!"})
    assert reg.status_code == 201
    assert "verification_token" not in reg.json()
    assert len(records) == 1
    rec = records[0]
    assert rec["host"] == "smtp.gmail.com" and rec["port"] == 587
    assert rec["tls"] is True and rec["ssl"] is False
    assert rec["login"] == ("sender@gmail.com", "super-secret-app-password")

    msg = rec["msg"]
    assert msg["From"] == "CodeLab <sender@gmail.com>"
    assert msg["To"] == "real.user@gmail.com"
    assert msg.get("X-CodeLab-Email-Mode") is None
    v_text = msg.get_body(preferencelist=("plain",)).get_content()
    v_html = msg.get_body(preferencelist=("html",)).get_content()
    assert "Mailpit" not in v_text and "Mailpit" not in v_html
    v_urls = re.findall(r"https://codelab\.prod\.example\.com/verify-email\?token=[^\s<\"]+", v_text)
    assert len(v_urls) == 1 and v_urls[0] in v_html
    v_tok = parse_qs(urlparse(v_urls[0]).query)["token"][0]
    assert raw_client.post("/api/auth/verify-email", json={"token": v_tok}).status_code == 200

    # Test SSL (port 465) for password reset
    ssl_records = []
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_SSL", "true")
    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", _RecordingSMTP(ssl_records))

    fp = raw_client.post("/api/auth/forgot-password", json={"email": "real.user@gmail.com"})
    assert fp.status_code == 200
    assert "reset_token" not in fp.json()
    assert len(ssl_records) == 1
    assert ssl_records[0]["port"] == 465 and ssl_records[0]["ssl"] is True
    r_text = ssl_records[0]["msg"].get_body(preferencelist=("plain",)).get_content()
    r_urls = re.findall(r"https://codelab\.prod\.example\.com/reset-password\?token=[^\s<\"]+", r_text)
    assert len(r_urls) == 1
    r_tok = parse_qs(urlparse(r_urls[0]).query)["token"][0]
    assert raw_client.post("/api/auth/reset-password", json={
        "token": r_tok, "new_password": "RealNewPassword456!"}).status_code == 200
    assert raw_client.post("/api/auth/login", json={
        "email": "real.user@gmail.com", "password": "RealNewPassword456!"}).status_code == 200

    # Ensure credentials and tokens never appear in logs
    logs_text = caplog.text
    assert "super-secret-app-password" not in logs_text
    assert v_tok not in logs_text
    assert r_tok not in logs_text


def test_smtp_delivery_failure_returns_502_and_rolls_back(raw_client, monkeypatch, caplog):
    caplog.set_level(logging.ERROR, logger="codelab.email")
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_TLS", "true")
    monkeypatch.setenv("SMTP_SSL", "false")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "super-secret-app-password")
    monkeypatch.setenv("SMTP_FROM", "sender@gmail.com")
    monkeypatch.setattr(
        email_service.smtplib,
        "SMTP",
        _RecordingSMTP([], fail_with=smtplib.SMTPAuthenticationError(535, b"Bad credentials")),
    )

    r = raw_client.post("/api/auth/register", json={
        "name": "Fail User", "email": "fail.smtp@example.com", "password": "FailPassword123!"})
    assert r.status_code == 502
    assert "verification_token" not in r.json()
    assert "super-secret-app-password" not in caplog.text
    assert "SMTPAuthenticationError" in caplog.text

    # Uncommitted user was rolled back, so fixing SMTP allows clean registration
    records = []
    monkeypatch.setattr(email_service.smtplib, "SMTP", _RecordingSMTP(records))
    r_ok = raw_client.post("/api/auth/register", json={
        "name": "Fail User", "email": "fail.smtp@example.com", "password": "FailPassword123!"})
    assert r_ok.status_code == 201

    # Password reset also fails closed (502) if SMTP fails
    monkeypatch.setattr(
        email_service.smtplib,
        "SMTP",
        _RecordingSMTP([], fail_with=OSError("Connection refused")),
    )
    fp_fail = raw_client.post("/api/auth/forgot-password", json={"email": "fail.smtp@example.com"})
    assert fp_fail.status_code == 502


def test_production_startup_validation_fail_closed(monkeypatch):
    import pytest

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("EXPOSE_DEV_TOKENS", "false")
    monkeypatch.setenv("FRONTEND_URL", "https://codelab.example.com")

    # Local Mailpit mode forbidden in production
    monkeypatch.setenv("EMAIL_MODE", "local")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    with pytest.raises(email_service.EmailConfigurationError, match="EMAIL_MODE=smtp"):
        email_service.validate_startup_config()

    # Production SMTP rejects missing/mailpit host
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    with pytest.raises(email_service.EmailConfigurationError, match="Mailpit"):
        email_service.validate_startup_config()

    # Production rejects localhost or http FRONTEND_URL
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-pw")
    monkeypatch.setenv("SMTP_FROM", "sender@gmail.com")
    for bad_url in ("http://localhost:3000", "http://codelab.example.com", "https://localhost"):
        monkeypatch.setenv("FRONTEND_URL", bad_url)
        with pytest.raises(email_service.EmailConfigurationError, match="FRONTEND_URL"):
            email_service.validate_startup_config()

    # Production rejects EXPOSE_DEV_TOKENS=true
    monkeypatch.setenv("FRONTEND_URL", "https://codelab.example.com")
    monkeypatch.setenv("EXPOSE_DEV_TOKENS", "true")
    with pytest.raises(email_service.EmailConfigurationError, match="EXPOSE_DEV_TOKENS"):
        email_service.validate_startup_config()

    # Valid production config passes
    monkeypatch.setenv("EXPOSE_DEV_TOKENS", "false")
    settings = email_service.validate_startup_config()
    assert settings is not None and settings.mode == "smtp"
    assert settings.host == "smtp.gmail.com" and settings.port == 587


def test_invitation_email_has_clickable_url_and_single_use(raw_client, monkeypatch):
    from conftest import auth_headers, register_and_login

    records = []
    monkeypatch.setenv("EMAIL_MODE", "smtp")
    monkeypatch.setenv("SMTP_HOST", "smtp.sendgrid.net")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_TLS", "true")
    monkeypatch.setenv("SMTP_SSL", "false")
    monkeypatch.setenv("SMTP_USER", "apikey")
    monkeypatch.setenv("SMTP_PASSWORD", "sg-secret")
    monkeypatch.setenv("SMTP_FROM", "no-reply@codelab.example.com")
    monkeypatch.setenv("FRONTEND_URL", "https://codelab.example.com")
    monkeypatch.setenv("EXPOSE_DEV_TOKENS", "false")
    monkeypatch.setattr(email_service.smtplib, "SMTP", _RecordingSMTP(records))

    # Admin registers & verifies via SMTP capture (EXPOSE_DEV_TOKENS=false)
    adm_reg = raw_client.post("/api/auth/register", json={
        "name": "Admin", "email": "admin-inv@example.com", "password": "AdminPassword123!"})
    assert adm_reg.status_code == 201 and "verification_token" not in adm_reg.json()
    adm_ver_url = re.findall(
        r"https://codelab\.example\.com/verify-email\?token=[^\s<\"]+",
        records[-1]["msg"].get_body(preferencelist=("plain",)).get_content())[0]
    adm_ver_tok = parse_qs(urlparse(adm_ver_url).query)["token"][0]
    assert raw_client.post("/api/auth/verify-email", json={"token": adm_ver_tok}).status_code == 200
    admin = raw_client.post("/api/auth/login", json={
        "email": "admin-inv@example.com", "password": "AdminPassword123!"}).json()
    t_resp = raw_client.post("/api/tenants", json={"name": "Acme Corp", "slug": "acme-corp"},
                             headers=auth_headers(admin))
    assert t_resp.status_code == 201
    tenant_id = t_resp.json()["id"]

    # Register invitee cleanly with real email verification link
    inv_reg = raw_client.post("/api/auth/register", json={
        "name": "Invitee", "email": "invitee@example.com", "password": "InviteePassword123!"})
    assert inv_reg.status_code == 201
    assert "verification_token" not in inv_reg.json()
    ver_url = re.findall(
        r"https://codelab\.example\.com/verify-email\?token=[^\s<\"]+",
        records[-1]["msg"].get_body(preferencelist=("plain",)).get_content())[0]
    ver_tok = parse_qs(urlparse(ver_url).query)["token"][0]
    assert raw_client.post("/api/auth/verify-email", json={"token": ver_tok}).status_code == 200
    invitee_login = raw_client.post("/api/auth/login", json={
        "email": "invitee@example.com", "password": "InviteePassword123!"}).json()

    # Invite member
    inv = raw_client.post(f"/api/tenants/{tenant_id}/invitations",
                          headers=auth_headers(admin, tenant_id),
                          json={"email": "invitee@example.com", "role": "candidate"})
    assert inv.status_code == 201
    assert "invitation_token" not in inv.json()

    inv_msg = records[-1]["msg"]
    inv_text = inv_msg.get_body(preferencelist=("plain",)).get_content()
    inv_html = inv_msg.get_body(preferencelist=("html",)).get_content()
    assert "7 days" in inv_text and "7 days" in inv_html
    inv_urls = re.findall(r"https://codelab\.example\.com/accept-invitation\?token=[^\s<\"]+", inv_text)
    assert len(inv_urls) == 1 and inv_urls[0] in inv_html
    inv_tok = parse_qs(urlparse(inv_urls[0]).query)["token"][0]

    # Accept once -> 200, reuse -> 400
    acc = raw_client.post("/api/invitations/accept",
                          headers=auth_headers(invitee_login),
                          json={"token": inv_tok})
    assert acc.status_code == 200 and acc.json()["role"] == "candidate"
    assert raw_client.post("/api/invitations/accept",
                           headers=auth_headers(invitee_login),
                           json={"token": inv_tok}).status_code == 400


def test_forgot_password_and_resend_rate_limits_uniform(raw_client):
    for _ in range(5):
        r = raw_client.post("/api/auth/forgot-password", json={"email": "nobody-rl@example.com"})
        assert r.status_code == 200
    assert raw_client.post("/api/auth/forgot-password",
                           json={"email": "nobody-rl@example.com"}).status_code == 429

    for _ in range(3):
        r = raw_client.post("/api/auth/resend-verification", json={"email": "nobody-rl2@example.com"})
        assert r.status_code == 200
    assert raw_client.post("/api/auth/resend-verification",
                           json={"email": "nobody-rl2@example.com"}).status_code == 429

