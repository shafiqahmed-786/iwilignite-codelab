"""Dual-mode email delivery: local Mailpit vs real SMTP provider.

Mode 1 (EMAIL_MODE=local):
  Local development only — delivers to Mailpit (default mailpit:1025, no TLS).
  Rejects external SMTP hosts or credentials so local and real modes stay
  mutually exclusive.

Mode 2 (EMAIL_MODE=smtp):
  Real SMTP delivery (Gmail SMTP, SES, Postmark, SendGrid, etc.) configured
  exclusively via environment variables. Never falls back to Mailpit.
"""
from __future__ import annotations

import html
import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from urllib.parse import urlparse

from fastapi import HTTPException

logger = logging.getLogger("codelab.email")

LOCAL_SMTP_HOSTS = {"mailpit", "localhost", "127.0.0.1"}
LOCAL_FRONTEND_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


class EmailConfigurationError(RuntimeError):
    """Raised when EMAIL_MODE / SMTP_* environment variables are invalid."""


@dataclass(frozen=True)
class EmailSettings:
    mode: str  # "local" | "smtp" | "disabled"
    host: str = ""
    port: int = 0
    user: str = ""
    password: str = ""
    from_addr: str = "no-reply@codelab.local"
    use_tls: bool = False
    use_ssl: bool = False


def _parse_port(raw: str, default: int) -> int:
    value = (raw or "").strip()
    if not value:
        return default
    try:
        port = int(value)
    except ValueError as exc:
        raise EmailConfigurationError(f"Invalid SMTP_PORT value: {raw!r}") from exc
    if not (1 <= port <= 65535):
        raise EmailConfigurationError(f"SMTP_PORT out of range: {port}")
    return port


def resolve_email_settings() -> EmailSettings:
    """Resolve and validate mutually exclusive email delivery settings."""
    raw_mode = os.environ.get("EMAIL_MODE", "").strip().lower()
    host = os.environ.get("SMTP_HOST", "").strip()
    raw_port = os.environ.get("SMTP_PORT", "").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "")
    from_addr = os.environ.get("SMTP_FROM", "no-reply@codelab.local").strip()
    raw_tls = os.environ.get("SMTP_TLS", "").strip().lower()
    raw_ssl = os.environ.get("SMTP_SSL", "").strip().lower()

    if raw_mode and raw_mode not in ("local", "smtp"):
        raise EmailConfigurationError(
            f"Unsupported EMAIL_MODE={raw_mode!r}; expected 'local' or 'smtp'"
        )

    if not raw_mode:
        if not host:
            if os.environ.get("APP_ENV", "development").strip().lower() == "production":
                raise EmailConfigurationError(
                    "EMAIL_MODE=smtp and SMTP_HOST must be configured in production"
                )
            return EmailSettings(mode="disabled")
        if host.lower() == "mailpit" and not user and not password:
            raw_mode = "local"
        else:
            raw_mode = "smtp"

    if raw_mode == "local":
        if host and host.lower() not in LOCAL_SMTP_HOSTS:
            raise EmailConfigurationError(
                "EMAIL_MODE=local (Mailpit) is mutually exclusive with external "
                f"SMTP_HOST={host!r}; set EMAIL_MODE=smtp for real email delivery"
            )
        if user or password:
            raise EmailConfigurationError(
                "EMAIL_MODE=local (Mailpit) cannot be combined with SMTP_USER/"
                "SMTP_PASSWORD; set EMAIL_MODE=smtp for real email delivery"
            )
        local_host = host or "mailpit"
        local_port = _parse_port(raw_port, 1025)
        return EmailSettings(
            mode="local",
            host=local_host,
            port=local_port,
            from_addr=from_addr or "no-reply@codelab.local",
            use_tls=False,
            use_ssl=False,
        )

    # raw_mode == "smtp" (real SMTP provider)
    if not host or host.lower() == "mailpit":
        raise EmailConfigurationError(
            "EMAIL_MODE=smtp requires a real SMTP_HOST and must not target Mailpit"
        )
    if not from_addr:
        raise EmailConfigurationError("EMAIL_MODE=smtp requires SMTP_FROM")
    if bool(user) != bool(password):
        raise EmailConfigurationError(
            "EMAIL_MODE=smtp requires both SMTP_USER and SMTP_PASSWORD when authenticating"
        )
    use_ssl = raw_ssl == "true" or (not raw_ssl and raw_port == "465")
    default_port = 465 if use_ssl else 587
    port = _parse_port(raw_port, default_port)
    use_tls = (not use_ssl) and (raw_tls != "false")
    return EmailSettings(
        mode="smtp",
        host=host,
        port=port,
        user=user,
        password=password,
        from_addr=from_addr,
        use_tls=use_tls,
        use_ssl=use_ssl,
    )


def is_production() -> bool:
    return os.environ.get("APP_ENV", "development").strip().lower() == "production"


def frontend_base_url() -> str:
    raw = os.environ.get("FRONTEND_URL", "").strip()
    if not raw:
        if is_production():
            raise EmailConfigurationError(
                "FRONTEND_URL must be set to an HTTPS domain in production"
            )
        return "http://localhost:3000"
    base = raw.rstrip("/")
    parsed = urlparse(base)
    if is_production():
        if parsed.scheme != "https" or not parsed.netloc:
            raise EmailConfigurationError(
                f"FRONTEND_URL must use https:// in production (got {raw!r})"
            )
        host = (parsed.hostname or "").lower()
        if not host or host in LOCAL_FRONTEND_HOSTS:
            raise EmailConfigurationError(
                f"FRONTEND_URL must not point to localhost in production (got {raw!r})"
            )
    return base


def validate_startup_config() -> EmailSettings | None:
    """Fail fast at application startup when APP_ENV=production is misconfigured."""
    if not is_production():
        return None
    raw_mode = os.environ.get("EMAIL_MODE", "").strip().lower()
    if raw_mode != "smtp":
        raise EmailConfigurationError(
            f"APP_ENV=production requires EMAIL_MODE=smtp (got {raw_mode!r}); "
            "Mailpit/local mode is not allowed in production"
        )
    if os.environ.get("EXPOSE_DEV_TOKENS", "false").strip().lower() == "true":
        raise EmailConfigurationError(
            "EXPOSE_DEV_TOKENS must be false when APP_ENV=production"
        )
    settings = resolve_email_settings()
    frontend_base_url()
    return settings


def build_invitation_email(
    invite_url: str,
    token: str,
    tenant_name: str,
    role: str,
    expiry_days: int = 7,
) -> tuple[str, str]:
    text_body = (
        "Hello,\n\n"
        f"You have been invited to join {tenant_name} on iWilignite CodeLab as {role}.\n\n"
        "Click the link below to open your invitation (sign in or create an account with this email address):\n"
        f"{invite_url}\n\n"
        "Or paste this invitation token on your dashboard:\n"
        f"Invitation token: {token}\n\n"
        "Important:\n"
        f"- This invitation link is single-use and expires in {expiry_days} days.\n"
        "- You must sign in with the invited email address to accept it.\n"
    )
    escaped_url = html.escape(invite_url, quote=True)
    escaped_token = html.escape(token)
    escaped_tenant = html.escape(tenant_name)
    escaped_role = html.escape(role)
    html_body = (
        '<!DOCTYPE html><html><body style="font-family:Arial,sans-serif;color:#1f2937;line-height:1.5;">'
        f'<h2 style="margin-bottom:12px;">You are invited to {escaped_tenant} on iWilignite CodeLab</h2>'
        f"<p>You have been invited to join <strong>{escaped_tenant}</strong> with the role "
        f"<code>{escaped_role}</code>.</p>"
        "<p>Click the button below to review and accept your invitation (sign in or register with this email address):</p>"
        f'<p style="margin:20px 0;"><a href="{escaped_url}" '
        'style="display:inline-block;background:#2563eb;color:#ffffff;padding:10px 18px;'
        'text-decoration:none;border-radius:6px;font-weight:600;">Accept invitation</a></p>'
        f'<p>If the button does not work, open this link in your browser:<br>'
        f'<a href="{escaped_url}">{escaped_url}</a></p>'
        f"<p>Single-use token (if entering manually): <code>{escaped_token}</code></p>"
        f'<p style="font-size:13px;color:#4b5563;">'
        f"This invitation is single-use and expires in <strong>{expiry_days} days</strong>.</p>"
        "</body></html>"
    )
    return text_body, html_body


def build_verification_email(
    verify_url: str, token: str, expiry_hours: int
) -> tuple[str, str]:
    text_body = (
        "Hello,\n\n"
        "Thank you for registering with iWilignite CodeLab.\n\n"
        "Click the link below to verify your email address:\n"
        f"{verify_url}\n\n"
        "Or enter this single-use verification token on the Verify Email page:\n"
        f"{token}\n\n"
        "Important:\n"
        f"- This verification link is single-use and expires in {expiry_hours} hours.\n"
        "- If you did not create an account, you can safely ignore this email.\n"
    )
    escaped_url = html.escape(verify_url, quote=True)
    escaped_token = html.escape(token)
    html_body = (
        '<!DOCTYPE html><html><body style="font-family:Arial,sans-serif;color:#1f2937;line-height:1.5;">'
        '<h2 style="margin-bottom:12px;">Verify your iWilignite CodeLab account</h2>'
        "<p>Click the button below to confirm your email address and activate your account:</p>"
        f'<p style="margin:20px 0;"><a href="{escaped_url}" '
        'style="display:inline-block;background:#2563eb;color:#ffffff;padding:10px 18px;'
        'text-decoration:none;border-radius:6px;font-weight:600;">Verify email</a></p>'
        f'<p>If the button does not work, open this link in your browser:<br>'
        f'<a href="{escaped_url}">{escaped_url}</a></p>'
        f"<p>Single-use token (if entering manually): <code>{escaped_token}</code></p>"
        f'<p style="font-size:13px;color:#4b5563;">'
        f"This link is single-use and expires in <strong>{expiry_hours} hours</strong>. "
        "If you did not create an account, you can safely ignore this email.</p>"
        "</body></html>"
    )
    return text_body, html_body


def build_password_reset_email(
    reset_url: str, token: str, expiry_hours: int = 2
) -> tuple[str, str]:
    text_body = (
        "Hello,\n\n"
        "We received a request to reset your iWilignite CodeLab password.\n\n"
        "Open the link below to choose a new password:\n"
        f"{reset_url}\n\n"
        "Or copy and paste this single-use reset token on the Reset Password page:\n"
        f"{token}\n\n"
        "Important:\n"
        f"- This reset link is single-use and expires in {expiry_hours} hours.\n"
        "- Completing the reset will revoke all active sessions.\n"
        "- If you did not request a password reset, you can safely ignore this email.\n"
    )
    escaped_url = html.escape(reset_url, quote=True)
    escaped_token = html.escape(token)
    html_body = (
        '<!DOCTYPE html><html><body style="font-family:Arial,sans-serif;color:#1f2937;line-height:1.5;">'
        '<h2 style="margin-bottom:12px;">Reset your iWilignite CodeLab password</h2>'
        "<p>We received a request to reset your password. Use the button below to choose a new password:</p>"
        f'<p style="margin:20px 0;"><a href="{escaped_url}" '
        'style="display:inline-block;background:#2563eb;color:#ffffff;padding:10px 18px;'
        'text-decoration:none;border-radius:6px;font-weight:600;">Reset password</a></p>'
        f'<p>If the button does not work, open this link in your browser:<br>'
        f'<a href="{escaped_url}">{escaped_url}</a></p>'
        f"<p>Single-use token (if entering manually): <code>{escaped_token}</code></p>"
        f'<p style="font-size:13px;color:#4b5563;">'
        f"This link is single-use and expires in <strong>{expiry_hours} hours</strong>. "
        "Resetting your password signs out all active sessions. "
        "If you did not request a password reset, you can safely ignore this email.</p>"
        "</body></html>"
    )
    return text_body, html_body


def send_email(
    to: str, subject: str, body: str, html_body: str | None = None
) -> None:
    """Deliver an email via the active mode without logging secrets or tokens."""
    try:
        settings = resolve_email_settings()
    except EmailConfigurationError as exc:
        logger.error("Email configuration error: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Email delivery is not properly configured.",
        ) from exc

    if settings.mode == "disabled":
        logger.info(
            "Email delivery disabled (EMAIL_MODE and SMTP_HOST unset); "
            "skipping %r to %s",
            subject,
            to,
        )
        return

    text_content = body
    html_content = html_body
    if settings.mode == "local":
        text_content = (
            f"{body.rstrip()}\n\n"
            "[Local Development Email — captured by Mailpit]\n"
        )
        if html_content:
            html_content = html_content.replace(
                "</body>",
                '<p style="margin-top:16px;font-size:12px;color:#6b7280;">'
                "Local development email delivery (Mailpit).</p></body>",
            )

    msg = EmailMessage()
    msg["From"] = settings.from_addr
    msg["To"] = to
    msg["Subject"] = subject
    if settings.mode == "local":
        msg["X-CodeLab-Email-Mode"] = "local-mailpit"
    msg.set_content(text_content)
    if html_content:
        msg.add_alternative(html_content, subtype="html")

    try:
        if settings.use_ssl:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(
                settings.host, settings.port, timeout=15, context=context
            ) as smtp:
                if settings.user:
                    smtp.login(settings.user, settings.password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(settings.host, settings.port, timeout=15) as smtp:
                if settings.use_tls:
                    smtp.starttls(context=ssl.create_default_context())
                if settings.user:
                    smtp.login(settings.user, settings.password)
                smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        logger.error(
            "Email delivery failed mode=%s host=%s:%s subject=%r to=%s error=%s",
            settings.mode,
            settings.host,
            settings.port,
            subject,
            to,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=502,
            detail="Unable to send email right now. Please try again later.",
        ) from exc

    logger.info(
        "Email delivered mode=%s host=%s:%s subject=%r to=%s",
        settings.mode,
        settings.host,
        settings.port,
        subject,
        to,
    )
