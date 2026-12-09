from datetime import timedelta
from urllib.parse import urlsplit, parse_qs
import uuid

import pytest
from sqlalchemy import select, text
from app.api.routes import public_recruitment as public
from app.services import password_reset
from app.db.session import get_session_maker
from app.models.recruitment import Application
from tests.test_access import workspace
from tests.test_recruitment import vacancy, open_job, post


@pytest.fixture
def emails(monkeypatch):
    sent = []
    async def mail(*args): sent.append(args)
    monkeypatch.setattr(public, 'mail', mail)
    monkeypatch.setattr(public, 'email_settings', lambda: (None, None))
    monkeypatch.setattr(password_reset, 'email_settings', lambda: (None, None))
    return sent


async def published(client, owner, company, edits=False):
    job = await vacancy(client, owner, company)
    await open_job(client, owner, job)
    result = await client.patch(f"/recruitment/jobs/{job['id']}/public-settings", headers=owner, json=dict(public_enabled=True, applicant_edit_enabled=edits))
    assert result.status_code == 200, result.text
    return job


def submission(email):
    return dict(first_name='Jane', last_name='Applicant', email=email, phone='0700000000', cover_letter='My application')


def cv(): return {'cv': ('cv.pdf', b'%PDF-1.4 test CV', 'application/pdf'), 'cover_letter_file': ('cover.pdf', b'%PDF-1.4 test cover', 'application/pdf')}


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_public_application_confirmation_tracking_edits_and_hr_cv(client, emails):
    w, owner = await workspace(client, 'public-owner@example.com')
    job = await published(client, owner, w['company']['id'], edits=True)
    public_job = await client.get(f"/recruitment/public/jobs/{job['id']}")
    assert public_job.status_code == 200 and public_job.json()['accepting']
    assert 'manager_id' not in public_job.json()
    submitted = await client.post(f"/recruitment/public/jobs/{job['id']}/apply", data=submission('jane-public@example.com'), files=cv())
    assert submitted.status_code == 200, submitted.text
    identity = submitted.json()['application_id']
    assert len(emails) == 1 and emails[0][0] == 'jane-public@example.com' and emails[0][3] == identity and emails[0][5] is True
    token = parse_qs(urlsplit(emails[0][4]).fragment)['token'][0]
    assert token not in submitted.text
    path = f'/recruitment/public/applications/{identity}'
    assert (await client.post(path+'/view', json={'token': 'invalid-secret-value-here'})).status_code == 403
    view = await client.post(path+'/view', json={'token': token})
    assert view.status_code == 200 and view.json()['stage'] == 'APPLIED' and view.json()['editable']
    assert 'no-store' in view.headers['cache-control']
    assert 'notes' not in view.text and 'tracking_digest' not in view.text and 'interviewer_ids' not in view.text
    changed = await client.post(path+'/edit', data=dict(token=token, first_name='Janet', last_name='Applicant', phone='0711111111', cover_letter='Updated cover'), files={'cv': ('updated.pdf', b'%PDF-1.4 updated CV', 'application/pdf')})
    assert changed.status_code == 200, changed.text
    loaded = (await client.post(path+'/view', json={'token': token})).json()
    assert loaded['details']['first_name'] == 'Janet' and loaded['cv_name'] == 'updated.pdf'
    hr = await client.get(f"/recruitment/workspace?company_id={w['company']['id']}", headers=owner)
    application = next(a for a in hr.json()['applications'] if a['id'] == identity)
    assert application['applicant_data']['first_name'] == 'Janet'
    assert 'tracking_digest' not in application and token not in hr.text and 'applicant_cv_data' not in application
    download = await client.get(f'/recruitment/applications/{identity}/submission-cv', headers=owner)
    assert download.status_code == 200 and download.content == b'%PDF-1.4 updated CV'
    assert (await client.get(f'/recruitment/applications/{identity}/submission-cv')).status_code == 401
    cover = await client.get(f'/recruitment/applications/{identity}/submission-cover-letter', headers=owner)
    assert cover.status_code == 200 and cover.content == b'%PDF-1.4 test cover'
    assert (await client.get(f'/recruitment/applications/{identity}/submission-cover-letter')).status_code == 401
    assert 'cover_letter_data' not in application and loaded['cover_letter_name'] == 'cover.pdf'

    await post(client, owner, f'/recruitment/applications/{identity}/stage', {'stage': 'SHORTLISTED'}, 200)
    assert not (await client.post(path+'/view', json={'token': token})).json()['editable']
    assert (await client.post(path+'/edit', data=dict(token=token, first_name='Changed', last_name='Applicant'))).status_code == 403


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_public_guards_duplicates_recovery_and_revocation(client, emails):
    w, owner = await workspace(client, 'guards-owner@example.com')
    job = await vacancy(client, owner, w['company']['id'])
    assert (await client.get(f"/recruitment/public/jobs/{job['id']}")).status_code == 404
    await open_job(client, owner, job)
    await client.patch(f"/recruitment/jobs/{job['id']}/public-settings", headers=owner, json=dict(public_enabled=True, applicant_edit_enabled=False))
    path = f"/recruitment/public/jobs/{job['id']}/apply"
    assert (await client.post(path, data=submission('guards-applicant@example.com'), files={**cv(), 'cv': ('bad.pdf', b'not pdf')})).status_code == 400
    result = await client.post(path, data=submission('guards-applicant@example.com'), files=cv())
    identity = result.json()['application_id']
    old_token = parse_qs(urlsplit(emails[-1][4]).fragment)['token'][0]
    duplicate = await client.post(path, data={**submission('guards-applicant@example.com'), 'first_name': 'Attacker'}, files=cv())
    assert duplicate.status_code == 200 and 'application_id' not in duplicate.json()
    assert len(emails) == 1
    tracking = f'/recruitment/public/applications/{identity}'
    assert not (await client.post(tracking+'/view', json={'token': old_token})).json()['editable']
    assert (await client.post(tracking+'/edit', data=dict(token=old_token, first_name='Changed', last_name='Person'))).status_code == 403
    # Recovery is generic; email ownership, not a guessable ID, grants access.
    unknown = await client.post('/recruitment/public/tracking-link', json=dict(application_id=str(uuid.uuid4()), email='nobody@example.com'))
    wrong = await client.post('/recruitment/public/tracking-link', json=dict(application_id=identity, email='wrong@example.com'))
    assert unknown.json() == wrong.json() and len(emails) == 1
    async with get_session_maker()() as session:
        await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))
        application = await session.get(Application, uuid.UUID(identity))
        assert application.tracking_digest != old_token
        application.tracking_sent_at -= timedelta(minutes=2)
        await session.commit()
    recovered = await client.post('/recruitment/public/tracking-link', json=dict(application_id=identity, email='guards-applicant@example.com'))
    assert recovered.json() == unknown.json() and len(emails) == 2
    fresh_token = parse_qs(urlsplit(emails[-1][4]).fragment)['token'][0]
    assert (await client.post(tracking+'/view', json={'token': old_token})).status_code == 403
    assert (await client.post(tracking+'/view', json={'token': fresh_token})).json()['details']['first_name'] == 'Jane'
    await post(client, owner, f"/recruitment/jobs/{job['id']}/status", {'status': 'CLOSED'}, 200)
    assert (await client.post(path, data=submission('closed-applicant@example.com'), files=cv())).status_code == 400
    assert (await client.post(tracking+'/view', json={'token': fresh_token})).status_code == 200
    async with get_session_maker()() as session:
        await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))
        application = await session.get(Application, uuid.UUID(identity))
        application.tracking_expires_at = public.now() - timedelta(seconds=1)
        await session.commit()
    assert (await client.post(tracking+'/view', json={'token': fresh_token})).status_code == 403


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_public_company_domain_and_module_scope(client, emails, monkeypatch):
    from app.middleware import company_domain
    from app.models import Tenant
    w, owner = await workspace(client, 'scope-public-owner@example.com')
    job = await published(client, owner, w['company']['id'])
    async def foreign_domain(host):
        return {'tenant_id': uuid.UUID(w['tenant']['id']), 'company_id': uuid.uuid4(), 'scope': 'company'}
    monkeypatch.setattr(company_domain, 'resolve_company', foreign_domain)
    url = f"/recruitment/public/jobs/{job['id']}"
    assert (await client.get(url, headers={'host': 'other-company.example.com'})).status_code == 404
    async def workspace_domain(host):
        return {'tenant_id': uuid.UUID(w['tenant']['id']), 'company_id': uuid.uuid4(), 'scope': 'workspace'}
    monkeypatch.setattr(company_domain, 'resolve_company', workspace_domain)
    assert (await client.get(url, headers={'host': 'workspace.example.com'})).status_code == 200
    async with get_session_maker()() as session:
        await session.execute(text("SELECT set_config('app.is_platform_admin', 'true', true)"))
        tenant = await session.get(Tenant, uuid.UUID(w['tenant']['id']))
        tenant.enabled_modules = []
        await session.commit()
    assert (await client.get(url)).status_code == 404


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_resume_choice_requires_valid_cover_upload_and_preserves_document_choice(client, emails):
    w, owner = await workspace(client, 'resume-owner@example.com')
    job = await published(client, owner, w['company']['id'], edits=True)
    settings = dict(public_enabled=True, applicant_edit_enabled=True, application_document_type='RESUME')
    configured = await client.patch(f"/recruitment/jobs/{job['id']}/public-settings", headers=owner, json=settings)
    assert configured.status_code == 200
    assert (await client.get(f"/recruitment/public/jobs/{job['id']}")).json()['application_document_type'] == 'RESUME'
    path = f"/recruitment/public/jobs/{job['id']}/apply"
    data = submission('resume-person@example.com')
    missing = await client.post(path, data=data, files={'cv': cv()['cv']})
    assert missing.status_code == 422
    invalid = await client.post(path, data=data, files={**cv(), 'cover_letter_file': ('cover.txt', b'text', 'text/plain')})
    assert invalid.status_code == 400
    from io import BytesIO
    from zipfile import ZipFile
    document = BytesIO()
    with ZipFile(document, 'w') as archive:
        archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Application cover letter</w:t></w:r></w:p></w:body></w:document>')
    original = document.getvalue()
    sent = await client.post(path, data=data, files={**cv(), 'cover_letter_file': ('cover.docx', original, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
    assert sent.status_code == 200, sent.text
    identity = sent.json()['application_id']
    token = parse_qs(urlsplit(emails[-1][4]).fragment)['token'][0]
    settings['application_document_type'] = 'CV'
    await client.patch(f"/recruitment/jobs/{job['id']}/public-settings", headers=owner, json=settings)
    view = await client.post(f'/recruitment/public/applications/{identity}/view', json={'token': token})
    assert view.json()['application_document_type'] == 'RESUME' and view.json()['cover_letter_name'] == 'cover.docx'
    document_path = f'/recruitment/applications/{identity}/submission-cover-letter'
    preview = await client.get(document_path+'?preview=true', headers=owner)
    assert preview.status_code == 200 and preview.content.startswith(b'%PDF-')
    assert preview.headers['content-type'] == 'application/pdf' and preview.headers['content-disposition'] == 'inline'
    download = await client.get(document_path, headers=owner)
    assert download.content == original and download.headers['content-disposition'] == 'attachment'
    assert (await client.get(document_path+'?preview=true')).status_code == 401

