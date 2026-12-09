"""Public recruitment. IDs identify records; only emailed secrets authorise access."""
import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import Response as FileResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationError
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import undefer

from app.db.session import get_session
from app.models import Company, Tenant
from app.models.recruitment import Application, Candidate, RecruitmentEvent, RecruitmentPublicLimit, Vacancy
from app.services.password_reset import email_settings
from app.services.tenant_modules import resolved

router = APIRouter(prefix='/recruitment', tags=['public-recruitment'])
log = logging.getLogger(__name__)
Session = Depends(get_session)
MESSAGE = 'If the details match an application, a private tracking link will be sent. Check your inbox and spam folder.'


class Details(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: str = Field(default='', max_length=50)
    cover_letter: str = Field(default='', max_length=10000)


class TrackingInput(BaseModel):
    application_id: uuid.UUID
    email: EmailStr


class PrivateInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)


def now():
    return datetime.now(timezone.utc)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def validated_details(**values):
    try:
        return Details(**values).model_dump(mode='json')
    except ValidationError:
        raise HTTPException(422, 'Enter a first name, last name and valid contact details.')


def origin(request):
    if request.url.hostname in {'localhost', '127.0.0.1', 'test', 'testserver'}:
        return str(request.base_url).rstrip('/')
    return 'https://' + request.url.hostname


async def scoped_job(session, request, job_id, *, lock=False):
    await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))
    query = select(Vacancy).where(Vacancy.id == job_id)
    if lock:
        query = query.with_for_update()
    job = await session.scalar(query)
    if not job:
        raise HTTPException(404, 'Vacancy not found')
    context = getattr(request.state, 'company_domain', None)
    if context and (context['tenant_id'] != job.tenant_id or (context.get('scope') != 'workspace' and context['company_id'] != job.company_id)):
        raise HTTPException(404, 'Vacancy not found')
    company = await session.scalar(select(Company).where(Company.id == job.company_id).with_for_update()) if lock else await session.get(Company, job.company_id)
    tenant = await session.get(Tenant, job.tenant_id)
    if not company or company.status != 'ACTIVE' or not tenant or tenant.status != 'ACTIVE' or 'recruitment' not in resolved(tenant):
        raise HTTPException(404, 'Vacancy not found')
    return job, company


def accepting(job):
    return job.public_enabled and job.status == 'OPEN' and (job.closing_date is None or job.closing_date >= now().astimezone(ZoneInfo('Africa/Nairobi')).date())


async def throttle(session, request, identity):
    """Database-backed counters work across API workers. No raw IPs/emails stored."""
    current = now()
    await session.execute(delete(RecruitmentPublicLimit).where(RecruitmentPublicLimit.expires_at < current))
    for value, maximum in [(f'ip:{request.client.host if request.client else "unknown"}', 120), (f'identity:{identity}', 10)]:
        key = digest(f'{current:%Y%m%d%H}:{value}')
        stmt = insert(RecruitmentPublicLimit).values(key=key, count=1, expires_at=current + timedelta(hours=2))
        stmt = stmt.on_conflict_do_update(index_elements=['key'], set_={'count': RecruitmentPublicLimit.count + 1}).returning(RecruitmentPublicLimit.count)
        count = await session.scalar(stmt)
        if count > maximum:
            await session.commit()
            raise HTTPException(429, 'Too many requests. Please try again later.')
    await session.commit()
    await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))


async def read_cv(file):
    if file is None or not file.filename:
        return None
    content = await file.read(10 * 1024 * 1024 + 1)
    name = file.filename.replace('\\', '/').split('/')[-1][:255]
    ext = name.rsplit('.', 1)[-1].lower()
    types = {'pdf': 'application/pdf', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
    if not content or len(content) > 10 * 1024 * 1024 or ext not in types or (ext == 'pdf' and not content.startswith(b'%PDF-')) or (ext == 'docx' and not content.startswith(b'PK')):
        raise HTTPException(400, 'Upload a PDF or Word (.docx) document up to 10 MB.')
    return name, types[ext], content


async def mail(recipient, name, job_title, application_id, link, confirmation):
    try:
        settings, sender = email_settings()
        heading = 'Application received' if confirmation else 'Your application tracking link'
        html = f'''<html><body style="margin:0;background:#f1f5f9;font-family:Arial,sans-serif;color:#1e293b;"><table role="presentation" width="100%"><tr><td align="center" style="padding:32px 16px;"><table role="presentation" width="100%" style="max-width:560px;background:white;border-top:4px solid #2563eb;"><tr><td style="padding:32px 24px;"><p style="color:#2563eb;font-weight:bold;">HRMS · Recruitment</p><h1 style="font-size:26px;">{heading}</h1><p>Hello {escape(name)},</p><p>{'Thank you for applying for' if confirmation else 'Track your application for'} <strong>{escape(job_title)}</strong>.</p><p>Application ID:<br><strong>{application_id}</strong></p><p style="margin:28px 0;"><a href="{escape(link, quote=True)}" style="display:inline-block;background:#2563eb;color:white;padding:16px 24px;border-radius:8px;text-decoration:none;font-weight:bold;">View application</a></p><p>View your current progress and update your submission when editing is allowed.</p><p style="color:#64748b;font-size:13px;">Keep this link private. It expires in 7 days. You can request a fresh link using your application ID and email. Each new link replaces the previous one.</p><p style="font-size:12px;word-break:break-all;">If the button does not work, copy this address:<br>{escape(link)}</p><p style="font-size:12px;color:#64748b;">If you did not request this, ignore this email.</p></td></tr></table></td></tr></table></body></html>'''
        async with httpx.AsyncClient(timeout=20) as client:
            result = await client.post('https://api.brevo.com/v3/smtp/email', headers={'api-key': settings.brevo_api_key.get_secret_value()}, json=dict(sender=dict(email=sender, name=settings.brevo_sender_name), to=[dict(email=recipient, name=name)], subject=f'{heading} — {job_title}', htmlContent=html, textContent=f'{heading}\nHello {name},\nPosition: {job_title}\nApplication ID: {application_id}\nPrivate tracking link: {link}\nValid for 7 days. Keep this link private.', tags=['recruitment-application']))
            if result.status_code != 201:
                raise RuntimeError('Email not accepted')
    except Exception:
        log.warning('Recruitment email delivery could not be confirmed')


def prepare_mail(background, request, application, job, data, confirmation):
    token = secrets.token_urlsafe(32)
    application.tracking_digest = digest(token)
    application.tracking_expires_at = now() + timedelta(days=7)
    application.tracking_sent_at = now()
    link = f'{origin(request)}/careers/track#id={application.id}&token={token}'
    background.add_task(mail, data['email'], data['first_name'], job.title, str(application.id), link, confirmation)


@router.get('/public/jobs/{job_id}')
async def public_job(job_id: uuid.UUID, request: Request, response: Response, session=Session):
    response.headers['Cache-Control'] = 'no-store'
    job, company = await scoped_job(session, request, job_id)
    if not job.public_enabled:
        raise HTTPException(404, 'Vacancy not found')
    return dict(id=job.id, title=job.title, company=company.name, logo_data_url=company.logo_data_url, theme_color=company.theme_color, description=job.description, requirements=job.requirements, location=job.location, employment_type=job.employment_type, closing_date=job.closing_date, application_document_type=job.application_document_type, accepting=accepting(job))


@router.post('/public/jobs/{job_id}/apply')
async def public_apply(job_id: uuid.UUID, request: Request, background: BackgroundTasks, response: Response, first_name: str = Form(..., max_length=100), last_name: str = Form(..., max_length=100), email: EmailStr = Form(...), phone: str = Form('', max_length=50), cover_letter: str = Form('', max_length=10000), cv: UploadFile = File(...), cover_letter_file: UploadFile = File(...), session=Session):
    response.headers['Cache-Control'] = 'no-store'
    email_settings()
    data = validated_details(first_name=first_name, last_name=last_name, email=email.lower(), phone=phone, cover_letter=cover_letter)
    await scoped_job(session, request, job_id)
    await throttle(session, request, data['email'])
    cv_data = await read_cv(cv)
    cover_data = await read_cv(cover_letter_file)
    if not cover_data:
        raise HTTPException(400, 'Upload your cover letter.')
    if not cv_data:
        raise HTTPException(400, 'Upload your CV.')
    job, _ = await scoped_job(session, request, job_id, lock=True)
    if not accepting(job):
        raise HTTPException(400, 'This vacancy is not accepting applications.')
    candidate = await session.scalar(select(Candidate).where(Candidate.company_id == job.company_id, Candidate.email == data['email']))
    if not candidate:
        candidate = Candidate(tenant_id=job.tenant_id, company_id=job.company_id, first_name=data['first_name'], last_name=data['last_name'], email=data['email'], phone=data['phone'], source='Public careers page', cv_name=cv_data[0], cv_type=cv_data[1], cv_data=cv_data[2])
        session.add(candidate)
        await session.flush()
    application = await session.scalar(select(Application).where(Application.job_id == job.id, Application.candidate_id == candidate.id).with_for_update())
    if application:
        # Do not overwrite existing submissions or reveal their IDs to an unverified visitor.
        if application.applicant_data and (not application.tracking_sent_at or now() - application.tracking_sent_at >= timedelta(minutes=1)):
            prepare_mail(background, request, application, job, application.applicant_data, False)
        await session.commit()
        return dict(message='Check your email for your application ID and private tracking link. If you already applied, your existing submission has been kept.')
    application = Application(tenant_id=job.tenant_id, company_id=job.company_id, job_id=job.id, candidate_id=candidate.id, applicant_data=data, applicant_cv_name=cv_data[0], applicant_cv_type=cv_data[1], applicant_cv_data=cv_data[2], application_document_type=job.application_document_type, cover_letter_name=cover_data[0], cover_letter_type=cover_data[1], cover_letter_data=cover_data[2])
    session.add(application)
    await session.flush()
    prepare_mail(background, request, application, job, data, True)
    session.add(RecruitmentEvent(tenant_id=job.tenant_id, company_id=job.company_id, job_id=job.id, application_id=application.id, action='Public application received'))
    await session.commit()
    return dict(application_id=application.id, message='Application received. Check your email for your application ID and private tracking link.')


@router.post('/public/tracking-link')
async def tracking_link(payload: TrackingInput, request: Request, background: BackgroundTasks, response: Response, session=Session):
    response.headers['Cache-Control'] = 'no-store'
    email_settings()
    await throttle(session, request, str(payload.email).lower())
    application = await session.scalar(select(Application).where(Application.id == payload.application_id).with_for_update())
    if application and application.applicant_data and application.applicant_data['email'] == str(payload.email).lower():
        await scoped_job(session, request, application.job_id)
        if not application.tracking_sent_at or now() - application.tracking_sent_at >= timedelta(minutes=1):
            job, _ = await scoped_job(session, request, application.job_id)
            prepare_mail(background, request, application, job, application.applicant_data, False)
            await session.commit()
    return dict(message=MESSAGE)


async def private_application(session, request, application_id, token):
    await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))
    application = await session.get(Application, application_id)
    if not application:
        raise HTTPException(403, 'This tracking link is invalid or expired. Request a new link using your application ID and email.')
    job, company = await scoped_job(session, request, application.job_id, lock=True)
    application = await session.scalar(select(Application).where(Application.id == application_id).with_for_update().execution_options(populate_existing=True))
    if not application or not application.tracking_digest or not application.tracking_expires_at or application.tracking_expires_at <= now() or not hmac.compare_digest(application.tracking_digest, digest(token)):
        raise HTTPException(403, 'This tracking link is invalid or expired. Request a new link using your application ID and email.')
    return application, job, company


def editable(application, job):
    return accepting(job) and job.applicant_edit_enabled and application.stage == 'APPLIED'


@router.post('/public/applications/{application_id}/view')
async def public_view(application_id: uuid.UUID, payload: PrivateInput, request: Request, response: Response, session=Session):
    response.headers.update({'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})
    app, job, company = await private_application(session, request, application_id, payload.token)
    return dict(application_id=app.id, title=job.title, company=company.name, stage=app.stage, applied_at=app.created_at, details=app.applicant_data, cv_name=app.applicant_cv_name, cover_letter_name=app.cover_letter_name, application_document_type=app.application_document_type, editable=editable(app, job))


@router.post('/public/applications/{application_id}/edit')
async def public_edit(application_id: uuid.UUID, request: Request, response: Response, token: str = Form(..., min_length=20, max_length=200), first_name: str = Form(..., max_length=100), last_name: str = Form(..., max_length=100), phone: str = Form('', max_length=50), cover_letter: str = Form('', max_length=10000), cv: UploadFile | None = File(None), cover_letter_file: UploadFile | None = File(None), session=Session):
    response.headers['Cache-Control'] = 'no-store'
    app, job, _ = await private_application(session, request, application_id, token)
    if not editable(app, job):
        raise HTTPException(403, 'Editing is not allowed for this application.')
    data = validated_details(first_name=first_name, last_name=last_name, phone=phone, cover_letter=cover_letter or app.applicant_data.get('cover_letter', ''), email=app.applicant_data['email'])
    attachment = await read_cv(cv)
    cover_attachment = await read_cv(cover_letter_file)
    app.applicant_data = data
    if cover_attachment:
        app.cover_letter_name, app.cover_letter_type, app.cover_letter_data = cover_attachment
    if attachment:
        app.applicant_cv_name, app.applicant_cv_type, app.applicant_cv_data = attachment
    session.add(RecruitmentEvent(tenant_id=job.tenant_id, company_id=job.company_id, job_id=job.id, application_id=app.id, action='Applicant updated submission'))
    return dict(message='Application updated.')
