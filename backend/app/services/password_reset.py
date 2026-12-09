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


async def send_email(recipient, name, link):
    settings, sender = email_settings()
    payload = dict(sender=dict(email=sender, name=settings.brevo_sender_name),
        to=[dict(email=recipient, name=name)], subject='Reset your HRMS password',
        htmlContent=f'<p>Hello {escape(name)},</p><p>A password reset was requested for your HRMS account.</p>'
            f'<p><a href="{escape(link, quote=True)}">Choose a new password</a></p>'
            '<p>This link expires in 30 minutes and can only be used once.</p>'
            '<p>If you did not request this, you can ignore this email. Your password has not changed.</p>',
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
