from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from app.core.security import hash_password
from app.db.session import get_session_maker
from app.models import PlatformAdmin, User
from app.services import password_reset as service
from tests.conftest import auth_header
from tests.test_access import workspace, staff_login


@pytest.fixture
def reset_mail(monkeypatch):
    settings = SimpleNamespace(brevo_api_key=SecretStr('test-only-key'), brevo_sender_email='sender@example.com', brevo_sender_name='HRMS')
    monkeypatch.setattr(service, 'get_settings', lambda: settings)
    calls = []
    async def send(recipient, name, link):
        calls.append(dict(recipient=recipient, name=name, link=link))
    monkeypatch.setattr(service, 'send_email', send)
    return settings, calls


def mail_token(calls, index=-1):
    return parse_qs(urlsplit(calls[index]['link']).fragment)['token'][0]


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_platform_administrator_recovery_is_separate_and_revokes_admin_sessions(client, reset_mail):
    _, calls = reset_mail
    w, owner = await workspace(client)
    async with get_session_maker()() as session:
        admin = PlatformAdmin(email='reset-admin@example.com', full_name='Reset admin', password_hash=hash_password('AdminOld123!'), status='ACTIVE')
        session.add(admin)
        await session.commit()
    original = await client.post('/platform/auth/login', json=dict(email='reset-admin@example.com', password='AdminOld123!'))
    assert original.status_code == 200, original.text
    # Organisation recovery must never select a platform administrator account.
    await client.post('/auth/password-reset/request', json=dict(email='reset-admin@example.com'))
    assert not calls
    response = await client.post('/auth/password-reset/request', json=dict(email='reset-admin@example.com', account_type='platform'))
    assert response.status_code == 200 and len(calls) == 1
    assert urlsplit(calls[0]['link']).path == '/admin/reset-password'
    token = mail_token(calls)
    body = dict(token=token, new_password='AdminNew123!', account_type='platform')
    assert (await client.post('/auth/password-reset/confirm', json={**body, 'account_type':'tenant'})).status_code == 400
    host = (await client.get('/domains', headers=owner, params=dict(company_id=w['company']['id']))).json()[0]['hostname']
    assert (await client.post('/auth/password-reset/confirm', headers={'Host':host}, json=body)).status_code == 400
    assert (await client.post('/auth/password-reset/confirm', json=body)).status_code == 200
    assert (await client.get('/platform/me', headers=auth_header(original.json()['access_token']))).status_code == 401
    assert (await client.post('/platform/auth/refresh', json=dict(refresh_token=original.json()['refresh_token']))).status_code == 401
    login = await client.post('/platform/auth/login', json=dict(email='reset-admin@example.com', password='AdminNew123!'))
    assert login.status_code == 200, login.text
    assert (await client.get('/platform/me', headers=auth_header(login.json()['access_token']))).status_code == 200
    assert (await client.post('/platform/auth/refresh', json=dict(refresh_token=login.json()['refresh_token']))).status_code == 200
    assert (await client.post('/auth/password-reset/confirm', json=body)).status_code == 400
    assert (await client.get('/auth/me', headers=owner)).status_code == 200


@pytest.mark.usefixtures('clean_tenant_tables')
@pytest.mark.parametrize('employee', [False, True])
async def test_owner_and_employee_recover_password_once_and_previous_sessions_are_revoked(client, reset_mail, employee):
    _, calls = reset_mail
    w, owner = await workspace(client)
    email, old_password, old_headers, previous = w['user']['email'], 'password12', owner, w
    if employee:
        _, account, old_headers = await staff_login(client, owner, w, 'RecoverEmployee')
        email, old_password = account['email'], 'Password123!'
        previous = (await client.post('/auth/login', json=dict(email=email, password=old_password))).json()
    response = await client.post('/auth/password-reset/request', json=dict(email=email.upper()))
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert len(calls) == 1 and calls[0]['recipient'] == email
    token = mail_token(calls)
    assert token not in response.text
    assert urlsplit(calls[0]['link']).path == '/reset-password'
    assert not urlsplit(calls[0]['link']).query
    async with get_session_maker()() as session:
        user = await session.get(User, UUID(token.split('.')[0]))
        assert user.password_reset_digest != token
        assert user.password_reset_expires_at > service.now() + timedelta(minutes=29)
    response = await client.post('/auth/password-reset/confirm', json=dict(token=token, new_password='NewPassword123!'))
    assert response.status_code == 200, response.text
    assert (await client.get('/auth/me', headers=old_headers)).status_code == 401
    assert (await client.post('/auth/refresh', json=dict(refresh_token=previous['refresh_token']))).status_code == 401
    assert (await client.post('/auth/login', json=dict(email=email, password=old_password))).status_code == 401
    login = await client.post('/auth/login', json=dict(email=email, password='NewPassword123!'))
    assert login.status_code == 200, login.text
    assert login.json()['user']['role'] == ('EMPLOYEE' if employee else 'OWNER')
    assert (await client.get('/auth/me', headers=auth_header(login.json()['access_token']))).status_code == 200
    assert (await client.post('/auth/refresh', json=dict(refresh_token=login.json()['refresh_token']))).status_code == 200
    assert (await client.post('/auth/password-reset/confirm', json=dict(token=token, new_password='Replayed123!'))).status_code == 400


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_request_hides_account_existence_throttles_mail_and_replaces_expired_links(client, reset_mail):
    _, calls = reset_mail
    w, _ = await workspace(client)
    unknown = await client.post('/auth/password-reset/request', json=dict(email='unknown@example.com'))
    known = await client.post('/auth/password-reset/request', json=dict(email=w['user']['email']))
    assert unknown.status_code == known.status_code == 200 and unknown.json() == known.json()
    assert len(calls) == 1
    assert (await client.post('/auth/password-reset/request', json=dict(email=w['user']['email']))).json() == known.json()
    assert len(calls) == 1
    first = mail_token(calls)
    async with get_session_maker()() as session:
        user = await session.get(User, UUID(w['user']['id']))
        user.password_reset_expires_at = service.now() - timedelta(seconds=1)
        user.password_reset_requested_at = service.now() - timedelta(seconds=61)
        await session.commit()
    assert (await client.post('/auth/password-reset/confirm', json=dict(token=first, new_password='NewPassword123!'))).status_code == 400
    await client.post('/auth/password-reset/request', json=dict(email=w['user']['email']))
    assert len(calls) == 2 and mail_token(calls) != first
    assert (await client.post('/auth/password-reset/confirm', json=dict(token=first, new_password='NewPassword123!'))).status_code == 400
    assert (await client.post('/auth/password-reset/confirm', json=dict(token=mail_token(calls), new_password='NewPassword123!'))).status_code == 200


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_links_cannot_cross_organisation_domains_and_inactive_users_cannot_recover(client, reset_mail):
    _, calls = reset_mail
    w, owner = await workspace(client)
    other, other_owner = await workspace(client, 'other-reset@example.com')
    host = (await client.get('/domains', headers=owner, params=dict(company_id=w['company']['id']))).json()[0]['hostname']
    other_host = (await client.get('/domains', headers=other_owner, params=dict(company_id=other['company']['id']))).json()[0]['hostname']
    response = await client.post('/auth/password-reset/request', headers={'Host':host}, json=dict(email=other['user']['email']))
    assert response.status_code == 200 and not calls
    response = await client.post('/auth/password-reset/request', headers={'Host':host}, json=dict(email=w['user']['email']))
    assert response.status_code == 200 and len(calls) == 1
    assert calls[0]['link'].startswith('https://'+host+'/reset-password#token=')
    body = dict(token=mail_token(calls), new_password='NewPassword123!')
    assert (await client.post('/auth/password-reset/confirm', headers={'Host':other_host}, json=body)).status_code == 400
    assert (await client.post('/auth/password-reset/confirm', headers={'Host':host}, json=body)).status_code == 200
    assert (await client.get('/auth/me', headers=other_owner)).status_code == 200
    async with get_session_maker()() as session:
        user = await session.get(User, UUID(other['user']['id']))
        user.status = 'INACTIVE'
        await session.commit()
    await client.post('/auth/password-reset/request', json=dict(email=other['user']['email']))
    assert len(calls) == 1


@pytest.mark.usefixtures('clean_tenant_tables')
async def test_existing_password_changes_invalidate_reset_links_and_invalid_inputs_fail(client, reset_mail):
    _, calls = reset_mail
    w, _ = await workspace(client)
    await client.post('/auth/password-reset/request', json=dict(email=w['user']['email']))
    token = mail_token(calls)
    async with get_session_maker()() as session:
        user = await session.get(User, UUID(w['user']['id']))
        user.password_hash = hash_password('ChangedByHr123!')
        await session.commit()
    assert (await client.post('/auth/password-reset/confirm', json=dict(token=token, new_password='NewPassword123!'))).status_code == 400
    assert (await client.post('/auth/password-reset/confirm', json=dict(token='not-a-token', new_password='NewPassword123!'))).status_code == 400
    for password in ['short', 'é'*40]:
        assert (await client.post('/auth/password-reset/confirm', json=dict(token=token, new_password=password))).status_code == 422
    assert (await client.post('/auth/password-reset/request', json=dict(email='not-an-email'))).status_code == 422


async def test_missing_email_configuration_has_a_clear_error(client, reset_mail):
    settings, _ = reset_mail
    settings.brevo_api_key = SecretStr('')
    response = await client.post('/auth/password-reset/request', json=dict(email='anyone@example.com'))
    assert response.status_code == 503 and 'not configured' in response.json()['detail']


async def test_brevo_reset_email_contains_single_use_link_and_escapes_names(monkeypatch):
    monkeypatch.setattr(service, 'get_settings', lambda: SimpleNamespace(brevo_api_key=SecretStr('test-only-key'), brevo_sender_email='sender@example.com', brevo_sender_name='HRMS'))
    calls = []
    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def post(self, url, **kwargs):
            calls.append((url, kwargs))
            return httpx.Response(201)
    monkeypatch.setattr(service.httpx, 'AsyncClient', Client)
    await service.send_email('login@example.com', '<b>Employee</b>', 'https://company.example/reset-password#token=test-token')
    url, request = calls[0]
    assert url == 'https://api.brevo.com/v3/smtp/email'
    assert request['json']['to'][0]['email'] == 'login@example.com'
    assert '&lt;b&gt;Employee&lt;/b&gt;' in request['json']['htmlContent']
    assert '30 minutes' in request['json']['htmlContent']
    assert '/reset-password#token=test-token' in request['json']['textContent']
