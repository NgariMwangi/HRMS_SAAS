"""Password recovery tokens are random, single-use and bound to the current password."""
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from html import escape
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select, text
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_session_maker
from app.models import PlatformAdmin, Tenant, User
from app.services.domain_scope import require_domain_account

logger = logging.getLogger(__name__)
MESSAGE = 'If an active account matches that email, a password reset link will be sent. Check your inbox and spam folder.'


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def digest(token, password_hash):
    return hashlib.sha256((token + ':' + password_hash).encode()).hexdigest()


def email_settings():
    settings = get_settings()
    if not settings.brevo_api_key.get_secret_value() or not settings.brevo_sender_email:
        raise HTTPException(503, 'Password reset email is not configured. Contact your HR administrator.')
    try:
        sender = str(TypeAdapter(EmailStr).validate_python(settings.brevo_sender_email))
    except ValueError:
        raise HTTPException(503, 'Password reset email is not configured. Contact your HR administrator.')
    return settings, sender


async def allowed(request, session, user, kind='tenant'):
    if user is None or user.status != 'ACTIVE':
        return False
    if kind == 'platform':
        return getattr(request.state, 'company_domain', None) is None
    tenant = await session.get(Tenant, user.tenant_id)
    if tenant is None or tenant.status != 'ACTIVE':
        return False
    try:
        await require_domain_account(request, session, user)
    except HTTPException:
        return False
    return True


def reset_email_html(name, link):
    """Inline styles and presentation tables for desktop and mobile email clients."""
    safe_link = escape(link, quote=True)
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Reset your HRMS password</title></head>
<body style="margin:0;padding:0;background-color:#f1f5f9;font-family:Arial,Helvetica,sans-serif;color:#1e293b;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">Securely reset your password. Your link is valid for 30 minutes.</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f1f5f9;"><tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;">
<tr><td style="padding:0 0 20px;font-size:22px;font-weight:bold;color:#1d4ed8;">HRMS</td></tr>
<tr><td style="background-color:#ffffff;border:1px solid #e2e8f0;border-top:4px solid #2563eb;border-radius:12px;padding:32px 24px;">
<p style="margin:0 0 12px;font-size:12px;font-weight:bold;letter-spacing:1px;color:#64748b;">ACCOUNT SECURITY</p>
<h1 style="margin:0 0 24px;font-size:26px;line-height:34px;color:#0f172a;">Reset your password</h1>
<p style="margin:0 0 16px;font-size:16px;line-height:26px;">Hello {escape(name)},</p>
<p style="margin:0 0 24px;font-size:16px;line-height:26px;">We received a request to reset your HRMS password. Use the button below to choose a new one.</p>
<table role="presentation" cellspacing="0" cellpadding="0"><tr><td align="center" bgcolor="#2563eb" style="border-radius:8px;mso-padding-alt:16px 24px;">
<a href="{safe_link}" style="display:inline-block;padding:16px 24px;border:1px solid #2563eb;border-radius:8px;color:#ffffff;background-color:#2563eb;text-decoration:none;font-size:16px;font-weight:bold;line-height:20px;">Reset password</a>
</td></tr></table>
<p style="margin:20px 0 24px;font-size:14px;line-height:22px;color:#475569;">This link expires in <strong>30 minutes</strong> and can only be used once.</p>
<div style="border-top:1px solid #e2e8f0;padding-top:20px;">
<p style="margin:0 0 12px;font-size:14px;line-height:23px;color:#475569;"><strong>Didn't request this?</strong><br>You can safely ignore this email. Your password has not changed.</p>
<p style="margin:0 0 8px;font-size:12px;line-height:20px;color:#64748b;">If the button doesn't work, copy and paste this address into your browser:</p>
<p style="margin:0;font-size:12px;line-height:20px;word-break:break-all;overflow-wrap:anywhere;"><a href="{safe_link}" style="color:#1d4ed8;text-decoration:underline;word-break:break-all;">{escape(link)}</a></p>
</div></td></tr>
<tr><td align="center" style="padding:20px 12px;font-size:12px;line-height:20px;color:#64748b;">HRMS &middot; Account security<br>Keep this reset link private.</td></tr>
</table></td></tr></table></body></html>'''


async def send_email(recipient, name, link):
    settings, sender = email_settings()
    payload = dict(sender=dict(email=sender, name=settings.brevo_sender_name),
        to=[dict(email=recipient, name=name)], subject='Reset your HRMS password',
        htmlContent=reset_email_html(name, link),
        textContent=f'Hello {name},\nReset your HRMS password: {link}\nThis link expires in 30 minutes and can be used once. If you did not request this, ignore this email.',
        tags=['password-reset'])
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post('https://api.brevo.com/v3/smtp/email',
            headers={'api-key': settings.brevo_api_key.get_secret_value()}, json=payload)
    if response.status_code != 201:
        raise RuntimeError('Password reset email was not accepted')


async def deliver(request, email, origin, kind='tenant'):
    """Run after the generic HTTP response so account lookup and email timing stay private."""
    try:
        async with get_session_maker()() as session:
            await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))
            model = PlatformAdmin if kind == 'platform' else User
            user = await session.scalar(select(model).where(model.email == email.lower()).with_for_update())
            if not await allowed(request, session, user, kind):
                return
            current = now()
            if user.password_reset_requested_at and current - user.password_reset_requested_at < timedelta(minutes=1):
                return
            token = f'{user.id}.{secrets.token_urlsafe(32)}'
            token_digest = digest(token, user.password_hash)
            user.password_reset_digest = token_digest
            user.password_reset_expires_at = current + timedelta(minutes=30)
            user.password_reset_requested_at = current
            recipient, name = user.email, user.full_name
            await session.commit()
        reset_path = '/admin/reset-password' if kind == 'platform' else '/reset-password'
        await send_email(recipient, name, f'{origin}{reset_path}#token={token}')
    except Exception:
        # Never log a reset token, URL, provider body or API key.
        logger.warning('Password reset email delivery could not be confirmed')


async def reset(request, session, token, password, kind='tenant'):
    failure = HTTPException(400, 'This reset link is invalid or has expired. Request a new link.')
    try:
        identity = UUID(token.split('.', 1)[0])
    except (ValueError, AttributeError):
        raise failure
    await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))
    model = PlatformAdmin if kind == 'platform' else User
    user = await session.scalar(select(model).where(model.id == identity).with_for_update())
    if not await allowed(request, session, user, kind):
        raise failure
    if not user.password_reset_digest or not user.password_reset_expires_at or user.password_reset_expires_at <= now():
        raise failure
    if not hmac.compare_digest(user.password_reset_digest, digest(token, user.password_hash)):
        raise failure
    user.password_hash = hash_password(password)
    user.auth_version += 1
    user.password_reset_digest = None
    user.password_reset_expires_at = None
    await session.flush()
